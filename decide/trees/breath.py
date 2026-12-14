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
  - then a way out (small-4 A, Supervisor msg_5486c43a8f97, after 2026-12-10 08:39-08:43 UTC in the Duskwood river near
    (-11020, 504) / (-10995, 533): on this server a swimmer's z is the server's (about 19.2 there, just under the
    breath line: Owenheal breathed at 19.5 and drained at 19.2); every move straight up ("up", z + 30) made no
    progress, only a move to a shore point at another x, y helped (shore_own 08:40:01-08:40:08: air within seconds);
    in the last episode the only dry point known lay straight above at (-11020, 504.5, 21.7), the guards sent "up"
    eleven times until 0 s were left and Owenheal and Owenfrost drowned). The first real step walks to a DRY point (a
    real point where somebody's own fresh status said "not swimming") at least MIN_AWAY_YD in 2-D away (a dry point
    straight above, at the same x, y, does not count), at most DRY_MAX_UP_YD (4) above where it is, a point where a
    teammate stands right now (dry_member's, in dry_any too) at most DRY_MEMBER_MAX_UP_YD (8) (a bridge deck does not
    count either: review-small4-20261210 low 4, Supervisor msg_ce1b1a40d89b; the cap by the point's source: Supervisor
    msg_b573c176f050 (1) as refined in msg_f00e1f36899d, review-small4-followup-20261210 low 3), that it can reach
    (reach_yd: its 3-D distance x REACH_DETOUR within what it swims, SWIM_YD_S, in the seconds left less
    REACH_SPARE_S), from the first source that has one:
      "dry_own"     its own dry trail, newest first (memory["breath_dry"], kept by prepare: where its own status, at most
                    DRY_FRESH_S old, said not swimming; one every DRY_SPACING_YD, on this map, none recorded while the
                    map was not known): the way it came. Not module 2's trail of data/guards/<member>.json: those
                    points do not say whether a point was in water.
      "dry_member"  the nearest other member who stands on dry ground now (on_dry_ground: alive, here, this map, its own
                    status at most MEMBER_DRY_FRESH_S old says swimming false): where it stands.
      "dry_main"    the main's dry trail, newest first (memory["breath_main_dry"], kept by prepare from the main's own
                    status the same way as its own). longmove's main_dry lives in the longmove process, which the guards
                    do not read (they share files only); this is the guard's own copy from the same collector data
                    (the main's status says swimming false, its position that round), a list instead of the last
                    point, so that a last point straight above leaves the older ones.
    Only when none of them has a point: "up" (move_to its own x, y with z + UP_YD, the game server's tool
    documentation's way up; the guards' one computed walk point), at most UP_TRIES (1) window an episode; then "air"
    (the last point where it breathed, memory["breath_air"], more than ARRIVE_YD away and within reach_yd as a dry
    point: review-small4-20261210 medium 1, one out of reach is skipped "far"; on its current map only: the point
    carries the map it was taken on, one of another map, or of a map not known (an older point without "map", or the
    map not known then or now), is skipped "map", for air_far too: Supervisor msg_8cbe952e2525, the reviewer's probe
    in review-small4-followup2-20261210 low 3, the tank's last air in Theramore (map 1), at Menethil (map 0) air_far
    sent a move_to every 3 s toward Theramore, 3,954 yd off); then "dry_any" (the nearest
    known dry point of any source at another x, y: more than ARRIVE_YD in 2-D, also one nearer than MIN_AWAY_YD or out
    of reach, never one higher above it than its source's cap); last "air_far" (the same last point with air without the
    reach check: "far" only orders the ways, review-small4-followup-20261210 medium 2; with nothing else known
    b683005 held and drowned, the reviewer's probe: the air point 50 / 60 / 70 yd off with 18 / 22 / 26 s left, all
    three reached it with 2-4 s to spare). A way's point that made no progress (rose / came closer
    less than RISE_MIN_YD in RESEND_S; arriving there without air is none either, judged on a status read after it
    first got there: review-small4-20261210 low 3, the row surface_there holds until then) or that the server refused
    is failed for the episode; the next pick is the first
    way (dry ways first again) with a point that did not fail. When every known point has failed they count again
    (the line says again); when nothing is known at all it sends nothing (HOLD, one "surface" line with how "none") and
    looks again every RESEND_S (a member may reach land). Progress is judged only on a status read RESEND_S after the
    way began (an older one may still say "draining" although it is out already); before that the same way is sent
    again.
  - the move is sent again every RESEND_S to the same point ("up": from where it is); the rounds between HOLD: nothing
    else is sent (a cast bar stops the swim, a follow or an attack would pull it back down).
  Once the bar no longer drains (it surfaced: "recovering", or the bar is gone) the tree decides as usual again.
  (Before small-4: up -> air -> shore_main (the main on land within SHORE_MAX_YD) -> shore_own (its nearest own dry
  point within SHORE_MAX_YD) -> up ..., W2 and review-breath-w1-w5-20261209 item 1.)

After surfacing (review-breath-w1-w5-20261209 item 2): when A_breath took over in the episode (its stop_follow went
out) and it is not yet out of the water with the bar gone or full, memory["breath_after"] holds until its own fresh
status says swimming false and the bar is gone or full (surfaced_lately()): shared.b_follow sends no server follow
meanwhile (on 12-09 the follow is what held the two under water at the main's feet; a follow at once would lead them
back) and walks to where the main stands instead (a real point, as after a refused follow). longmove does the same for
Owenlight / Owenblade (engine.py _follow).
While the main is in the water (small-4 B, Supervisor msg_5486c43a8f97: 2026-12-10 08:40:49 the healer and the mage,
just surfaced at the bank, were sent "just surfaced: walk to the main" 6 yd into the river where the main still swam;
both were under water again 2 s later): main_wet() (the main's own status, at most STALE_S old, says swimming or its
bar drains) keeps the wait on also once it is out of the water itself (a "shore_wait" line, once), and b_follow sends
neither a follow nor the walk to the main: still swimming itself, it walks onto dry ground (ashore_point: the nearest
of its own dry points, else the nearest member on dry ground, more than ARRIVE_YD and at most SHORE_MAX_YD away; an
"ashore" line for each new point), on dry ground it waits (HOLD). The wait ends ("dry", with main_wait_s) when it is
out of the water itself with the bar gone or full and the main is not in the water any more; then it follows as usual.
Not changed: longmove's own follow of Owenlight / Owenblade (engine.py _follow); a main on dry ground across water
(the 08:41 rock) is walked to as before. Every pass of the wait for a main in the water that reaches b_follow's
waiting branch it goes into the guard's decision record too (shore_wait {main, since, ashore, at}: prepare keeps it in
flags["breath"], b_follow publishes it with publish_shore_wait, decide/runner.py writes ctx.flags["shore_wait"]):
longmove reads it (live.Live.shore_waits) and walks the main back beside one waiting ashore, then stops, instead of
halting in the water for him (review-small4-20261210 medium 2, Supervisor msg_ce1b1a40d89b). Only the healer's and the
mage's trees have b_follow, and only they are not followed by longmove (its follow_skip): the paladin, the rogue and
the tank never publish it, longmove's own follow brings them (review-small4-followup-20261210 medium 1: an Owenlight
just ashore 31 yd from the swimming main stopped a trip that would have arrived).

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
  surface   the way chosen or changed (first try, refused, no progress, found after none): how (dry_own / dry_member /
            dry_main / up / air / dry_any / air_far (the air point out of reach, the last way) / none; older lines:
            shore, shore_main, shore_own), why (first / refused /
            no_progress / found), from, to, reach_yd; early on the first one of a stuck episode; to_ref for the dry
            ways (source own_dry / member / main_dry, member, yd, yd_2d, age_s); skipped (a way with no point now and
            why: none / near (all nearer than MIN_AWAY_YD in 2-D) / high (more than DRY_MAX_UP_YD above it, a
            teammate's point more than DRY_MEMBER_MAX_UP_YD) / far (out of reach) / failed / here / tried / map (the
            air point is of another map or of one not known));
            again (every known point had failed: they count again).
  ok        it breathes again: how long it had no air, the lowest seconds left, whether it surfaced, the last way,
            how far it rose, whether it surfaced early, follow_wait (the follow waits until it is out of the water).
  dry       the follow wait is over (out of the water, the bar gone or full, the main not in the water): how long it
            lasted, how many walks to the main b_follow sent meanwhile; main_wait_s: how long of it it waited ashore for
            the main (small-4 B), ashore_walks: its walks onto dry ground.
  aboard    (written by the no-action gate's transport check, decide/gate.py, not by this tree; small-3 item 3) its
            bar drains while it is aboard a ship / zeppelin / tram / elevator, where the guard never moves: one line
            an episode (the bar draining again later, or the next ride, is a new one), no action: seconds left, the
            bar's length, the status age, swimming, where it is, gate "transport".
  ashore    small-4 B: just surfaced, still swimming, the main in the water: the dry point b_follow walks it to (to,
            source own_dry / member, member, yd), once a point.
  no_follow_high  wow commander msg_5fc309f1d59c (2): out of a fight, swimming with the bar draining, the main out of
            the water and FOLLOW_HIGH_YD (5) or more higher: b_follow sends no follow (main, up_yd, left_s, at) and
            walks to a real dry point (dry_point: to, source, member, yd, way), none: nothing (skipped: each dry way's
            why not); once at the start and once a new point.
  shore_wait  small-4 B: out of the water itself, the main still in it: it waits ashore (main, at), once a wait.
  main_wait  small-4 B, the key event (Supervisor msg_a7f6798a3bf4 (2)): it has waited MAIN_WAIT_EVERY_S (60 s) or more
            for a main in the water (counted from the first pass of the wait that saw the main in it, also while it
            still floats with no point ashore), then at most one every 60 s: main, wait_s, main_yd, main_at, at,
            ashore (its own status says not swimming), n. Not while its own bar drains or its status is stale.
  log_error a log line failed; never changes the decision."""
import math
import re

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
# W2 / W6a item 4: the main above it at most this far (main_above). Until small-4 also the shore ways' range: swimming
# (4.7 yd/s in classic) 40 yd takes ~8.5 s, from stage 3 (20 s) after two failed 3 s windows 14 s are left (2026-12-05
# Loch Modan: the air point 50 yd away); the dry ways now take their range from the seconds left (reach_yd).
SHORE_MAX_YD = 40.0
# small-4 A (Supervisor msg_5486c43a8f97): a dry point counts from MIN_AWAY_YD in 2-D (closer is "straight above": on
# 2026-12-10 the swimmers' z stayed at the server's 19.2 under a dry point 2.5 yd across, z 21.7, and a shore point 4.5 yd
# across was reached in 3 s; 8 yd is the Supervisor's line); it reaches one whose 3-D distance x REACH_DETOUR fits in
# what it swims in the seconds left less REACH_SPARE_S (SWIM_YD_S: the classic swim speed; 1.3: longmove's own detour
# estimate of a straight line, engine._direct_check; 5 s: the status age, the round of the decision and the climb out).
# With 29.5 s left (W3, stuck at stage 2) that is 89 yd, with 20 s 54 yd, with 10 s 18 yd: 08:42:02's way in, 42 yd
# off, fits, the 40 yd of SHORE_MAX_YD did not.
MIN_AWAY_YD = 8.0
# review-small4-20261210 low 4 (Supervisor msg_ce1b1a40d89b): a dry point at most DRY_MAX_UP_YD higher than where it
# is now counts (a bridge deck over the river does not: the reviewer's probe tried seven deck points from under the
# bridge and drowned; on 2026-12-10 the rock was 2.5 yd up, the bank point that got them out 1.2 yd). The cap follows
# the point's source (Supervisor msg_b573c176f050 (1) as refined in msg_f00e1f36899d, review-small4-followup-20261210
# low 3): where a teammate stands right now (dry_member's points, also when dry_any takes one) up to
# DRY_MEMBER_MAX_UP_YD, somebody stands there, so it can be climbed (12-09 Hillsbrad: the main, Owenlight and Owenblade
# 7.4 yd above the pair, 2.5 / 4.6 / 6.1 yd across: within 8 yd across, so only dry_any can take them); its own way in
# and the main's DRY_MAX_UP_YD
DRY_MAX_UP_YD = 4.0
DRY_MEMBER_MAX_UP_YD = 8.0
SWIM_YD_S, REACH_DETOUR, REACH_SPARE_S = 4.7, 1.3, 5.0
# another member stands on dry ground: its own status at most this old says swimming false (the collector's default
# status_s 2 plus a round; live status_s is 1)
MEMBER_DRY_FRESH_S = 3.0
UP_FIRST_DZ = 2.0   # a "shallow" surfacing whose air was less than this above it: "up" first (msg_49e5979142f6 (2))
UP_TRIES = 1   # "up" windows an episode (the Supervisor: at most one try, or none)
# its own dry points (W2): a status this fresh saying "not swimming" marks where it stands now (a run of 1.5 s is ~10
# yd: a point taken right as it walked into the water can lie that far in; the progress check then moves on); one point
# every DRY_SPACING_YD, the newest DRY_KEEP, none older than DRY_FORGET_S; none while its map is not known
DRY_FRESH_S, DRY_SPACING_YD, DRY_KEEP, DRY_FORGET_S = 1.5, 5.0, 20, 600.0
# the ways in turn (small-4 A): the three dry sources first, then at most one "up", the last point with air within
# reach, any known dry point at another x, y, and last the last point with air also out of reach ("air_far":
# review-small4-followup-20261210 medium 2, "far" only orders the ways; before small-4: up, air, shore_main, shore_own)
DRY_WAYS = ("dry_own", "dry_member", "dry_main")
WAYS = DRY_WAYS + ("up", "air", "dry_any", "air_far")
LEVEL = {1: ("notice", "提示"), 2: ("important", "重要"), 3: ("warning", "警告")}
EARLY = ("stuck", "main_up", "shallow")   # due()'s early surfacings (W3; W6a item 4; msg_7aad48169489): logged early
# wow commander 2026-12-13 msg_7aad48169489 (1): stuck at stage 1 in shallow water (its own last point with air at most
# SHALLOW_AIR_S old, on this map, within SHALLOW_YD, less than SHALLOW_UP_YD above it and not more than SHALLOW_DOWN_YD
# below): it surfaces then, the usual ways, not at stage 2. 17:46 / 17:58 Westfall: all five stood 1 yd under the
# surface, stuck from ~49 s left, surfaced at 30 s; the first step of a dry way gave them air within 1 s
SHALLOW_AIR_S, SHALLOW_YD, SHALLOW_UP_YD, SHALLOW_DOWN_YD = 20.0, 15.0, 3.0, 0.5
MAIN_ABOVE_SWITCH = "breath_main_above"   # decide/config.json: main_up on for this character (default off)
EPISODE, AIR, TRACK, DRY = "breath", "breath_air", "breath_track", "breath_dry"     # memory keys
AFTER = "breath_after"   # memory key: the follow wait after a surfacing (review-breath-w1-w5-20261209 item 2)
MAIN_DRY = "breath_main_dry"   # memory key: the main's dry trail (small-4 A, the "dry_main" way)
# wow commander 2026-12-13 msg_5fc309f1d59c (2): swimming with the bar draining and the main on dry ground at least
# this much higher: b_follow sends no follow (under_dry_main); HIGH: its memory key (note_high)
FOLLOW_HIGH_YD = 5.0
# msg_39a7304723dc (2): the locked ashore point counts as the same while a source still has one this close to it
LOCK_SAME_YD = 2.0
HIGH = "breath_high"
# small-4 B's wait for a main in the water: one key line after this long, then at most one this often (Supervisor
# msg_a7f6798a3bf4 (2): "在岸上等主力出水，已等 N 秒")
MAIN_WAIT_EVERY_S = 60.0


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
    if aboard(c):
        return "aboard"       # aboard with the bar draining: under it or a stale flag; off it and up at once
    st = stage_of(r["left_s"])
    if st == 3:
        return "warning"
    began = (c.memory.get(EPISODE) or {}).get("surfacing")
    if began and (st == 2 or began in ("aboard", "shallow") or (began == "main_up" and main_above_on(c))):
        return "on"           # (begun aboard: on at every stage until it breathes)
    if stuck(c, r) and not standing_fight(c):
        if st == 2:
            return "stuck"
        if shallow(c):
            return "shallow"
        if main_above_on(c) and main_above(c):
            return "main_up"
    return None


def shallow(c):
    """msg_7aad48169489 (1): its own last point with air (memory[AIR]) at most SHALLOW_AIR_S old, on this map, within
    SHALLOW_YD, less than SHALLOW_UP_YD above where it is and not more than SHALLOW_DOWN_YD below -> that point's
    {"air_yd", "air_dz", "air_age_s"} or None."""
    air, pos = c.memory.get(AIR) or {}, c.my.get("pos")
    if not air.get("pos") or not pos or air.get("map") is None or air["map"] != c.my.get("map"):
        return None
    age, dz, d = c.now - float(air.get("t") or -1e9), _z(air["pos"]) - _z(pos), dist(pos, air["pos"])
    if age > SHALLOW_AIR_S or d > SHALLOW_YD or dz >= SHALLOW_UP_YD or dz < -SHALLOW_DOWN_YD:
        return None
    return {"air_yd": round(d, 1), "air_dz": round(dz, 1), "air_age_s": round(age, 1)}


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


def main_wet(c, name):
    """small-4 B: the main's own status, at most STALE_S old, says it swims or its bar drains (it is in the water)."""
    if not name:
        return False
    col = c.collected.get(name) or {}
    age = status_age(c, name)
    return age is not None and age <= STALE_S and (col.get("swimming") is True or drains(c, name))


def _main_wet(c):
    name = (c.main or {}).get("name")
    return bool(name) and name != c.name and main_wet(c, name)


def ashore_point(c):
    """small-4 B: where it walks onto dry ground while the main is in the water: the nearest of its own dry points
    (memory["breath_dry"], this map, not older than DRY_FORGET_S), else the nearest other member on dry ground
    (on_dry_ground), more than ARRIVE_YD (one it stands at is no step out) and at most SHORE_MAX_YD away ->
    (point, {"source", "member"?, "yd"}) or (None, None). A point chosen before (after["ashore_to"]) is kept while
    it is still one of those points (within LOCK_SAME_YD: a member's spot moves a little) and SHORE_MAX_YD away;
    within ARRIVE_YD of it: (None, None), it is ashore (msg_39a7304723dc (2))."""
    pos = c.my.get("pos")
    if not pos:
        return None, None
    # wow commander 2026-12-13 msg_39a7304723dc (2): the point it walks to stays its target (after["ashore_to"],
    # note_ashore) until it is within ARRIVE_YD of it (ashore: no next point) or the point is gone (its own trail
    # dropped it, the member moved off it, more than SHORE_MAX_YD off); 17:59 Westfall, Owenheal / Owenfrost turned
    # between two own points 3 and 14 yd off every 1-2 s, 7 walks each
    locked = (c.memory.get(AFTER) or {}).get("ashore_to")
    if locked:
        if dist(pos, locked) <= ARRIVE_YD:
            return None, None
        for pts in (dry_own(c, pos), dry_member(c, pos)):
            for p, ref in pts:
                if dist(p, locked) <= LOCK_SAME_YD and dist(pos, p) <= SHORE_MAX_YD:
                    return list(p), {"source": ref["source"], **({"member": ref["member"]} if "member" in ref else {}),
                                     "yd": round(dist(pos, p), 1)}
    for pts in (dry_own(c, pos), dry_member(c, pos)):
        near = sorted((dist(pos, p), k) for k, (p, _ref) in enumerate(pts) if ARRIVE_YD < dist(pos, p) <= SHORE_MAX_YD)
        if near:
            d, k = near[0]
            p, ref = pts[k]
            return list(p), {"source": ref["source"], **({"member": ref["member"]} if "member" in ref else {}),
                             "yd": round(d, 1)}
    return None, None


def under_dry_main(c, main):
    """wow commander 2026-12-13 msg_5fc309f1d59c (2), for shared.b_follow (the healer's and the mage's follow): its
    own fresh status says it swims with the bar draining, the main is out of the water (main_dry) and stands at least
    FOLLOW_HIGH_YD higher -> {"up_yd", "left_s"} or None (no position, a stale status, the bar not draining)."""
    r = reading(c)
    mine, its = _z(c.my.get("pos")), _z((main or {}).get("pos"))
    if (not r or r.get("stale") or not r["draining"] or r.get("swimming") is not True or mine is None or its is None
            or not main.get("name") or main["name"] == c.name or not main_dry(c, main["name"])
            or its - mine < FOLLOW_HIGH_YD):
        return None
    return {"up_yd": round(its - mine, 1), "left_s": r["left_s"], "r": r}


def main_dry(c, name):
    """The main's own status, at most STALE_S old, says it does not swim and its bar does not drain (under_dry_main:
    "the main not in the water" known, not only not known to be in it)."""
    col = c.collected.get(name) or {}
    age = status_age(c, name)
    return age is not None and age <= STALE_S and col.get("swimming") is False and not drains(c, name)


SURFACE_UNDER_YD = 2.0   # main_surface: this far below the main's z (the surface) counts as under water
SURFACE_KEEP_S = 30.0    # main_surface: a main that breathed at the surface this recently, draining reads since
                         # (live 05:59:01-05:59:13: Owentank's bar drained 12 s at the same z -1.9, then A_breath)
MAIN_SURF = "breath_main_surface"   # memory key: the main's last breath at the surface {name, t, z}
SURFACE_KEEP_YD = 60.0   # main_surface: the kept breath counts within this 2-D distance of where it was
SURFACE_DEEP_YD = 5.0    # main_surface: this far below the main's z counts as under water also with swimming false
SURFACE_UNDER_NEAR_YD = 15.0   # main_surface: the z-only "under" test within this 2-D distance of the main
SURFACE_UP_YD = 2.0      # main_surface: the rise goes to the main's z plus this (a swimmer stops at the surface)


def main_surface(c, main):
    """wow commander msg_8adaa2e2ed43 (2026-12-14 05:34 Arathi west coast: Owenfrost's server follows on a main
    swimming at the surface took him along the sea floor to z -28): the main's own status, at most STALE_S old, says
    it swims and its bar does not drain (it breathes: at the surface) -> {"z": its z (the surface), "under": this
    character is under water (its own fresh bar drains while it swims, or it is SURFACE_UNDER_YD or more below that
    z)} or None (no main / itself, no position, a stale status, the main on dry ground or under water)."""
    name = (main or {}).get("name")
    if not name or name == c.name or not getattr(c, "collected", None):
        return None
    col, age = c.collected.get(name) or {}, status_age(c, name)
    its, mine = _z((main or {}).get("pos")), _z(c.my.get("pos"))
    if age is None or age > STALE_S or col.get("swimming") is not True or its is None or mine is None:
        return None
    kept = c.memory.get(MAIN_SURF) or {}
    if drains(c, name):
        # review-surface2 1: draining reads of a main at the surface (live: Owentank at z -1.9 drained 12 s at the
        # same z, 05:59:01-05:59:13; Owenfrost's follows meanwhile took him to z -24) are no dive: still "at the
        # surface" for SURFACE_KEEP_S after its last breath,
        # while it stays within SURFACE_UNDER_YD of that z (the surface: the kept z)
        # review-surface3 2: the same water (within SURFACE_KEEP_YD of where it breathed, this map, not above it)
        kz, kp = kept.get("z"), kept.get("pos")
        if kept.get("name") != name or c.now - float(kept.get("t") or -1e9) > SURFACE_KEEP_S or kz is None \
                or not (float(kz) - SURFACE_UNDER_YD <= its <= float(kz) + SURFACE_UNDER_YD) \
                or kept.get("map") != main.get("map", c.my.get("map")) or not kp \
                or _d2(kp, main["pos"]) > SURFACE_KEEP_YD:
            return None
        its = float(kz)
    else:
        c.memory[MAIN_SURF] = {"name": name, "t": c.now, "z": its, "pos": list(main["pos"][:3]),
                               "map": main.get("map", c.my.get("map"))}
    r, own_age, pos = reading(c), status_age(c), c.my.get("pos")
    # review-surface 2: the z test only with its own status fresh and the main close in 2-D (a river stepping down,
    # a main just up a dock: 2 yd lower 40 yd off is no "under water")
    under = bool(r and not r.get("stale") and r["draining"] and r.get("swimming") is not False) \
        or (own_age is not None and own_age <= STALE_S and _d2(pos, main["pos"]) <= SURFACE_UNDER_NEAR_YD
            and (its - mine >= SURFACE_DEEP_YD
                 or (c.me.get("swimming") is True and its - mine >= SURFACE_UNDER_YD)))
    # (swimming or SURFACE_DEEP_YD down: live 05:59:16 Owenfrost at z -16.3 read swimming false with no bar, the
    # move to the main at the surface went along the bottom to z -23; review-surface3 3: a member on dry ground 2-5
    # yd below a main is not walked into the water)
    return {"z": its, "under": under}


def open_water(c):
    """review-surface 1: no dry point of its own or a member's within SHORE_MAX_YD (and none locked as its step
    ashore): small-4 B has nothing to walk to, b_follow's surface branch may take it after a surfacing."""
    pos = c.my.get("pos")
    if not pos or (c.memory.get(AFTER) or {}).get("ashore_to"):
        return False
    return not any(dist(pos, p) <= SHORE_MAX_YD for pts in (dry_own(c, pos), dry_member(c, pos)) for p, _r in pts)


def dry_point(c, high):
    """b_follow's point under a main on dry ground (under_dry_main): the first point of A_breath's dry ways in their
    order (dry_own, dry_member, dry_main) that A_breath itself would swim to (_dry: at least MIN_AWAY_YD across, at
    most its source's cap above, within reach of the air left, not failed this episode) -> (point, ref) or (None,
    {way: why not}, as A_breath's "skipped"). On 2026-12-13 17:08 the only dry points were the members on the pier 17 yd above him: "high", none (the
    nearest member's spot, longmove's leave_ashore, was straight up under the planks)."""
    pos, ep, why = c.my.get("pos"), c.memory.get(EPISODE) or {}, {}
    for way in DRY_WAYS:
        to, ref = _dry(c, way, pos, high["r"], ep)
        if to:
            return to, dict(ref["to_ref"], way=way)
        why[way] = ref
    return None, why


def note_high(c, high, to, ref):
    """b_follow's no-follow under a main on dry ground (under_dry_main): one "no_follow_high" line when it starts and
    one each new point (memory[HIGH]; b_follow drops it once the case is over)."""
    seen = c.memory.get(HIGH)
    key = list(to) if to else None
    if seen is not None and seen.get("to") == key:
        return
    c.memory[HIGH] = {"to": key, "t": c.now}
    log(c, "no_follow_high", lambda: {"main": (c.main or {}).get("name"), "up_yd": high["up_yd"],
                                      "left_s": high["left_s"], "to": _p(to) if to else None,
                                      **({"source": ref["source"], "yd": ref["yd"], "way": ref["way"],
                                          **({"member": ref["member"]} if "member" in ref else {})} if to
                                         else {"skipped": ref}),
                                      "at": _p(c.my.get("pos"))})


def note_ashore(c, after, to, ref):
    """b_follow's walk onto dry ground: one "ashore" line a new point, counted in the wait's memory."""
    after["ashore_walks"] = after.get("ashore_walks", 0) + 1
    if after.get("ashore_to") != to:
        after["ashore_to"] = list(to)
        log(c, "ashore", lambda: {"to": _p(to), **ref, "main": (c.main or {}).get("name"), "at": _p(c.my.get("pos"))})


def publish_shore_wait(c):
    """b_follow's waiting branch (the main in the water: no follow, no walk to it) puts this pass's wait, as prepare
    keeps it in flags["breath"]["shore_wait"] ({main, since, ashore, at}: a wait for a main in the water, no episode
    open, its own bar not draining), into flags["shore_wait"]: decide/runner.py writes it into the decision record,
    longmove (live.Live.shore_waits, engine._shore_back) walks the main back beside one waiting ashore. Only the
    healer's and the mage's trees have b_follow, and only they are not followed by longmove (its follow_skip); the
    paladin, the rogue and the tank surface the same way but longmove's own follow brings them once they breathe, so a
    wait of theirs would stop a trip that arrives (review-small4-followup-20261210 medium 1: Owenlight just ashore 31
    yd from the swimming main). Nothing when prepare kept none."""
    rec = (c.flags.get("breath") or {}).get("shore_wait")
    if isinstance(rec, dict):
        c.flags["shore_wait"] = dict(rec)


def _main_wait(c, after, pos):
    """Supervisor msg_a7f6798a3bf4 (2), the key event of small-4 B's wait: how long it has waited for a main in the
    water, counted from the first pass of this wait that saw the main in it (after["wet_t"]; also while it still floats
    with no point ashore, not only once ashore: "ashore_t" would miss that); from MAIN_WAIT_EVERY_S on one "main_wait"
    line, then at most one a MAIN_WAIT_EVERY_S (after["long_t"]; no TICK_SLACK_S: a second pass at the same time adds
    none). Only while its own bar does not drain and no episode is open (the pass whose "ok" ends one may start a new
    wait: counted from 0 again); nothing while its own status is stale (prepare returns before). Never changes a
    decision."""
    after.setdefault("wet_t", c.now)
    waited = c.now - after["wet_t"]
    if waited < MAIN_WAIT_EVERY_S or c.now - after.get("long_t", -1e9) < MAIN_WAIT_EVERY_S:
        return
    after["long_t"], after["long_n"] = c.now, after.get("long_n", 0) + 1
    name = (c.main or {}).get("name")
    i = c.members.get(name) if name else None
    mpos = i.get("pos") if isinstance(i, dict) else None
    log(c, "main_wait", lambda: {"main": name, "wait_s": round(waited, 1),
                                 "main_yd": round(dist(pos, mpos), 1) if pos and mpos else None, "main_at": _p(mpos),
                                 "at": _p(pos), "ashore": c.me.get("swimming") is False, "n": after["long_n"]})


def surfaced_lately(c):
    """After a surfacing (A_breath took over this episode) until its own fresh status says it is out of the water with
    the bar gone or full (memory["breath_after"], kept by prepare): shared.b_follow sends no server follow (review-
    breath-w1-w5-20261209 item 2: the follow that held it under water would lead it back there) and walks to where the
    main stands instead; while the main is in the water (main_wet, small-4 B) it stays on, also out of the water, and
    b_follow walks it onto dry ground and waits. -> that memory or None."""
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
    would count on any map), none while it is aboard a transport (aboard; the gate keeps the tree from running there,
    this says it here too)."""
    age = status_age(c)
    mp = c.my.get("map")
    if not pos or c.me.get("swimming") is not False or age is None or age > DRY_FRESH_S or mp is None or aboard(c):
        return
    _add_dry(c, DRY, pos, mp)


def aboard(c, name=None):
    """This character (name None) or member `name` is aboard a transport, docked or sailing: the indicators' transport
    flag or its own status's (Supervisor msg_314d55adc34e / msg_3cd1b82ea22a, the hard rule after small-3 and small-4:
    a ship's deck is no dry land, and no dry or air point is kept while aboard)."""
    if name is None:
        return bool((getattr(c, "my", None) or {}).get("transport") or (getattr(c, "me", None) or {}).get("transport"))
    i = c.members.get(name) or {}
    return bool((isinstance(i, dict) and i.get("transport")) or (c.collected.get(name) or {}).get("transport"))


def _add_dry(c, key, pos, mp, **tag):
    """One dry point into memory[key] (newest last, one every DRY_SPACING_YD: still near the newest, only its time is
    renewed; at most DRY_KEEP, none older than DRY_FORGET_S; tag: fields every point of the list carries, e.g. who:
    points with another value are dropped)."""
    pts = [p for p in c.memory.get(key) or [] if c.now - p["t"] <= DRY_FORGET_S
           and all(p.get(k) == v for k, v in tag.items())]
    if pts and pts[-1].get("map") == mp and dist(pts[-1]["pos"], pos) < DRY_SPACING_YD:
        pts[-1]["t"] = c.now
    else:
        pts.append({"pos": [round(float(v), 2) for v in pos[:3]], "map": mp, "t": c.now, **tag})
    c.memory[key] = pts[-DRY_KEEP:]


def _keep_main_dry(c):
    """small-4 A "dry_main": where the main (another member, alive, here, its map known) stood when its own status, at
    most DRY_FRESH_S old, said it was not in water: memory["breath_main_dry"], kept as its own dry points (_add_dry),
    every point with who = the main's name (another main starts a new list). The guard's own copy of longmove's
    main_dry (that one lives in the longmove process): the same collector data. None while the main is aboard a
    transport, docked or sailing (aboard: a deck is no dry land; Context counts such a main away, so another one is
    the main here, decide/context.py _area)."""
    name = (c.main or {}).get("name")
    if not name or name == c.name:
        return
    i = c.members.get(name) or {}
    if not isinstance(i, dict) or i.get("state") != "alive" or not i.get("pos") or i.get("map") is None:
        return
    if aboard(c, name):
        return
    age = status_age(c, name)
    if (c.collected.get(name) or {}).get("swimming") is not False or age is None or age > DRY_FRESH_S:
        return
    _add_dry(c, MAIN_DRY, i["pos"], i["map"], who=name)


def prepare(c):
    """The bookkeeping of every pass that reaches A_breath (never decides): positions (stuck), dry points, the last
    point with air, the episode with its stage lines, the "stuck" and "ok" lines; flags["breath"] = {"r": the reading,
    "due": due()} for the rows."""
    m = c.memory
    pos = c.my.get("pos")
    last = getattr(c, "last", None) or {}
    u = m.get(UNSTUCK_KEY) or {}
    if (last.get("action") or {}).get("do") == "unstuck" and (last.get("t") or 0) > (u.get("learned_t") or 0):
        learn_unstuck(c, last.get("action"), last.get("result"))
        m.setdefault(UNSTUCK_KEY, {})["learned_t"] = last.get("t")
    _note_still(c, pos)
    _track(c, pos)
    _keep_main_dry(c)        # the main's own status: also while its own is stale
    r = reading(c)
    c.flags["breath"] = {"r": r, "due": None}
    if r is not None and r.get("stale"):
        return   # nothing known about its air now; the episode is kept
    _keep_dry(c, pos)
    ep = m.get(EPISODE)
    aft = m.get(AFTER)
    if aft and _dry_again(c, r):
        if _main_wet(c):
            # out of the water itself, the main still in it (small-4 B): it waits ashore, no follow back into the water
            if aft.get("ashore_t") is None:
                aft["ashore_t"] = c.now
                log(c, "shore_wait", lambda: {"main": (c.main or {}).get("name"), "after_s": round(c.now - aft["t"], 1),
                                              "at": _p(pos)})
        else:
            m[AFTER] = None
            log(c, "dry", lambda: {"after_s": round(c.now - aft["t"], 1), "walks": aft.get("walks", 0), "at": _p(pos),
                                   **({"main_wait_s": round(c.now - aft["ashore_t"], 1)}
                                      if aft.get("ashore_t") is not None else {}),
                                   **({"ashore_walks": aft["ashore_walks"]} if aft.get("ashore_walks") else {})})
    after = m.get(AFTER)     # (none any more when "dry" just ended it)
    if after and not ep and _main_wet(c) and (r is None or not r["draining"]):
        _main_wait(c, after, pos)   # not in the pass that ends an episode: its "ok" may start a new wait (below)
        # what longmove reads of this wait (review-small4-20261210 medium 2): the main walks back beside one waiting
        # ashore instead of halting in the water for him. Kept here, published only by b_follow's waiting branch
        # (publish_shore_wait; review-small4-followup-20261210 medium 1)
        # ashore: out of the water and not on a deck (aboard: Supervisor msg_314d55adc34e; the gate keeps the tree from
        # running aboard, this says it here too)
        c.flags["breath"]["shore_wait"] = {"main": (c.main or {}).get("name"), "since": round(after["wet_t"], 1),
                                           "ashore": c.me.get("swimming") is False and not aboard(c), "at": _p(pos)}
    if r is None or not r["draining"]:
        if pos and not aboard(c):     # no air point on a deck (the gate keeps the tree from running there)
            m[AIR] = {"pos": [round(float(v), 2) for v in pos], "map": c.my.get("map"), "t": c.now}
        if ep:
            m[EPISODE] = None
            # A_breath took over (stop_follow, surfacing): no server follow until it is out of the water with the bar
            # gone or full (surfaced_lately, review-breath-w1-w5-20261209 item 2) and the main is not in the water
            # (small-4 B: out of the water already, it waits ashore from here on)
            wet = _main_wet(c)
            wait = bool(ep.get("unfollowed")) and (not _dry_again(c, r) or wet)
            if wait:
                m[AFTER] = {"t": c.now, "walks": 0}
            log(c, "ok", lambda: {"no_air_s": round(c.now - ep["since"], 1), "low_s": ep["low"],
                                  "surfaced": ep.get("surface_z") is not None, "sends": ep.get("sends", 0),
                                  "how": (ep.get("up") or {}).get("how"), "early": ep.get("surfacing") in EARLY,
                                  **({"main_up": True} if ep.get("surfacing") == "main_up" else {}),
                                  **({"shallow": True} if ep.get("surfacing") == "shallow" else {}),
                                  "risen_yd": _risen(pos, ep), "left_s": r["left_s"] if r else None, "at": _p(pos),
                                  "follow_wait": wait, **({"main_wet": True} if wait and wet else {})})
        return
    left, st = r["left_s"], stage_of(r["left_s"])
    if not ep:
        ep = m[EPISODE] = {"since": c.now, "stage": 0, "low": left, "warn_t": None, "up": None, "surface_z": None,
                           "sends": 0, "unfollowed": None, "surfacing": None, "stuck_t": None, "failed": [], "up_n": 0}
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
    if st == 1 and not (ep.get("surfacing") == "main_up" and main_above_on(c)) \
            and ep.get("surfacing") not in ("aboard", "shallow") and not aboard(c):
        # more than IMPORTANT_S left (a potion of Underwater Breathing): not about to drown, the tree decides; a later
        # drop to stage 3 starts over with its stop_follow. Not a surfacing begun at stage 1 because the main breathes
        # above it (main_up, W6a item 4) while the switch breath_main_above is on: that goes on until it breathes;
        # nor one begun aboard (2026-12-13 Menethil: off the ship into the water, it surfaces at once at any stage)
        ep["up"] = ep["unfollowed"] = ep["surfacing"] = None
        ep["failed"], ep["up_n"] = [], 0
    s = stuck(c, r) if not standing_fight(c) else None   # no stuck line while it stands in a fight (low 2)
    if s and ep.get("stuck_t") is None:
        ep["stuck_t"] = c.now
        log(c, "stuck", lambda: {"still_s": s["still_s"], "moved_yd": s["moved_yd"], "left_s": left, "stage": st,
                                 "at": _p(pos)})
    _note_there(c, ep, pos)
    c.flags["breath"]["due"] = due(c, r)


def _seen_t(c):
    """When this round's position was seen: the collector round's time (source ts), else now."""
    src = (c.info.get("source") or {}).get("ts")
    return min(float(src), c.now) if _num(src) else c.now


def _note_there(c, ep, pos):
    """The first time this way's point (a dry way, air, dry_any; not up) is seen within ARRIVE_YD in 2-D: up["there_t"]
    (review-small4-20261210 low 3: the position is this round's look, the bar a status read 0.3-1.3 s before it; one
    read before it got there still says draining, so "there without air" waits for a status read after there_t)."""
    up = ep.get("up")
    if (up and up.get("how") not in (None, "up", "none") and up.get("to") and pos and up.get("there_t") is None
            and _d2(pos, up["to"]) <= ARRIVE_YD):
        up["there_t"] = _seen_t(c)


# ---------- the ways out (small-4 A: dry points first) ----------
def _d2(a, b):
    return math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))


def reach_yd(left_s):
    """How far (3-D, straight) a dry point may lie to be one it reaches: what it swims (SWIM_YD_S) in the seconds left
    less REACH_SPARE_S, over REACH_DETOUR (its way there is no straight line)."""
    return max(0.0, SWIM_YD_S * (float(left_s) - REACH_SPARE_S) / REACH_DETOUR)


def on_dry_ground(c, name):
    """Another member stands on dry ground now: alive and here (not away), on this map, with a position, and its own
    status, at most MEMBER_DRY_FRESH_S old, says swimming false. Not one aboard a transport, docked or sailing (its
    transport flag, the indicators' or its status's: small-3's shore_main rule, review-small3-followup3-20261210 item 4,
    Supervisor msg_314d55adc34e: a ship's deck is no dry land; Context counts such a member away, this says it here
    too)."""
    i = c.members.get(name) or {}
    col = c.collected.get(name) or {}
    age = status_age(c, name)
    return (name != c.name and isinstance(i, dict) and i.get("state") == "alive" and bool(i.get("pos"))
            and same_map(i.get("map"), c.my.get("map")) and not i.get("transport") and not col.get("transport")
            and col.get("swimming") is False and age is not None and age <= MEMBER_DRY_FRESH_S)


def _trail(c, key, ref, who=None):
    """A dry trail (memory[key], newest first) on this map, none older than DRY_FORGET_S (who: only its points) ->
    [(point, ref + age_s)]. This map known and the point's the same (a point without "map" or with the map not known
    now: none; Supervisor msg_8cbe952e2525)."""
    mymap = c.my.get("map")
    if mymap is None:
        return []
    return [(list(p["pos"]), dict(ref, age_s=round(c.now - p["t"], 1))) for p in reversed(c.memory.get(key) or [])
            if p.get("map") == mymap and c.now - p["t"] <= DRY_FORGET_S and (who is None or p.get("who") == who)]


def dry_own(c, pos):
    """"dry_own": its own dry trail, newest first (the way it came)."""
    return _trail(c, DRY, {"source": "own_dry"})


def dry_member(c, pos):
    """"dry_member": the other members on dry ground now (on_dry_ground), nearest first, where each stands."""
    near = sorted((dist(pos, i["pos"]), n, i["pos"]) for n, i in c.members.items() if on_dry_ground(c, n))
    return [([round(float(v), 2) for v in p[:3]], {"source": "member", "member": n}) for _d, n, p in near]


def dry_main(c, pos):
    """"dry_main": the main's dry trail, newest first (memory["breath_main_dry"], _keep_main_dry)."""
    name = (c.main or {}).get("name")
    if not name or name == c.name:
        return []
    return _trail(c, MAIN_DRY, {"source": "main_dry", "member": name}, who=name)


SOURCES = {"dry_own": dry_own, "dry_member": dry_member, "dry_main": dry_main}


def _failed(ep, p):
    """This point (or one within ARRIVE_YD of it) made no progress or was refused this episode."""
    return any(dist(p, f) <= ARRIVE_YD for f in ep.get("failed") or [])


def _ref(ref, pos, p):
    return {"to_ref": dict(ref, yd=round(dist(pos, p), 1), yd_2d=round(_d2(pos, p), 1))}


def up_cap(ref):
    """How far above where it is a dry point of this source may lie: DRY_MEMBER_MAX_UP_YD for one where a teammate
    stands right now (source "member": dry_member's, also in dry_any), DRY_MAX_UP_YD for its own way in and the main's
    (Supervisor msg_b573c176f050 (1) as refined in msg_f00e1f36899d; review-small4-followup-20261210 low 3)."""
    return DRY_MEMBER_MAX_UP_YD if (ref or {}).get("source") == "member" else DRY_MAX_UP_YD


def _high(pos, p, ref):
    """More than its source's cap (up_cap) above where it is now (a bridge deck over the river): no dry point it climbs
    out at (review-small4-20261210 low 4, Supervisor msg_ce1b1a40d89b; in every tier, dry_any too)."""
    me, its = _z(pos), _z(p)
    return me is not None and its is not None and its - me > up_cap(ref)


def _dry(c, way, pos, r, ep):
    """A dry way's point: the first of its source's points (in the source's order) at least MIN_AWAY_YD away in 2-D,
    at most its source's cap above it (up_cap: 8 yd for a teammate's point, else 4), within reach_yd of the seconds
    left, not failed this episode -> (point, {"to_ref"}) or (None, why: none (no point) / near (only points straight
    above) / high (above the cap) / far (out of reach) / failed)."""
    reach, seen = reach_yd(r["left_s"]), set()
    for p, ref in SOURCES[way](c, pos):
        if _d2(pos, p) < MIN_AWAY_YD:
            seen.add("near")
        elif _high(pos, p, ref):
            seen.add("high")
        elif dist(pos, p) > reach:
            seen.add("far")
        elif _failed(ep, p):
            seen.add("failed")
        else:
            return list(p), _ref(ref, pos, p)
    return None, next((w for w in ("failed", "far", "high", "near") if w in seen), "none")


def _any_dry(c, pos, ep):
    """"dry_any": the nearest known dry point of the three sources at another x, y (more than ARRIVE_YD in 2-D) and at
    most its source's cap above it (up_cap: a teammate's point 8 yd, the trails 4), also one nearer than MIN_AWAY_YD or
    out of reach, not failed -> (point, {"to_ref"}) or (None, "none")."""
    best = None
    for way in DRY_WAYS:
        for p, ref in SOURCES[way](c, pos):
            if _high(pos, p, ref):
                continue                       # a bridge deck above it: not even as the last resort (low 4)
            if _d2(pos, p) > ARRIVE_YD and not _failed(ep, p) and (best is None or dist(pos, p) < best[0]):
                best = (dist(pos, p), p, ref)
    return (list(best[1]), _ref(best[2], pos, best[1])) if best else (None, "none")


def _up_point(pos):
    return [round(float(pos[0]), 2), round(float(pos[1]), 2), round(_z(pos) + UP_YD, 2)]


def _target(c, how, pos, r, ep):
    """-> (point, extra log fields) for a way that has a point now, else (None, why not: none / near / far / failed /
    here / tried)."""
    if how in SOURCES:
        return _dry(c, how, pos, r, ep)
    if how == "up":
        return (None, "tried") if ep.get("up_n", 0) >= UP_TRIES else (_up_point(pos), {})
    if how in ("air", "air_far"):
        air = c.memory.get(AIR) or {}
        if not air.get("pos"):
            return None, "none"
        if air.get("map") is None or air["map"] != c.my.get("map"):
            # another map's (a ride, a portal) or one not known: never a point to swim to (Supervisor msg_8cbe952e2525;
            # an older point without "map" too)
            return None, "map"
        if dist(pos, air["pos"]) <= ARRIVE_YD:
            return None, "here"
        if how == "air" and dist(pos, air["pos"]) > reach_yd(r["left_s"]):
            # out of reach as a dry point would be (review-small4-20261210 medium 1): one it cannot swim to in the air
            # left keeps making progress all the way and stood before dry_any's near points until it drowned. "far"
            # only orders the ways: "air_far", the last one, is the same point without this check
            # (review-small4-followup-20261210 medium 2: with nothing else known b683005 held and drowned; reach_yd
            # is a cautious guess, 60 yd with 22 s left are 12.8 s of straight swimming)
            return None, "far"
        if _failed(ep, air["pos"]):
            return None, "failed"
        return list(air["pos"]), {"air_age_s": round(c.now - air["t"], 1)}
    return _any_dry(c, pos, ep)


def up_first(ep):
    """A "shallow" surfacing whose air was less than UP_FIRST_DZ above it (_pick's up-first; t_stalled's exemption)."""
    sh = ep.get("shallow") or {}
    return ep.get("surfacing") == "shallow" and _num(sh.get("air_dz")) and sh["air_dz"] < UP_FIRST_DZ


def _pick(c, pos, r, ep):
    """The first way in WAYS with a point now -> (way, point, extra, {skipped way: why}, again); every known point
    failed: they count again once (again True, ep["failed"] emptied; "up" stays tried); nothing at all: way None."""
    # wow commander msg_49e5979142f6 (2): a "shallow" surfacing (stage 1, stopped a moment just under the surface,
    # air a step away; 2026-12-14 05:35 / 05:38 Owentank mid-swim was taken back 9-23 yd to its start, dry_own): "up"
    # where it is first, the dry ways only after that try
    # where the air was less than UP_FIRST_DZ above it (just under the surface; Duskwood 08:41 / Menethil 12-10 with
    # their air 2.4-2.5 yd up still take the dry ways first, as before)
    ways = ("up",) + tuple(w for w in WAYS if w != "up") if up_first(ep) else WAYS
    for again in (False, True):
        skipped = {}
        for way in ways:
            to, extra = _target(c, way, pos, r, ep)
            if to is not None:
                return way, to, extra, skipped, again
            skipped[way] = extra
        if again or not ep.get("failed"):
            return None, None, {}, skipped, again
        ep["failed"] = []
    return None, None, {}, {}, False   # not reached


def _go(c, why, **kw):
    """A new pick (why: first / refused / no_progress; "found" when nothing was known before) and its move, or HOLD
    when no way is known (_move)."""
    ep, r, pos = _ep(c), _r(c), c.my["pos"]
    old = ep.get("up")
    if old is not None and old["how"] == "none":
        why = "found"
    how, to, extra, skipped, again = _pick(c, pos, r, ep)
    if how == "up":
        ep["up_n"] = ep.get("up_n", 0) + 1
    return _move(c, how, to, why, **kw, **extra, **({"skipped": skipped} if skipped else {}),
                 **({"again": True} if again else {}))


def _move(c, how, to, why, keep=False, **kw):
    """The move of this way to `to` (how None: no way known, HOLD); a "surface" line when the way is chosen or changes
    (why not None, or another way; for "none" only its first one); a new progress window unless keep (the same way sent
    again before a verdict)."""
    ep, r, pos = _ep(c), _r(c), c.my["pos"]
    old = ep.get("up")
    here = [float(pos[0]), float(pos[1]), _z(pos)]
    shown = how or "none"
    same = keep and old is not None and old["how"] == shown
    if how is None:
        if old is None or old["how"] != "none" or why == "first":
            log(c, "surface", lambda: {"how": "none", "why": why, "from": _p(pos), "to": None, "left_s": r["left_s"],
                                       "reach_yd": round(reach_yd(r["left_s"]), 1), **kw})
    elif why is not None or old is None or old["how"] != how:
        log(c, "surface", lambda: {"how": how, "why": why, "from": _p(pos), "to": _p(to), "left_s": r["left_s"],
                                   "reach_yd": round(reach_yd(r["left_s"]), 1), **kw})
    ep["up"] = {"how": shown, "to": to, "t": c.now, "since": old["since"] if same else c.now,
                "from": old["from"] if same else here}
    if old is not None and old["how"] == shown and old.get("to") == to and old.get("there_t") is not None:
        ep["up"]["there_t"] = old["there_t"]     # the same point again: when it first got there stays (low 3)
    if how is None:
        return HOLD    # nothing known to swim to: nothing else either (a follow, a cast bar); looked at again in RESEND_S
    ep["sends"] = ep.get("sends", 0) + 1
    if ep.get("surface_z") is None:
        ep["surface_z"] = _z(pos)
    return {"do": "move", "pos": to, "why": f"breath {r['left_s']:.0f} s left: surface ({how})"}


def _again(c, keep):
    """The same way again: "up" from where it is now, a point way to the same point, "none" a new look (_go)."""
    up = _ep(c)["up"]
    if up["how"] == "none":
        return _go(c, None)
    to = _up_point(c.my["pos"]) if up["how"] == "up" else up["to"]
    return _move(c, up["how"], to, None, keep=keep)


def _fail(ep):
    """The current way's point made no progress or was refused: failed for the episode ("up" counts its tries)."""
    up = ep.get("up") or {}
    if up.get("how") not in (None, "up", "none") and up.get("to"):
        ep.setdefault("failed", []).append(list(up["to"]))


# ---------- the rows' conditions and thens ----------
def _ep(c):
    return c.memory.get(EPISODE) or {}


def _r(c):
    return (c.flags.get("breath") or {}).get("r") or {}


def _due(c):
    """prepare's verdict for this pass (due()); None when prepare did not run or failed."""
    return (c.flags.get("breath") or {}).get("due")


def progress(c):
    """Yards of progress in the current window: risen (up), or come closer to the point (the dry ways, air); arrived
    there (within ARRIVE_YD in 2-D: the server keeps a swimmer's z) with the bar still draining is none (the point is no
    way out; judged only on a status read after it first got there: the row surface_there holds before, review-small4-
    20261210 low 3); "none" (no way known) none."""
    up, pos = _ep(c)["up"], c.my["pos"]
    if up["how"] == "none":
        return 0.0
    if up["how"] == "up":
        return _z(pos) - up["from"][2]
    if _d2(pos, up["to"]) <= ARRIVE_YD:
        return 0.0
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
    """Less than RESEND_S since the last surfacing move (or the last look for a way)."""
    return bool(_due(c)) and c.now - _ep(c)["up"]["t"] < RESEND_S - TICK_SLACK_S


def w_unjudged(c):
    """The status predates RESEND_S of this way: no verdict on its progress yet."""
    return bool(_due(c)) and _r(c)["read_t"] < _ep(c)["up"]["since"] + RESEND_S - TICK_SLACK_S


def w_there_unread(c):
    """At this way's point (within ARRIVE_YD in 2-D; there_t: _note_there) with a status read before it first got
    there: no "there without air" verdict yet (review-small4-20261210 low 3: such a status still says draining)."""
    if not _due(c):
        return False
    up = _ep(c)["up"]
    t = up.get("there_t")
    return (t is not None and up["how"] not in ("up", "none") and _d2(c.my["pos"], up["to"]) <= ARRIVE_YD
            and _r(c)["read_t"] < t)


def w_stalled(c):
    """This way made less than RISE_MIN_YD of progress in its window."""
    return bool(_due(c)) and progress(c) < RISE_MIN_YD


def t_unfollow(c):
    ep, r, why = _ep(c), _r(c), _due(c)
    ep["unfollowed"], ep["surfacing"] = c.now, why
    if why == "shallow":
        ep["shallow"] = shallow(c)   # _pick: "up" first when its air was just above (msg_49e5979142f6 (2))
    early, pos = why in EARLY, c.my.get("pos")
    log(c, "unfollow", lambda: {"early": early, "following": bool(c.memory.get("follow")), "left_s": r["left_s"],
                                "at": _p(pos), **({"main_up": True} if why == "main_up" else {}),
                                **({"shallow": shallow(c) or True} if why == "shallow" else {})})
    stuck_note = " (stuck under water)" if early else ""
    return {"do": "stop_follow", "why": f"breath {r['left_s']:.0f} s left{stuck_note}: stop following, then surface"}


def t_first(c):
    began = _ep(c).get("surfacing")
    return _go(c, "first", **({"early": True} if began in EARLY else {}),
               **({"main_up": True} if began == "main_up" else {}))


def t_refused(c):
    ep, res = _ep(c), (c.last or {}).get("result") or {}
    ep["stalls"] = (ep.get("stalls") or 0) + 1
    ep["up"]["refused"] = True
    _fail(ep)
    return _go(c, "refused", error=str(res.get("error") or "")[:160])


# unstuck under water (wow commander 2026-12-12 msg_b7cea7cbbe26: 23:4x Owenheal stuck at z -21 with 33 s of air,
# move_to / decide.manual no help, the server's unstuck freed him; Owentank and Owenlight drowned at -4451,-4241):
# surfacing due and either UNSTUCK_FAILS ways tried without progress or still (STUCK_YD) for UNSTUCK_STILL_S -> the
# server's unstuck (out of combat only, once every 10 min): refused or on cooldown -> the surfacing rows go on.
UNSTUCK_FAILS, UNSTUCK_STILL_S = 2, 30.0
UNSTUCK_KEY = "breath_unstuck"   # memory: {"t": its last try, "until": not before (the server's ready_in_s / 600 s)}
UNSTUCK_COOLDOWN_S = 600.0
STILL = "breath_still"           # memory: {"pos", "since"}: where it has stood (within STUCK_YD) and since when


def _still_for(c):
    """Seconds it has stayed within STUCK_YD of one place (memory STILL, kept by prepare)."""
    st = c.memory.get(STILL) or {}
    return c.now - st["since"] if st.get("since") is not None else 0.0


def _note_still(c, pos):
    st = c.memory.get(STILL)
    if not pos:
        return
    if not st or dist(st["pos"], pos) >= STUCK_YD:
        c.memory[STILL] = {"pos": list(pos), "since": c.now}


def w_unstuck(c):
    """Surfacing due, out of combat, the server's unstuck not on cooldown (memory), and stuck: UNSTUCK_FAILS ways failed
    this episode, or still for UNSTUCK_STILL_S."""
    if not _due(c) or fighting(c):
        return False
    u = c.memory.get(UNSTUCK_KEY) or {}
    if c.now < (u.get("until") or 0.0):
        return False
    ep = _ep(c)
    # still for 30 s counts once a surfacing way was tried this episode (the dry ways first: they are usually nearer)
    return (ep.get("stalls") or 0) >= UNSTUCK_FAILS or (ep.get("up") is not None and _still_for(c) >= UNSTUCK_STILL_S)


def t_unstuck(c):
    r, ep = _r(c), _ep(c)
    c.memory[UNSTUCK_KEY] = {"t": c.now, "until": c.now + RESEND_S * 2}   # the result's learn sets the cooldown
    log(c, "unstuck", lambda: {"level": "警告", "left_s": r.get("left_s"), "at": _p(c.my.get("pos")),
                               "failed_ways": ep.get("stalls") or 0, "still_s": round(_still_for(c), 1)})
    return {"do": "unstuck", "why": f"breath {r.get('left_s', 0):.0f} s left, stuck under water: unstuck"}


def learn_unstuck(c, action, result):
    """After an unstuck: accepted -> not again for UNSTUCK_COOLDOWN_S; refused -> its ready_in_s (or the cooldown)
    and a warning line; the surfacing rows go on either way."""
    if (action or {}).get("do") != "unstuck":
        return
    u = c.memory.setdefault(UNSTUCK_KEY, {})
    res = result or {}
    if res.get("ok"):
        u["until"] = c.now + UNSTUCK_COOLDOWN_S
        log(c, "unstuck_done", lambda: {"reply": str(res.get("reply") or "")[:160]})
        ep = _ep(c)
        if ep:
            ep["failed"], ep["up_n"], ep["up"], ep["stalls"] = [], 0, None, 0   # a new place: the ways count again
            ep.pop("shallow", None)   # review-surface2 3: its old air point says nothing here: no "up" first again
    else:
        m = re.search(r"ready_in_s['\"]?\s*[:=]\s*(\d+)", str(res.get("error") or ""))
        u["until"] = c.now + (float(m.group(1)) if m else UNSTUCK_COOLDOWN_S)
        log(c, "unstuck_refused", lambda: {"level": "警告", "error": str(res.get("error") or "")[:160],
                                           "retry_in_s": round(u["until"] - c.now)})


def t_hold(c):
    return HOLD


def t_resend_keep(c):
    return _again(c, keep=True)


def t_stalled(c):
    ep = _ep(c)
    # review-surface2 4: the "up" tried first of a shallow surfacing is no stall towards UNSTUCK_FAILS (unstuck after
    # two dry ways, as before the up-first)
    if not ((ep.get("up") or {}).get("how") == "up" and up_first(ep)):
        ep["stalls"] = (ep.get("stalls") or 0) + 1
    yd = round(progress(c), 1)
    _fail(ep)
    return _go(c, "no_progress", progress_yd=yd)


def t_resend(c):
    return _again(c, keep=False)


# One table (the pattern of tank.py FAR_LOCK, user 2026-12-07 "简单易懂，容易扩展，容易维护"). Read it top to bottom: the
# first case whose condition holds decides; every condition first asks due() (prepare's verdict: stage 3, or stage 2
# stuck / already surfacing), so outside it no row holds and the tree goes on. Tests: decide/tests/test_breath.py Table.
#   then (always HOLD or an action, never None: a None would fall through to the next row)
#         t_unfollow     stop_follow (W1)
#         t_first        the first way (_pick: a dry point first; HOLD when no way is known)
#         t_refused      the next way at once (the server refused this one)
#         t_hold         nothing this round
#         t_resend_keep  the same way again, the same progress window ("none": a new look)
#         t_stalled      the next way (no progress)
#         t_resend       the same way again, a new progress window
LEAVE_EVERY_S, LEAVE_TRIES = 3.0, 2   # aboard_leave: leave_transport this often, at most this many times an episode


def w_aboard_leave(c):
    """Aboard with the bar draining (due "aboard"; gate.transport lets the round through then): leave_transport,
    LEAVE_EVERY_S apart, LEAVE_TRIES at most an episode; then the usual surfacing rows."""
    if _due(c) != "aboard":
        return False
    ep = _ep(c)
    return ep.get("left_n", 0) < LEAVE_TRIES and c.now - ep.get("left_t", -1e9) >= LEAVE_EVERY_S - TICK_SLACK_S


def t_aboard_leave(c):
    ep, r = _ep(c), _r(c)
    ep["left_n"], ep["left_t"] = ep.get("left_n", 0) + 1, c.now
    ep.setdefault("surfacing", "aboard")
    log(c, "aboard_leave", lambda: {"n": ep["left_n"], "left_s": r["left_s"], "at": _p(c.my.get("pos"))})
    return {"do": "leave_transport", "why": f"breath {r['left_s']:.0f} s left aboard: off the transport, then surface"}


TABLE = (
    # case               condition    then
    ("aboard_leave",     w_aboard_leave, t_aboard_leave),   # 在交通工具上、呼吸条在掉（在船底下、或下船后标志没更新）：
                                                       # 先 leave_transport，再照常上浮 (指挥官 2026-12-13
                                                       # msg_368187ba1c48 / msg_617efcead327)
    ("unfollow",         w_unfollow,  t_unfollow),     # 上浮第一步先停掉服务器跟随：12-09 两人被跟随按在水下 75 秒；下一轮
                                                       # 再上浮 (Supervisor msg_9405d7109706 W1)
    ("unstuck",          w_unstuck,   t_unstuck),      # 卡在水下：上浮试了 2 个点没进展，或 30 秒没动、不在战斗：用服务器的
                                                       # unstuck（10 分钟一次）；冷却中或被拒：照常上浮、往岸点走 (指挥官
                                                       # 2026-12-12 msg_b7cea7cbbe26)
    ("surface_first",    w_first,     t_first),        # 停了跟随的下一轮：先去 8 码外够得着的干地（自己的来路 → 站在干地上
                                                       # 的队友 → 主力的来路），都没有才往正上方试一次：12-10 杜斯伍德河里
                                                       # 服务器把游泳的 z 定在 19.2，往上 11 次都没动 (Supervisor
                                                       # msg_5486c43a8f97 A；以前先往正上方 z+30，用户 2026-12-05)
    ("surface_refused",  w_refused,   t_refused),      # 服务器拒绝了这一步：这个点作废，马上换下一个 (用户 2026-12-05
                                                       # surface-before-drowning；Supervisor msg_9405d7109706 W2、
                                                       # msg_5486c43a8f97 A)
    ("surface_wait",     w_wait,      t_hold),         # 发出不到 3 秒：什么都不发，读条会打断游泳，跟随、攻击会把人拉回
                                                       # 水下 (用户 2026-12-05 surface-before-drowning)
    ("surface_unjudged", w_unjudged,  t_resend_keep),  # status 是这一种开始前读的，还判不了有没有进展：照原样重发
                                                       # (用户 2026-12-05 surface-before-drowning)
    ("surface_there",    w_there_unread, t_hold),      # 到了那个点（水平 3 码内），status 却是到之前读的（比位置旧
                                                       # 0.3–1.3 秒）：先不动，等到了以后读的 status 再判有没有气，不把
                                                       # 岸边点误判成没进展 (审查 review-small4-20261210 低 3)
    ("surface_stalled",  w_stalled,   t_stalled),      # 3 秒没上升 / 没靠近 1 码（到了还没气也算）：这个点作废，重新从干地
                                                       # 挑起，正上方只试一次 (Supervisor msg_9405d7109706 W2、
                                                       # msg_5486c43a8f97 A)
    ("surface_on",       lambda c: bool(_due(c)), t_resend),   # 有进展：照原样每 3 秒重发 (用户 2026-12-05
                                                               # surface-before-drowning)
)

# first node of every tree (the paladin: after its self_save); the group name stays "A_breath" (older log lines)
RULE = Group("A_breath", *(Rule(n, w, t) for n, w, t in TABLE), prepare=prepare)
