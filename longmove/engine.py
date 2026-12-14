"""The long move's decisions: one tick a second. Per tick at most one movement order per character; the fly
segment's last tick sends each member its flight_map and fly together (they must leave together).

A move = the route module's plan (route/service.py RouteService.route, from the main to the destination) walked
segment by segment:
  walk   the main (the party's main from module 2, normally Owentank) walks; Owenlight / Owenblade are told to
         follow it (server follow, again when one is farther than follow_yd, at most every follow_every_s); the
         healer's and the mage's guards follow the main themselves (follow_skip: a follow from here would cut their
         out-of-combat cast bars). The main's own walk: path_plan from where it stands to the segment's end, then
         move_to a point step_yd ahead along those checkpoints (swim_step_yd while it swims), the next one when it is
         within _lead (step_lead_yd, at most a quarter of the step, at least reach_yd) of the last; a walk segment
         followed by another walk hands over that far from its end (_hand_over; wow commander 2026-12-13
         msg_f84fd153e78b: 100 yd steps, no stand between steps or segments). The start of the move's first walk segment and of the walk after a ride (fly /
         boat / link; not a walk after a walk: START_AFTER) (D', Supervisor msg_9399531c52e9): while the
         main is within start_yd of where the segment began and has walked less than start_s, its steps are at most
         start_step_yd, and before each step (the first one too) every companion here must be within
         start_group_yd of it (at least follow_yd: closer than that nobody is told to follow), else no step: it waits
         for him (wait key start), straggle_max_s at most -> the straggler's stop. 2026-12-10 00:39:40 Thunder Axe
         Fortress the first step went 31 yd off while Owenheal, whose server follow had silently ended, stood.
         While it swims a step's z is raised to a floor just under the water's surface,
         x, y as they are (W6a, Supervisor msg_dc6439b3ec7c, not field-tested yet: _swim_floor). One move_to walks at
         most ~150 yd (server rule), so a short step also bounds how
         far the main runs on. truncated: walk to its end and plan again; partial short of the end, portal, too_long,
         no_path, shortcut: stop and hand back (user principle: unknown terrain goes to the model).
  fly    a flight master seen near the main (collector sightings, role flightmaster) -> every member walks to it
         -> nobody in a fight (a hold does not count here: nobody can take a flight in combat) -> flight_map for each
         (the destination must be listed for everyone: each character discovers its own nodes) -> fly for each -> wait
         until all have taken off and landed. One hop per segment (the plan gives one per flight path). Every
         flight_map answer is learnt (deps.save_nodes: who has discovered which node, who lacks which); a hop someone
         lacks makes it plan again from here avoiding every node anyone lacks (max_replans), before it gives up.
         Every plan avoids the nodes anyone is known to lack, and the request's own avoid list (field test 1: a plan
         over Thorium Point / Morgan's Vigil the party never discovered).
  tram   (a route link of type tram, longmove/links.json: the Deeprun Tram between the Ironforge and Stormwind
         entrances on map 0; field test 2 asked for it) everyone walks into the entrance (map 0 -> tram_map) -> to
         the platform (tram_platforms, points the executor stood on) -> the car the members' looks list (collector
         snapshot "transports", type tram) -> once it waits there, everyone walks up to it -> all board
         in one tick while it is docked with min_board_s or more left -> every tick: is the car docked again far from
         where they boarded -> all leave in one tick -> everyone walks into the exit nearest that station (tram_exits)
         -> all on map 0: the next segment.
  boat   at the planned pier: a ship / zeppelin docked within ship_near_yd of it with min_board_ship_s or more left
         -> all board in one tick -> when it is docked within ship_far_yd of the destination pier, all leave.
         The walk to a ship's pier ends at the land wait point, ship_wait_yd back along its route, not at the pier
         point on the water; the wait moves to the walk's last dry checkpoint when that point is in the water (fix
         round: within DRY_MAX_YD of the pier and walked back in less than half the stop's docked time, ship_dock_s;
         one ship missed from there: the next wait at the wait point again), and
         those a ship docked around are boarded with board_transport once it docked (small-3 item 1: _ship_wait_cut,
         _land_check, _carried). Before it sails each member counted aboard is checked (swimming, breath draining,
         more than DECK_LOW_YD below the main): board_transport again, then move_to the main on deck (only with time left
         for the way back before it sails, review-small3-20261210 item 1); while it sails
         one deck_breath line a member whose breath drains (small-3 item 2: _deck_check). Someone still under the deck
         (a fresh status read after his last fix: aboard, swimming or the breath draining; extra fix round,
         Supervisor msg_2269fa712ca3) within ALL_OFF_S of it sailing: all five leave_transport, once a trip, and wait
         for the next ship at
         the walk's last dry checkpoint (fix round item 4, Supervisor msg_cd24e1ad16cd: _last_resort; none known:
         on the pier ship_wait_yd off the ship, follow-up 2 item 1). One in the water beside the docked ship whose
         board_transport fails twice while his breath drains is handed to the guards (one move_to to the shore,
         nothing more from here; the others leave in that time: follow-up 2 item 3, Supervisor msg_e1df68322981:
         _handoff).
         A ride never pauses once someone is aboard; a member left behind (the car / ship moved off without him)
         stops the move with split. While riding the main is never moved (no halt: move_to is not allowed aboard).
  link of another type / hearth   not done: stop with the segment's how, the agent does that one and starts again.

Waits (no orders this tick; the guards decide as usual) and pauses:
  - the party fights: module 2's travel state released / fight, or a member in combat / attacked while that state
    is not hold. In a hold (user rule 赶路不还手: attacked while travelling, every hp >= 50 %, few normal mobs) the walk
    goes on, that is what the hold is for. While module 2 still says travelling the walker sends nothing for
    hold_grace_s (its verdict comes a round later). Entering the pause, the main is stopped where it stands only
    when module 2 has not yet called it a fight and the main itself is not in it (otherwise its guard leads it);
  - the big retreat (module 2) runs; a member on a flight / transport outside a fly segment;
  - a live sheep (G2, Supervisor msg_b282b61c5973, the user's rule via msg_15b81ba90095: "当还有被变羊后的怪没有击杀的时候，
    不能向下一个目标移动，要把变羊后的怪物也击杀"): with no other pause, while the live guards' marks (deps.sheep: data/marks
    merged by decide/marks.py read_all, never data/marks-dry, expired ones dropped, one the tank opened on left out)
    show a sheep, the walk pauses (key sheep, a fight pause: FIGHT_KEYS; the main is not stopped, its guard leads it,
    the tank opens on the sheep: decide/trees/tank.py sheep_only): no start, no next step, no loot walk, no flight;
    once none is left, calm_s, the rest and the loot as after a fight, then the walk goes on. A read that fails
    (longmove/sheep.py SheepWatch): the last good read's sheep still running count; none known, it waits READ_TRIES
    reads at most, then goes on as if none were left (a sheep_read line: failed, gave_up); never a stop;
  - a member farther than group_yd from the main: the main is stopped and waits (straggle_max_s -> stop); but one
    whose guard waits ashore for a swimming main to leave the water (its decision record's shore_wait, small-4 B; only
    a follow_skip member, the healer or the mage: the others longmove follows itself, review-small4-followup-20261210
    medium 1): the main walks back beside him, then the move stops and hands back, the place goes into the water memory
    (_shore_back; review-small4-20261210 medium 2, Supervisor msg_ce1b1a40d89b);
  - at a walk segment's start (D' above): a companion farther than start_group_yd: no step until he is within it
    (the main is not stopped: it stands at its step point), straggle_max_s -> the same stop; one of them waiting
    ashore for a swimming main (the healer's / the mage's shore_wait, as for group_yd above) goes to _shore_back
    instead, the start's time waited not counted (Supervisor msg_f15b3db74045 (1), review-merge-s34-20261210); W6a's
    lift (the step it walks, sent again at the floor the tick it starts to swim) still goes (review-small2-20261210
    item 3), not when the start handed the main to _shore_back in that tick;
  - someone short of air under water (swimming, its breath bar draining: the snapshot's breath, from a status at most
    water_status_max_s old), the main itself included, on a walk segment: the main is stopped where it stands, no new
    step (wait key water, "X 在水下") until nobody is short of air, water_max_s at most -> stop and hand back; no
    follow from here to anyone meanwhile (W5, Supervisor msg_9405d7109706 / msg_f6a3591e5bf6, after 2026-12-09
    12:10:36 Hillsbrad: the walk set off from two members drowning, and 13:05-13:07 Duskwood: it stepped all five
    along a river bed). Since review-breath-w1-w5-20261209: the main itself short of air goes back to its last point
    with air (within water_air_yd) instead of stopping in the water; short of air again within stuck_reset_yd of the
    last time (water_dives_max) -> stop there and hand back (the route goes under water); a fight / rest / data gap
    starts the water wait again, and the straggler wait starts again after a water wait; the dive it counted stays
    counted until nobody is short of air (review-breath-w1-w5-followup-20261209 low 1); a member who was short of
    air gets no follow until he is out of the water with the bar gone or full (he walks to where the main stands
    instead: air_walk, again once the main is AIR_WALK_YD on or after AIR_WALK_S: low 3); with a W6a floor known
    above the swimming main, every halt (this one, a fight pause, a straggler, a stop) is at its x, y on that floor,
    again when the floor rises in the wait (review-breath-w6a-20261209 items 3, 5); the stop for the dives is
    remembered (small-4 C, water.py: its dive points and map in data/longmove/water.json) and a later start that sets
    off within water_memory_yd of such a place, or whose walks pass within water_route_yd of one, is refused, a
    planned route within water_route_yd stops, unless ignore_water (review-small4-20261210 low 5);
  - after a fight / retreat / transport: calm_s without one, then rest while a living member is below rest_hp_pct
    or the healer below rest_mana_pct, or the mage (Owenfrost) drinks or is below rest_mage_mana_pct out of combat
    (its guard drinks / conjures from 40 % until full, decide/trees/mage.py), at most rest_max_s; then the walk is
    planned again from where the main stands. The time spent paused never counts for the straggler / gathering
    timers. Before a start the same wait for the mage alone (wait key rest_start; Supervisor 2026-12-08
    msg_91055706efa4 "longmove 出发前和打完架以后，也等法师喝水");
  - loot (user 2026-12-07 "注意，打完怪，要loot"; config loot 1, a start's "loot": false skips it): once a fight /
    retreat pause on a walk segment is calm, after the rest (the healer has nothing left to heal) or, when the move
    hands back (the retreat / near-end stops below), before that stop, the main's look lists the party's corpses
    (loot_corpses: within loot_yd 30 of the main, no living hostile within loot_enemy_yd 20 (after a retreat
    loot_enemy_retreat_yd 40; an elite / rare elite / boss twice that), not looted); each goes to its loot_owner
    (free for all: by loot+'s first-looter rule, loot_pick: the most usable free slots within 15 yd of the corpse
    without an escort, the main's being free - 4, then the nearest; Supervisor msg_32f5906e5ee8 B / msg_499b7a04d9e2;
    with loot+ hosted and its config saying free for all where the main is, a corpse's loot_owner in the party is
    no owner, as loot+'s), who walks to it (with the main when it is a guard-follower) and loots it
    (loot_reach_yd), loot_corpse_s 10 a corpse, loot_max_s 30 in all; full bags: skipped (bag_full), nothing
    destroyed. Events loot_scan / loot (who, why, the corpse's level, the items' quality as loot+ knows it) /
    loot_done, state looted / bag_full. A new fight ends the stage, and so does
    anyone hit during a hold;
  - a fight (or retreat) that begins within near_fight_yd of the move's end, on its last walk: once it is over the
    move stops (near_target {left_yd}) instead of resting and walking on (field report 5, 2026-12-06 20:53: the end
    was a Nightbane camp's centre; it walked on after the first fight, pulled four more, Owenheal died in the
    retreat). Unknown hostiles at the destination go back to the model;
  - a big retreat (module 2) during the move: once it is over the move stops (retreated {why}) instead of walking
    the same way back into what the party ran from (field report 6, 2026-12-07 00:31-00:33: it resumed three times
    toward Mor'Ladim, elite 35, on the Raven Hill road; Owenheal and Owentank died); resume_after_retreat 1 = the
    old behaviour;
  - the data: no fresh snapshot or module 2 output (stale_max_s -> stop), a member the collector could not read
    this round (unread_max_s -> stop).
Stops: a member dead / ghost, the main changed, a stuck main (moved < stuck_yd in stuck_s, or no checkpoint passed
and not stuck_yd closer to the next one in noprog_s: swinging back and forth; max_strikes times without
stuck_reset_yd of progress between, each strike plans again), a straggler, a failed call, a step the v1 does not do,
a stop request (request_stop: applied at the next tick). Every stop outside the air stops the main where it stands.
A start's stop_short_yd ends the move that many yards (straight line) before its end, the main stopped there.

The estimate (state eta_s = walk_eta_s + fight_eta_s + the other segments' planned seconds):
  walk_eta_s   the walks' yards at route's run speed (7 yd/s) x walk_factor (walking alone took 1.08-1.43 x the plan,
               median 1.21, in the 6 walks of 2026-12-06 19:48-20:22 UTC);
  fight_eta_s  the walks' yards x the fight seconds a yard learnt from the last fight_learn_n finished walk segments
               on the same map (a fight / retreat pause until the walk goes on, the rest after it included; the
               same walks spent 0-15 s every 100 yd, Duskwood the most), fight_s_per_100yd while they cover less
               than fight_learn_min_yd. A walk segment stopped half way teaches nothing.

Everything outside comes through `deps` (live.py in the app, fakes in the tests): view(), call(member, tool, **a),
plan(req), flight_masters(member), clock(), log(event); optional load_nodes() / save_nodes(d) and load_fights() /
save_fights(samples) (what it learnt, kept across moves); notify(to, subject, body, reply_to=None) -> {ok, message_id,
error, kind}: one Orca message (a start's notify, sent from a thread when the move ends); load_outbox() /
save_outbox(entries) (the notifies not sent yet, kept across runs); check_terminal(handle) -> True / False / None (a
notify target before a start); backoff() -> {"on", "pace_s", ...} and pace_wait(member) -> s
(the collector's backoff, live.backoff_of / Live.pace_wait; without them the pacing is as before); call_now(member,
tool, **a) (a stop or a ride's leave sent at once, never held by the backoff pace; without it: call); shore_waits()
-> {member: {"ashore", ...}} (the guards that wait ashore for the main to leave the water, Live.shore_waits; without
it none: the straggler wait as before; review-small4-20261210 medium 2).

The collector's backoff (Supervisor msg_c559a8784f0f, 2026-12-09: "longmove 也跟着采集器的退避放慢（退避期间它的读和移动命令
间隔也拉到 3 秒级），统一一个退避状态，别各自乱重试加重 sidecar 负担"): while the latest snapshot record is fresh and says the
collector backs off (its "backoff"), every game call to a member goes out pace_s (3 s) after the last one to it
(live.Live._enter: per member, as the collector reads each member once a round), and a call refused as busy is sent
again once, pace_s later. The walker holds a call that may as well go on a later tick (_held): the main's path_plan
and step (a held step at the step point clears the stuck history, a held resend does not; a step is resent only
from a reading taken resend_s after it, so a late reading never resends one), follow, the gathering moves, the
flight's flight_map round and its fly round (each to all five in one tick, the flies at least pace_s after the
flight_maps, on that tick's view), the rides' moves, the boards (all in one tick once nobody is held; the car's time
left is judged again then: too little and the party waits for the next), loot's
moves and loot. The stops go at once (deps.call_now; they still count as the member's last call): the halt of the
main (Supervisor msg_931eb11493bf) and the stop of a looter when the move ends while it walks to its corpse
(msg_9760a9a6f6b4 "停止类命令都立刻发"); so do a ride's leaves (the far side's and an early one's off the deck,
msg_52ca00475b5e: "下船时机错过就会坐回去，代价大，调用很少"). The loot scan, a plan request (route's path_plan checks for it too:
live.make_route) and a stuck re-plan wait inside deps (at most pace_s a call). The collector's rounds keep their
period (only its extra reads slow down: collector/runner.py), so the data waits are as always. No fresh record (the
collector stopped): no backoff, the pacing as before. One log line when following it starts / ends (_follow_backoff,
at most one a minute)."""
import hashlib
import json
import math
import os
import threading
import time

from longmove import danger as danger_mod
from longmove import water as water_mod
from longmove import zones as zones_mod
from longmove.sheep import SheepWatch
try:            # pure: loot+'s first-looter rule for the walker's own looting (B); loot+'s trouble never stops the move
    from lootplus import bags as lp_bags
    from lootplus import config as lp_config
    from lootplus import plan as lp_plan
    LP_RULES_ERROR = None
except Exception as _e:  # noqa: BLE001  review-small5-small6-followup-20261210 low 3: the old pick, said once
    lp_bags = lp_config = lp_plan = None
    LP_RULES_ERROR = f"{type(_e).__name__}: {_e}"[:160]

ALIVE = "alive"
GONE = ("dead", "ghost")
FIGHTS_KEPT = 200       # walk segment samples kept for the fight estimate
DANGER_SAVE_S = 30.0    # the high-level mob memory is written at most this often (when it changed)
DANGER_SIGHTINGS_S = 15.0  # the sightings cache and the atlas are read for the memory this often
DANGER_RECENT_S = 30.0     # walking: memory NPC places seen this recently count as in view (an NPC behind a wall,
#                            seen by the NPC-only / wide look, is in no every-round look: the record has no position);
#                            a fresh look does not drop them either (review-danger-fresh-20261209 1)
DANGER_DROP_QUIET_S = 300.0  # a place dropped again within this of its last drop there: no second danger_dropped line
#                              (review-danger-fresh 4: an NPC only an NPC-only look sees now and then)
NUDGE_STILL_YD, NUDGE_STILL_S = 1.0, 3.0   # the start's wait: one who moved less than this for this long walks over
START_AT_MAIN_YD = 15.0  # a walk starting this close to the main is the walk from the main (danger: its route)
START_AWAY_YD = 100.0   # D': a companion farther than this from the main is not waited for at the start (as the
                        # guards' "away", decide/context.py AREA_YD; the group_yd wait holds the walk anyway)
# D' only for the move's first walk and the walk after a ride has landed (a flight; a ship / zeppelin; a tram or
# elevator link), not for a walk that goes on from a walk (make_plan's two halves of a direct walk whose path_plan
# was cut short: the party walks together already; review-small2-20261210 note, the Supervisor to be told)
START_AFTER = ("fly", "boat", "link")
RUN_YD_S = 7.0          # run speed when a plan has no walk to read it from (route's speeds.run_yd_s)
WALK_LEFT_DETOUR = 1.25  # timing: the yards still to walk on the ground are the straight line x this
WAIT_EVENTS = ("segment_done", "end", "stop", "replan")   # GET /api/longmove/wait wakes on these (and fight pauses)
END_EVENTS = ("end", "stop")   # wait?until=end (and start wait_s) wakes only on these
BRIEF_KEYS = ("wait", "wait_key", "remaining_eta_s", "expected_arrival_at", "next_check_in_s", "elapsed_s", "eta_s",
              "strikes", "stopping", "split", "near_target", "retreated", "notify", "looted", "bag_full", "busy_retries",
              "outbox_error", "error", "swim", "stragglers", "heading_ok", "dist_trend", "end_trap")
BRIEF_EVENT_KEYS = ("event", "seq", "t", "key", "why", "n", "kind", "segment", "after_s", "split", "near_target",
                    "retreated")
FIGHT_KEYS = ("fight", "retreat", "sheep")   # the pauses that count as fight time (G2: a sheep left is the fight's end)
BIG_RANKS = ("elite", "rare_elite", "boss")   # loot_corpses: a living one keeps twice the enemy margin
# teleport links (wow commander 2026-12-13 msg_9fdc1d479278: 07:4x Rut'theran, the walks to Darnassus went round the
# tree's roots on the ground; the portal takes one there): a links.json entry of one of these types is walked into
# (its a end: an area trigger) and lands at its b end; no car, no boarding (_teleport)
TELEPORT_TYPES = ("portal", "teleport")
TELEPORT_LAND_YD = 40.0  # a member this close to the b end (its map) has come through
STALE_FLAG_S = 30.0      # leave stage: after the ship sails, this long for a flag on with its leave OK'd to go stale
LEFT_BEHIND_YD = 60.0    # leave stage: a flag on with the ship this far from him is stale (_left_behind)
SHORE_TRIES = 2          # leave stage: move_tos to the stop's dry point before leave_transport (msg_4b37bf5b641e a)
OFF_BERTH_YD = 25.0      # clear stage, no dry point known: swim this far straight away from the berth
SHORE_ARRIVE_YD, SHORE_ARRIVE_DZ = 4.0, 3.0   # clear stage: at a way point this close (2-D) and in height
SHORE_SKIP_YD, SHORE_AIR_S = 8.0, 30.0   # clear stage: an under-water way point skipped (_skip_down)
PORTAL_HOPS_MAX = 3      # path_plan's portals a move goes through at most (_via_portal)
HEADING_HINT_N, HEADING_HINT_S, HEADING_HINT_YD = 3, 900.0, 400.0   # this many heading stops this close: the hint
JUMP_NEAR_YD = 30.0     # start jump: members this close (2-D) to the main are looked at / jump
JUMP_TRAIL_YD = 20.0    # ... the main's own walked points this close (2-D) count for the ground
JUMP_SETTLE_S = 2.0     # ... the plan again this long after the jumps (they land)
JUMP_TRAIL_N = 120      # ... the main's walked points kept (one every 2 yd it moved; across moves)
WET_NEAR_YD = 20.0      # water detours: the remembered water within this of the main is the water it is leaving
DETOUR_SAME_YD, DETOUR_WIDER = 15.0, (3.0, 9.0)   # _detour_same: the same detour point again; wider margins
DETOUR_HERE_YD = 10.0   # _detour_now: detour points all this close to the main (2D) are no way round: no detour
DIR_GAP_S = 3.5         # the heading check (_heading): no walking tick this long (a wait, a pause): its samples again
AIR_TRACK_S = 10.0      # W5: the main's positions kept this long, to find where it stood when its status was read
# W5: a just-surfaced member's walk to where the main stands (air_walk) goes again once the main is AIR_WALK_YD from
# where the last one went, or after AIR_WALK_S (the guard's go() with FOLLOW_MOVE_S / MOVE_SAME_YD; every
# follow_every_s, 5 s, one swimming at the surface fell 35 yd behind and held the walk for him 4 times in 40 s:
# review-breath-w1-w5-followup-20261209 low 3)
AIR_WALK_S, AIR_WALK_YD = 2.0, 4.0
# review-small4-20261210 medium 2 (_shore_back): the main's walk back to a member waiting ashore is sent again this
# often (the server walks a move_to to its end; again in case one was lost or cut short), and it is there this close
# across (else within reach_yd with its status saying it does not swim)
SHORE_BACK_RESEND_S, SHORE_BACK_THERE_YD = 5.0, 3.0
BACKOFF_LOG_S = 60.0    # at most one "backoff" line (following the collector's backoff starts / ends) this often
SURFACE_LOG_YD = 0.5    # W6a: a water surface raised by this much or more gets a swim_surface "set" line
SURFACE_CONFIRM_YD = 0.5   # W6a: someone breathing at the floor less this or higher still shows that surface: it is
#                            kept from there on (else each forget would re-seed it from the main the floor holds 1 yd
#                            under it, and the floor would sink a yard every surface_forget_yd; approved by the
#                            Supervisor, msg_73b10123f57e decision 3)
# W6a fix round (review-breath-w6a-20261209 item 2, Supervisor msg_73b10123f57e decision 2): a member's sample of the
# water surface counts only while its status (swimming, breath) is at most SURFACE_FRESH_S older than its position (a
# diver read with an old "no bar" status is not at the surface; one just ashore with an old "swimming" is not either);
# while the main itself swims and breathes, a sample more than SURFACE_ABOVE_YD above it does not count (logs:
# floating is ~2.4 yd above the breath line, so 3 yd keeps the real surface)
SURFACE_FRESH_S, SURFACE_ABOVE_YD = 1.5, 3.0
SURFACE_RAISE_YD = 0.5   # W6a item 3: in a W5 wait the main goes up again to a floor found or raised by this much
# no "swim" text in these waits (sheep: the G2 pause, the walk does not run there either; review-sheep-only-20261211
# nit 3)
SWIM_QUIET = ("fight", "retreat", "rest", "rest_start", "loot", "grace", "transport", "sheep")
# request_stop(exit=True, how): what loot+'s exit-like stop (B) says in its stop line (Supervisor msg_b3ad6ef05219):
# "exit" the console's quit (the service exits), "stop_all" / "kill_all" its 一键停止全部 / 结束全部 (the service goes on)
EXIT_HOWS = ("exit", "stop_all", "kill_all")
LOOT_SEEN_KEEP_S = 60.0  # the walker's loot times (recent_loots) are kept this long
# small-3 item 1 (Supervisor msg_e1fbdb931e51 / msg_62793c5505ad): the walk before a ship ends within SHIP_WAIT_TOL_YD of
# its land wait point (route's 5 yd point tolerance); the last dry checkpoint of that walk (where the main's status said
# it was not swimming: within reach_yd across and DRY_DZ_YD up or down) becomes the wait point instead when the wait
# point lies in the water or is not known. Fix round (Supervisor msg_09bdbef6c2cc, review-small3-20261210 item 2): if
# it is within DRY_MAX_YD (2-D) of the pier point and the walk from it back to the pier point along the walk's route
# takes less than half the time the ship waits docked there (longmove config ship_dock_s; on land at RUN_YD_S, in the
# water at SWIM_YD_S: 2026-12-10 02:07:30-02:08:05 the main swam 152 yd of the Auberdine shore in 35 s)
SHIP_WAIT_TOL_YD, DRY_DZ_YD = 5.0, 3.0
# wow commander 2026-12-13 msg_daeb828f71f6 (_dock_wet_cut): a pier point this close (2-D) to a ship_dock_s stop is the
# ship's own stop on the water, its z the surface; a route point more than DOCK_WET_DZ below it is on the sea floor (the
# 13:20 path to Theramore's stop ended at z -1.9, the members swam at z -2; the shore it walked down to was z 0.7, the
# jetty's planks some yd higher); not within DOCK_START_YD of where the main stands
DOCK_STOP_YD, DOCK_WET_DZ, DOCK_START_YD = 1.0, 1.0, 5.0
DRY_MAX_YD, SWIM_YD_S = 250.0, 4.35
# small-3 item 2: before the ship sails (docked where they boarded) a member counted aboard who is swimming, whose
# breath drains, or who stands more than DECK_LOW_YD below the main (12-10: Owenlight and Owenblade at z -2.2 under the
# deck, the main on it) gets board_transport again, then, while it still does not show right DECK_FIX_S later, move_to
# where the main stands on deck (a real point), the two in turn every DECK_FIX_S
DECK_LOW_YD, DECK_FIX_S = 1.5, 3.0
# wow commander 2026-12-13 msg_81c854748ec7 (log only): a walk's asked end END_LEVEL_DZ or more above / below the point
# it starts from (the segment's from point, else the main) or path_plan's actual_end, within END_LEVEL_D2 across: one
# end_level line (17:35 Stormwind: z 81 asked 2.8 yd across from the flight master's 109.6, 25 s round before heading)
END_LEVEL_DZ, END_LEVEL_D2 = 15.0, 50.0
# msg_c978cdb08615: a detour point of ours this close across to path_plan's complete end takes that end's z (_end_ground)
END_GROUND_D2 = 2.0
# msg_c80c16075d5c (1): a grind move's crowd at its end: this many living hostiles within this many yd of it, or an
# elite / rare there, stops it as before (2026-12-13 16:26 Badlands C2: 12 mobs round the centre)
NEAR_CROWD_YD, NEAR_CROWD_N = 60.0, 3
# msg_891c0eb736c3 A: a detour point is on the ground when path_plan from the main to it answers one of these
POINT_OK = ("complete", "truncated")
PLAN_TAKEN = ("partial_near", "far")   # msg_666d77ec56aa: plan-time answers taken too (_point_check)
# review-detour-bc item 3: a walk-time detour path_plans at most this many points (each about 1 s in the tick, about
# pace_s ~3 s while the collector backs off; not patient: a busy answer is an error, the point taken unchecked); past
# it, or once a stop is asked, no point is taken (the detour_refused stop names the ones checked). 24: one zone's
# candidates at x1, x3 and x9 (8 each; review-detour-bc2 item 2)
WALK_POINT_CHECKS = 24
# wow commander msg_666d77ec56aa: a plan-time detour point farther than this (2-D) from the main is not path_plan'd
# then: checked when the walk to it starts closer (_detour_now from there, same_stop). 2026-12-13's path_plans by the
# 2-D distance to their target: up to 1,500 yd 275 of 290 complete / truncated, beyond it 2 of 8 no_path
PLAN_CHECK_FAR_YD = 1500.0
POINT_END_DZ = 50.0    # a detour point whose path_plan ends more than this above / below it is not taken (msg_9fb277f6b966)
DECK_LOW_CAP_YD = 2.0   # ... and only while he is less than this below the reference (msg_5fc309f1d59c)
DECK_LOW_FIX_MAX = 2   # only DECK_LOW_YD low, on this ship's flag, breathing: this many fixes at most (msg_081f0a7b4bc3)
# review-small3-20261210 item 1: a move_to on a docked deck may step him off it (the server's own words); his way back
# (the flag off a tick or two late, judged settle s after it changed, then board_transport) must be done before it
# sails: with less than DECK_FIX_S + settle + this many seconds left, or none known, the fix sends board_transport only
DECK_MOVE_MARGIN_S = 2.0
# fix round item 4 (Supervisor msg_cd24e1ad16cd, decision a): this many seconds or less before the ship sails (or less
# than a fix needs: DECK_FIX_S + settle + DECK_MOVE_MARGIN_S) someone still under the deck: all five leave_transport,
# once a trip. Under the deck (extra fix round item 1, Supervisor msg_2269fa712ca3): his status of this tick, fresh
# (status_age_s plus the view's age at most status_s + 1: the newest the collector's schedule gives) and read after his
# last fix or accepted board_transport, says he is aboard and swims or his breath bar drains; DECK_LOW_YD below the
# main alone never (a lower deck level, breathing)
ALL_OFF_S = 10.0
# small-11 A (2026-12-10 22:11-22:14 Silverpine, Supervisor msg_93d1da71e80d): the path index looks this far along the
# path from path[i] for the leg the main stands on after a data gap (Walker._caught_up; step_yd when that is longer:
# a gap can let the main walk a whole step past path[i], review-small11-20261210 low 4)
CARROT_AHEAD_YD = 40.0
GAP_KEYS = ("stale", "unread")   # small-11 B: the waits for data, which pause the no-progress clock (_restart_progress)
# small-11 C (osc22 report 2: 85-95 % of 22:11's stale ticks were one quick tick, the snapshot 3.0-3.7 s old): the
# "stale" wait only on the 3rd tick in a row without a usable view; the 1st and 2nd send nothing and change nothing
# (the main walks on to the step it has, at most step_yd; a fight is the guards' and pauses the walk a tick or two
# late). stale_max_s's stop counts from the 1st as always
STALE_TICKS = 3


def d3(a, b):
    return math.dist(a[:3], b[:3])


def d2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def pt(p):
    """{x, y, z} or [x, y, z] -> [x, y, z] floats, else None."""
    if isinstance(p, dict) and all(isinstance(p.get(k), (int, float)) for k in ("x", "y", "z")):
        return [float(p["x"]), float(p["y"]), float(p["z"])]
    if isinstance(p, (list, tuple)) and len(p) >= 3 and all(isinstance(v, (int, float)) for v in p[:3]):
        return [float(v) for v in p[:3]]
    return None


def lerp(a, b, f):
    return [a[i] + (b[i] - a[i]) * f for i in range(3)]


def r1(p):
    return [round(v, 1) for v in p] if p else None


def gone_target(err):
    """An orca error that says the target terminal does not exist (closed, or a mistyped handle): no retry helps."""
    e = str(err or "")
    return any(k in e for k in ("terminal_not_found", "terminal_handle_stale", "has no live pane"))


def num(v, default):
    """A finite number from v (an int / float / numeric string), else default."""
    if isinstance(v, bool):
        return default
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return f if math.isfinite(f) else default


def utc_text(ts):
    """Epoch seconds -> 'YYYY-MM-DDTHH:MM:SSZ' ('?' when there are none)."""
    try:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(ts)))
    except (TypeError, ValueError, OverflowError, OSError):
        return "?"


def point_of(spec):
    """'<map>:x,y,z' -> (map id, [x, y, z]), else None."""
    try:
        m, xyz = str(spec).strip().split(":", 1)
        p = [float(v) for v in xyz.replace(" ", "").split(",")]
        if len(p) != 3 or not all(math.isfinite(v) for v in p):
            return None
        return int(m), p
    except (ValueError, TypeError):
        return None


def node_ids(answer):
    """The node ids in a flight_map answer (every int under a key node / node_id / id, any depth)."""
    out = set()

    def walk(x):
        if isinstance(x, dict):
            for k in ("node", "node_id", "id"):
                v = x.get(k)
                if isinstance(v, int) and not isinstance(v, bool):
                    out.add(v)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(answer)
    return out


def short_of_air(m):
    """A member record (live.member_view) in water with its breath bar draining (the collector's status field breath,
    as decide/trees/breath.py reads it): short of air. A bar recovering, no bar (it breathes) or a record without the
    field: not. W5, Supervisor msg_9405d7109706."""
    b = m.get("breath") if isinstance(m, dict) else None
    return bool(m.get("swimming")) and isinstance(b, dict) and b.get("state") == "draining"


def air_of(m, extra_s=0.0, max_age_s=math.inf):
    """A member record's air as far as a fresh status says: "short" (short_of_air), "ok" (it breathes: not in water,
    or its bar not draining) or None (not known: its status was never read, or status_age_s plus extra_s, the view's
    own age, is more than max_age_s; the guard does not use a status older than breath.STALE_S either:
    review-breath-w1-w5-20261209 item 7)."""
    age = num(m.get("status_age_s"), None) if isinstance(m, dict) else None
    if age is None or age + extra_s > max_age_s:
        return None
    return "short" if short_of_air(m) else "ok"


def dry_again(m):
    """Out of the water with the breath bar gone or full: the end of a just-surfaced member's follow delay (W5,
    review-breath-w1-w5-20261209 item 2; the guard's breath.surfaced_lately ends on the same)."""
    b = m.get("breath") if isinstance(m, dict) else None
    if not isinstance(m, dict) or m.get("swimming"):
        return False
    if not isinstance(b, dict):
        return True
    left, full = num(b.get("remaining_sec"), None), num(b.get("max_sec"), None)
    return left is not None and full is not None and left >= full


def route_rest(path, p):
    """p's nearest point on the route `path` (point to point, 3-D) -> (yards along the route from that point to its
    end, yards from p to that point); (None, None) without a route. Ties: the earlier leg."""
    if not path:
        return None, None
    if len(path) == 1:
        return 0.0, d3(p, path[0])
    suf = [0.0] * len(path)
    for k in range(len(path) - 2, -1, -1):
        suf[k] = suf[k + 1] + d3(path[k], path[k + 1])
    best = None
    for k in range(len(path) - 1):
        a, b = path[k], path[k + 1]
        ab = [b[i] - a[i] for i in range(3)]
        ll = sum(x * x for x in ab)
        f = 0.0 if ll <= 0.0 else max(0.0, min(1.0, sum((p[i] - a[i]) * ab[i] for i in range(3)) / ll))
        off = d3(p, [a[i] + ab[i] * f for i in range(3)])
        if best is None or off < best[1] - 1e-9:
            best = (suf[k + 1] + (1.0 - f) * math.sqrt(ll), off)
    return best


def seg_near(p, a, b):
    """p's nearest point on the segment a-b (3-D) -> (yards from p to it, yards from a to it along the segment)."""
    ab = [b[i] - a[i] for i in range(3)]
    ll = sum(x * x for x in ab)
    f = 0.0 if ll <= 0.0 else max(0.0, min(1.0, sum((p[i] - a[i]) * ab[i] for i in range(3)) / ll))
    return d3(p, [a[i] + ab[i] * f for i in range(3)]), f * math.sqrt(ll)


class Walker:
    def __init__(self, deps, cfg):
        self.deps, self.cfg = deps, cfg
        self.phase = "idle"          # idle / moving / arrived / stopped
        self.why = None              # the last stop / arrival reason, for the page
        self.split = False           # stopped with some members in the air and some not
        self.wait = None             # None or (key, text)
        self.req = None
        self.plan = None
        self.segments = []
        self.seg_i = 0
        self.main = None
        self.events = []
        self.w = None                # the walk segment's state
        self.f = None                # the fly segment's state
        self.r = None                # the ride (tram / boat) segment's state
        self.aboard = False          # someone was on a transport at the last tick (no halt then)
        self.stop_req = None         # request_stop(): applied at the next tick
        self.exit_req = None         # request_stop(exit=True): loot+'s exit stop (B) first, at the next tick / _stop /
                                     # start; its how (EXIT_HOWS)
        self.last_mp = None          # the main's last known position (a halt without fresh data)
        self.replans = 0
        self.eta_s = None            # walk_eta_s + fight_eta_s + the rest as planned (module docstring)
        self.walk_eta_s = self.fight_eta_s = None
        self.fight_rate = None       # [{map, s_per_100yd, samples, yd}] the fight estimate used
        self.start_map = None        # the main's map at the start: a segment without its own map
        self.pause_t0 = None         # a fight / retreat pause began then (closed when the walk goes on)
        self.seg_paused = 0.0        # fight seconds in this segment
        self.near_fight = None       # left_yd: a fight began this close to the move's end (stop once it is over)
        self.near_crowd = None       # left_yd: a grind move's fight past its own near_fight_yd: the crowd check due
        self.near_crowd_stop = None  # the crowd that turned it into the stop (its text)
        self.near_resumes = 0        # near fights this move walked on after (near_resume_max)
        self.portal_hops = 0         # path_plan portals spliced in this move (_via_portal)
        self.near_target = None      # {left_yd}: the move stopped for that (state / stop event)
        self.heading = None          # the walk's heading check (_heading): {"ok", "dist_trend", ...} or None
        self.end_trap = None         # the end's way back (_end_probe) when it failed: {"to", "status", ...} or None
        self.end_high_said = set()   # the ends _end_high warned of this move (rounded x, y, z)
        self.end_level_said = set()   # the ends _end_level warned of this move
        self.retreat_seen = None     # module 2's retreat why: a retreat happened during this move
        self.retreated = None        # {why}: the move stopped after a retreat (state / stop event)
        self.seg_t0 = None
        self.seg_eta, self.seg_cost = [], []   # per segment: estimate (s); a walk's seconds a yard (timing)
        self.seq = 0                 # every log event's number (GET /api/longmove/wait?since=)
        self.notified = None         # the move's notify: {to, state armed / pending / sent / failed, ...} (state)
        self.notify_inbox = []       # (move t0, [results]) from the sender threads, logged by the next tick
        self.notify_threads = []
        self.outbox_lock = threading.Lock()   # the outbox: the tick, the sender threads, the watchdog
        self.outbox_bad = []                   # entries the load set aside (wrong shape), logged by recover_outbox
        self.outbox_bad_raw = []               # ... as read (kept in notify_outbox.bad.json by recover_outbox)
        self.outbox_no_write = False           # the file could not be read: this run never overwrites it
        self.outbox_error = self.outbox_error_logged = None   # the last failed outbox write (state, one log line)
        self.outbox = self._load_outbox()      # [entry]: notifies not sent yet (see the notify section)
        self.busy = None                       # what a long tick step is doing (check_stall's text and limit)
        self.beat_t = self.retry_t = None      # the last outbox beat / retry check
        self.tick_t = None                     # the last tick began then (the watchdog's stall check)
        self.stall_for = None                  # the move (t0) a stall notice went out for
        self.closing = False         # the service exits: no new move (a start waiting for the lock is refused)
        self.lt = None               # the loot stage after a fight: {t0, queue, cur, done, failed} (_loot_tick); by
        #                              loot+'s rule also {pick, free0, took} (_loot_room)
        self.looter = None           # loot+ (lootplus/runner.py Looter) when the service hosts it (longmove/__main__.py)
        self.lp_rules_said = False   # loot+'s rules did not import (LP_RULES_ERROR): said on one loot_scan line
        self.lp = None               # the loot step handed to loot+ (method 2): {run, t0} (_lp_tick)
        self.post_stop = False       # a pause is calm and the move hands back (retreat / near the end): loot, stop
        self.rested = None           # the rest is over: loot, then the resume event (its fields) and the walk
        self.mage_wait = False       # a rest waits for the mage: until rest_mage_full_pct (_mage_low)
        self.rest_saved = None       # the rest a stale / unread wait interrupted: it goes on afterwards
        self.loot_due = False        # this fight's corpses are still to be looted (after the rest or before the stop)
        # W5 (review-breath-w1-w5-20261209 items 2, 3): the main's last point with air {pos, map, t}, the members who
        # were short of air and are not out of the water with the bar gone or full yet {name: since} (_air_track); their
        # last air_walk {name: {t, to}} (review-breath-w1-w5-followup-20261209 low 3)
        self.main_air, self.surfaced, self.main_track, self.air_walk_t = None, {}, [], {}
        self.main_dry = None         # W6a item 1: where the main stood when its status last said not swimming
        self.view_age_s = 0.0        # this tick's view: how old its record is (air_of)
        self.loot_retreat = False    # ... and it was (or followed) a big retreat: wider enemy margin
        self.looted = 0              # corpses looted this move (state / brief): len(looted_ids)
        self.looted_ids = set()      # their ids (a scan after an interrupted stage does not loot or count them again)
        self.loot_seen = {}          # corpse id -> when this walker last sent a loot for it (loot+ leaves those of
                                     # the last 10 s out of its plan: recent_loots; Supervisor msg_37f4bd51eda8)
        self.busy_retries = 0        # pauses of patient calls this move (call_busy; state)
        self.bag_full = set()        # members whose bags were full this move (their corpses are skipped)
        self.nodes = self._load_nodes()   # {"discovered": {member: set}, "undiscovered": {member: set}}
        self.fights = self._load_fights()  # [{t, map, zone, yd, planned_s, after_s, paused_s}] oldest first
        self.danger_lock = threading.Lock()   # the memory: its writers (the tick, a start: both under the service's
        #                                       lock) and its readers outside that lock (make_plan's brief, GET danger)
        self.danger = self._load_danger()  # high-level hostile mobs seen (danger.py): a start is refused near them
        # no-go zones (zones.py): the kept ones (data/longmove/zones.json; deps.zones_path, none: in memory only)
        zp = getattr(self.deps, "zones_path", None)
        self.zones = zones_mod.Store(zp if isinstance(zp, (str, os.PathLike)) else None, clock=self.deps.clock)
        self.zone_detours = 0              # detours inserted while walking this move (zone_detour_max)
        self.wet_zones = []                # the water zones this move goes round (_water_path leaves their water out)
        self.main_trail = []               # [(map, [x, y, z])]: the main's walked points, kept across moves (_jump_off)
        self.gather_t, self.stragglers = {}, None   # gathering: member -> his last move_to to the main; the stop's list
        self.nudge = {}            # the start's wait: member -> {"at", "t" (still since), "sent"} (_nudge_still)
        self.danger_dirty, self.danger_saved_t, self.danger_seen_t = False, 0.0, 0.0
        self.danger_sight_t, self.danger_sight_err = 0.0, None   # the last sightings read; its error (logged once)
        self.danger_hit = None       # {why, hits}: this move stopped (or its start was refused) for a high-level mob
        self.water_lock = threading.Lock()    # the water memory (small-4 C): the tick / a start / forget write it, the
        #                                       plan's note and GET /api/longmove/water read it outside the service lock
        self.water_save_lock = threading.Lock()   # water.json: one write at a time, in the order of the snapshots
        #                                           (_save_water; review-small4-20261210 low 6)
        self.water = self._load_water()       # where W5 stopped a move for water (water.py): a start near one is refused
        self.water_hit = None        # {where, hits}: this move stopped (or its start was refused) for a water place
        self.view_now = None         # the tick's view (the danger checks read its mobs)
        self.bo = None               # the collector's backoff this tick (deps.backoff, live.backoff_of) while it is on
        self.bo_log = {"on": False, "seen": False, "t": None, "t_on": None, "flips": 0}   # _follow_backoff's lines
        self.sheep_watch = SheepWatch()   # G2: the live sheep marks (deps.sheep), a read failure's bounded wait
        self._reset_timers()
        self.t0 = None

    def _reset_timers(self):
        self.follow_t, self.calm_since, self.rest_since, self.far_since = {}, None, None, None
        self.hit_since = self.stale_since = self.unread_since = None
        self.stale_n = 0             # small-11 C: ticks in a row without a usable view (STALE_TICKS)

    def reload_outbox(self):
        """Read the outbox file again (the service after an outbox command's lock, before recover_outbox)."""
        with self.outbox_lock:
            self.outbox_bad = []               # what the first read set aside is read (and logged) again now
            self.outbox = self._load_outbox()

    def _load_outbox(self):
        """The outbox file's entries; one of the wrong shape (no notify target, a number that is not one) is set
        aside (outbox_bad, logged by recover_outbox) instead of breaking the service (review: one bad entry kept the
        service from starting at all)."""
        try:
            d = self.deps.load_outbox() if hasattr(self.deps, "load_outbox") else []
        except OSError as x:  # the file is there but cannot be read: never overwrite it this run
            self.outbox_no_write = True
            self.outbox_error = f"cannot read the outbox, not writing it: {type(x).__name__}: {str(x)[:120]}"
            d = []
        except Exception as x:  # noqa: BLE001
            self.outbox_bad.append(f"load: {type(x).__name__}: {str(x)[:120]}")
            d = []
        good = []
        for e in d if isinstance(d, list) else []:
            ok = isinstance(e, dict) and isinstance(e.get("notify"), dict) and isinstance(e["notify"].get("to"), str) \
                and e.get("state") in ("armed", "pending", "failed", "gave_up") \
                and all(e.get(k) is None or num(e.get(k), None) is not None
                        for k in ("created", "last_t", "ended", "next_t", "tries", "move_t0")) \
                and isinstance(e.get("sent") or {}, dict)
            if ok:
                good.append(dict(e, sending=False))
            else:
                self.outbox_bad.append(f"{e!r:.160}")
                self.outbox_bad_raw.append(e)
        return good

    # --- flight node knowledge ------------------------------------------------------------------------------------
    def _load_nodes(self):
        try:
            raw = self.deps.load_nodes() if hasattr(self.deps, "load_nodes") else {}
        except Exception:  # noqa: BLE001
            raw = {}
        out = {"discovered": {}, "undiscovered": {}}
        for k in out:
            for m, ids in ((raw or {}).get(k) or {}).items():
                out[k][m] = {int(i) for i in ids if isinstance(i, int) and not isinstance(i, bool)}
        return out

    def _save_nodes(self):
        try:
            if hasattr(self.deps, "save_nodes"):
                self.deps.save_nodes({k: {m: sorted(ids) for m, ids in v.items()} for k, v in self.nodes.items()})
        except Exception:  # noqa: BLE001  knowledge is a help, never a reason to stop
            pass

    def _learn(self, member, listed, lacks=None):
        disc = self.nodes["discovered"].setdefault(member, set())
        und = self.nodes["undiscovered"].setdefault(member, set())
        disc |= listed
        und -= listed
        if lacks is not None:
            und.add(lacks)

    def lacking(self):
        """Every flight node some member is known not to have discovered."""
        return sorted(set().union(*self.nodes["undiscovered"].values())) if self.nodes["undiscovered"] else []

    def usable_nodes(self, members=None):
        """The flight nodes every member is known to have discovered (flight_map answers, teach()); a member with no
        record has none (field note 8: default-deny, a plan flew over Booty Bay / Ratchet / Talrendis Point that none
        of the five had)."""
        names = list(members) if members else list(self.nodes["discovered"])
        if not names:
            return []
        sets = [self.nodes["discovered"].get(n, set()) for n in names]
        return sorted(set.intersection(*sets)) if sets else []

    def teach(self, discovered=(), undiscovered=()):
        """What the executor knows about the five's flight nodes (POST /api/longmove/nodes): ids or names, for all
        five. -> {ok, discovered, undiscovered} as ids, or {ok false, error}."""
        try:
            disc = set(self.deps.node_ids(list(discovered or []))) if discovered else set()
            und = set(self.deps.node_ids(list(undiscovered or []))) if undiscovered else set()
        except (ValueError, AttributeError) as e:
            return {"ok": False, "error": str(e)[:200]}
        if disc & und:
            return {"ok": False, "error": f"同一个航点不能既开过又没开过：{sorted(disc & und)}"}
        v = self.deps.view() or {}
        members = set((v.get("members") or {})) | set(self.nodes["discovered"]) | set(self.nodes["undiscovered"])
        for m in members:
            d = self.nodes["discovered"].setdefault(m, set())
            u = self.nodes["undiscovered"].setdefault(m, set())
            d |= disc
            d -= und
            u |= und
            u -= disc
        self._save_nodes()
        self.log("teach", discovered=sorted(disc), undiscovered=sorted(und))
        return {"ok": True, "discovered": sorted(disc), "undiscovered": sorted(und),
                "usable": self.usable_nodes(sorted(members))}

    # --- fight time knowledge ------------------------------------------------------------------------------------
    def _load_fights(self):
        try:
            raw = self.deps.load_fights() if hasattr(self.deps, "load_fights") else []
        except Exception:  # noqa: BLE001
            raw = []
        ok = []
        for s in raw if isinstance(raw, list) else []:
            if isinstance(s, dict) and all(isinstance(s.get(k), (int, float)) and not isinstance(s.get(k), bool)
                                           for k in ("yd", "paused_s")) and s["yd"] > 0 and s["paused_s"] >= 0:
                ok.append(s)
        return ok[-FIGHTS_KEPT:]

    # --- high-level mobs (danger.py) -----------------------------------------------------------------------------
    def _load_danger(self):
        """The memory from data/longmove/danger.json; a file that cannot be read gives an empty memory and a
        danger_error line (live.load_danger set the file aside first, review 7), never a service that cannot start
        (review 6)."""
        c = self.cfg
        try:
            raw = self.deps.load_danger() if hasattr(self.deps, "load_danger") else None
            return danger_mod.Memory(raw, merge_yd=c["danger_merge_yd"], points_max=c["danger_points_max"])
        except Exception as x:  # noqa: BLE001
            self.log("danger_error", error=f"load: {type(x).__name__}: {str(x)[:200]}")
            return danger_mod.Memory(None, merge_yd=c["danger_merge_yd"], points_max=c["danger_points_max"])

    def flush_danger(self):
        """The service exits: what was learnt since the last write is written now (review 9)."""
        if self.danger_dirty and hasattr(self.deps, "save_danger"):
            try:
                self.deps.save_danger(self.danger.to_json())
                self.danger_dirty = False
            except Exception as x:  # noqa: BLE001
                self.log("danger_error", error=f"save at exit: {type(x).__name__}: {str(x)[:160]}")

    # --- water (small-4 C, water.py) ---------------------------------------------------------------------------
    def _load_water(self):
        """The memory from data/longmove/water.json; a file that cannot be read gives an empty memory and a water_error
        line (live.load_water set the file aside first), never a service that cannot start."""
        try:
            raw = self.deps.load_water() if hasattr(self.deps, "load_water") else None
            mem = water_mod.Memory(raw)
            if mem.bad:
                self.log("water_error", error=f"load: {mem.bad} entries that are not places left out")
            return mem
        except Exception as x:  # noqa: BLE001
            self.log("water_error", error=f"load: {type(x).__name__}: {str(x)[:200]}")
            return water_mod.Memory(None)

    def _save_water(self):
        """Written at once after every change (deps.save_water: a temp file of this writer, then a replace); the
        snapshot (to_json) is taken under water_lock, and snapshot and write under water_save_lock, so two writers (the
        tick's W5 stop, POST water/forget) write whole snapshots in the order they took them (review-small4-20261210
        low 6: to_json outside the lock and one shared water.tmp could leave an older snapshot, or none, on disk); a
        failure is one water_error line, the memory stays as it is (the next change writes it again)."""
        if not hasattr(self.deps, "save_water"):
            return
        try:
            with self.water_save_lock:
                with self.water_lock:
                    d = self.water.to_json()
                self.deps.save_water(d)
        except Exception as x:  # noqa: BLE001  the memory never stops a move
            self.log("water_error", error=f"save: {type(x).__name__}: {str(x)[:160]}")

    def _water_learn(self, map_, dives, why):
        """W5 stopped this move for the main's dives (or _shore_stop for a member waiting ashore): remember the place
        (its dive points, the map) and write the file; one water_learned line -> the place, or None."""
        try:
            with self.water_lock:
                place, new = self.water.remember(map_, dives, self.deps.clock(), why, (self.req or {}).get("to"))
            if place is None:
                self.log("water_error", error=f"not remembered: map {map_!r}, dives {dives!r}")
                return None
            self._save_water()
            self.log("water_learned", id=place["id"], map=place["map"], at=place["at"], dives=place["dives"],
                     stops=place["stops"], new=new)
            return place
        except Exception as x:  # noqa: BLE001
            self.log("water_error", error=f"learn: {type(x).__name__}: {str(x)[:160]}")
            return None

    def _water_lines(self, plan, v, main):
        """The plan's walks as straight lines with their map and radius (review-small4-20261210 low 5, Supervisor
        msg_ce1b1a40d89b: the walk from the main from where it stands to its first point with water_memory_yd, the rest
        of the plan with water_route_yd). At the start the plan has only straight lines; the first point of a path_plan
        route lies about 7.5 yd from the main (live median of 182 path events), so that first leg is where the main
        stands -> [(where, map, [a, b] or [the main], yd)]."""
        mm = ((v or {}).get("members") or {}).get(main) or {}
        here_map, here = mm.get("map"), pt(mm.get("pos"))
        near_yd, route_yd = self.cfg["water_memory_yd"], self.cfg["water_route_yd"]
        out = []
        for i, s in enumerate(plan.get("segments") or []):
            if s.get("kind") != "walk":
                continue
            a, b = pt((s.get("from") or {}).get("pos")), pt((s.get("to") or {}).get("pos"))
            m = (s.get("to") or {}).get("map", (s.get("from") or {}).get("map", here_map))
            where = f"第 {s.get('n', i + 1)} 段步行路线"
            if i == 0 and here is not None and m == here_map and (a is None or d3(a, here) <= START_AT_MAIN_YD):
                a = here
                out.append((where, m, [here], near_yd))       # the walk from the main: where it sets off
            if a is not None or b is not None:
                out.append((where, m, [a, b], route_yd))
        return out

    def _water_text(self, where, h, main_yd=None, others=()):
        """The refusal / stop words (the Supervisor's text): '这段路线 X 分钟前因为在水下停过（在 [x, y, z] 附近，...），
        换路线（桥 / 别的路 / 飞行点）或带 ignore_water: true 重新出发', then which place it is and how to forget it
        (review-small4-20261210 low 7: '（水下记忆第 N 处；确定那里能走可以 POST /api/longmove/water/forget {"id": N}）'),
        with the other places it passes too (others: the hits, h's own left out)."""
        near = f"；主力现在离它 {main_yd:.0f} 码，先离开这片水或者带 ignore_water" if main_yd is not None and \
            main_yd <= self.cfg["water_memory_yd"] else ""
        more = [str(x["id"]) for x in others if x["id"] != h["id"]]
        also = f"；另外还经过第 {'、'.join(more)} 处" if more else ""
        forget = json.dumps({"id": h["id"]})
        return (f"这段路线 {water_mod.describe(h, self.deps.clock())}，{where}离它 {h['yd']} 码{near}；"
                f"换路线（桥 / 别的路 / 飞行点）或带 ignore_water: true 重新出发"
                f"（水下记忆第 {h['id']} 处{also}；确定那里能走可以 POST /api/longmove/water/forget {forget}）")

    def _water_start(self, plan, v, main):
        """-> an error answer when the main sets off within water_memory_yd (2-D) of a remembered water place on its
        map, or one of the plan's walks (_water_lines) passes within water_route_yd of one, else None (water_memory_yd 0:
        off; water_route_yd 0: only where the main sets off). With water_detour (wow commander msg_c9d39565e617) no
        refusal: the walk's route goes round the place (_plan_walk, _water_detour)."""
        yd = self.cfg["water_memory_yd"]
        if not yd or not isinstance(plan, dict) or self.cfg["water_detour"]:
            return None
        mm = ((v or {}).get("members") or {}).get(main) or {}
        here = pt(mm.get("pos"))
        found = []
        with self.water_lock:
            for where, m, line, line_yd in self._water_lines(plan, v, main):
                if not line_yd:
                    continue
                for h in self.water.hits(m, [line], line_yd):
                    if h["id"] not in {x["id"] for _w, x in found}:
                        found.append((where, h))
        if not found:
            return None
        where, h = min(found, key=lambda x: x[1]["yd"])
        main_yd = danger_mod.d2(here, h["at"]) if here is not None and mm.get("map") == h["map"] else None
        return {"ok": False, "error": "没有出发：" + self._water_text(where, h, main_yd, [x for _w, x in found]),
                "water": [dict(x, where=w) for w, x in found]}

    def _water_path(self, mp, path):
        """A planned walk (path_plan's route from mp) within water_route_yd (2-D) of a remembered water place on the
        main's map -> the stop text, else None (ignore_water, water_memory_yd 0 or water_route_yd 0: None;
        review-small4-20261210 low 5: 15 yd, a bridge or a road along the river that W5's 40 yd stopped is walked)."""
        yd = self.cfg["water_route_yd"] if self.cfg["water_memory_yd"] else 0.0
        if not yd or (self.req or {}).get("ignore_water") or not path:
            return None
        m = (((self.view_now or {}).get("members") or {}).get(self.main) or {}).get("map")
        line = [mp] + list(path)
        skip = None
        if self.cfg["water_detour"]:
            # water detours: the water the main is leaving (its dive points within WET_NEAR_YD: else a walk set off
            # from the bank of a remembered river could never get a detour, the zone would hold the main) and the
            # water this move already goes round (its legs pass close to that water's ends) are not on its way
            zs = [z for z in self.wet_zones if z.get("map") == m]

            def skip(d):
                return d2(d, mp) <= WET_NEAR_YD or any(d2(d, (z["x"], z["y"])) <= z["r"] for z in zs)
        with self.water_lock:
            hits = self.water.hits(m, [line], yd, skip=skip)
        if not hits:
            return None
        self.water_hit = {"where": "path", "hits": hits[:5]}
        return "停下：规划的" + self._water_text("路线", hits[0], danger_mod.d2(mp, hits[0]["at"]), hits[1:])

    # --- water detours (wow commander 2026-12-13 msg_c9d39565e617) ----------------------------------------------------
    # 09:5x-10:0x Elwynn / Duskwood (land with roads): the planned routes went through lakes and rivers again and again
    # (out of Stormwind through the Elwynn lakes; Goldshire -> Nesingwary stopped for the remembered water at
    # (-10090, 3); a dive in the small lake at (-9875, -530)); the operator added waypoints by hand and pulled the
    # party out, more than ten minutes. path_plan takes no cost and says nothing of water; what is known here: the
    # water memory (where moves stopped for water before) and, the tick the main starts to swim, the water's surface
    # (W6a's entry z) against the route's checkpoints ahead. Either way the wet stretch becomes a no-go circle that
    # the walk goes round as round a zone (zones.detour_line, _detour_now; one of zone_detour_max); none found: the
    # stop as before, with the recorded waypoints routes that fit (water.routes_hint).
    def _water_detour_memory(self, mp, seg, path):
        """The planned route passes the water memory (_water_path, self.water_hit) -> round it (True), else False."""
        c = self.cfg
        m = (((self.view_now or {}).get("members") or {}).get(self.main) or {}).get("map")
        hits = (self.water_hit or {}).get("hits") or []
        ids = {h["id"] for h in hits}
        route = [list(q) for q in path if d2(q, mp) > WET_NEAR_YD]
        with self.water_lock:
            dives = [d for p in self.water.places if p["id"] in ids for d in p["dives"] if d2(d, mp) > WET_NEAR_YD]
        near = [d for d in dives if danger_mod.line_d2(d, route or [list(mp)]) is not None
                and danger_mod.line_d2(d, route or [list(mp)]) <= c["water_route_yd"]]
        wet = near + [q for q in route if any(d2(q, d) <= c["water_route_yd"] for d in near)]
        name = "水域（水下记忆第 " + "、".join(str(h["id"]) for h in hits[:3]) + " 处）"
        zone = water_mod.wet_zone(wet, mp, m, name)
        if zone is None:
            self.log("water_detour", how="memory", ok=False, why="主力就在这片水里", ids=sorted(ids))
            return False
        ok = self._detour_now(mp, seg, force=zone, why=name)
        went = ok and self.phase != "stopped"           # review-detour-bc item 7: True after a stop is no detour
        self.log("water_detour", how="memory", ok=went, ids=sorted(ids), zone=zone)
        if went:
            self.water_hit = None
            self.wet_zones.append(zone)
        return ok

    def _wet_ahead(self, mm, mp, seg):
        """The tick the main starts to swim (W6a's swim_start, the surface known): the route ahead that lies more than
        water_wet_depth_yd under that surface for water_detour_min_yd or more is remembered (water.json, as a W5 stop
        is) and gone round -> True (a new walk began), else False (it swims on as before: W6a / W5)."""
        c, w = self.cfg, self.w
        w["wet_tried"] = True                          # once a walk (a detour's walk is a new one)
        if not c["water_detour"] or (self.req or {}).get("ignore_water") or not w.get("path"):
            return False
        s = w.get("surf")
        if not s:
            return False
        run, length = water_mod.wet_run(mp, w["path"], w.get("i") or 0, s["z"], c["water_wet_depth_yd"])
        if not run or length < c["water_detour_min_yd"]:
            return False
        m = mm.get("map")
        depth = s["z"] - min(q[2] for q in run)
        self._water_learn(m, [r1(q) for q in water_mod.thin(run)],
                          f"规划的路线在水下：主力在 {r1(mp)} 开始游泳，前面 {length:.0f} 码的路点在水面 z {s['z']:.1f} 以下"
                          f"（最深 {depth:.0f} 码）")
        name = f"水域（前面 {length:.0f} 码在水下）"
        d = self.main_dry
        back = list(d["pos"]) if d and d.get("map") == m and d2(d["pos"], mp) <= WET_NEAR_YD else None
        zone = water_mod.wet_zone(run, back or mp, m, name)
        nxt = self.segments[self.seg_i + 1] if self.seg_i + 1 < len(self.segments) else None
        if zone is not None and seg.get("basis") == "detour" and zones_mod.inside(w["target"], zone) \
                and nxt is not None and nxt.get("kind") == "walk":
            # this walk's end is a detour point that lies in this very water (a detour round a place the memory
            # knows only a part of): skip it, the detour goes from here to the next walk's end
            self.log("water_detour", how="skip", at=r1(mp), point=r1(w["target"]))
            here = dict(seg.get("from") or {}, name=self.main, pos=[round(x, 2) for x in mp])
            del self.segments[self.seg_i]
            self.segments[self.seg_i] = dict(nxt, **{"from": here})
            for k, x in enumerate(self.segments):
                x["n"] = k + 1
            self._begin_segment()
            seg = self.segments[self.seg_i]
            self.w["wet_tried"] = True
        ok = zone is not None and self._detour_now(mp, seg, force=zone, why=name, via=back)
        if ok and self.phase != "stopped":
            self.wet_zones.append(zone)
        self.log("water_detour", how="swim", ok=ok and self.phase != "stopped", at=r1(mp), surface_z=round(s["z"], 1), wet_yd=round(length),
                 deepest=round(depth, 1), zone=zone)
        return ok

    def _routes_hint(self, mp):
        """The stop's hint: the recorded waypoints routes from here to this walk's end (water.routes_hint)."""
        try:
            m = (((self.view_now or {}).get("members") or {}).get(self.main) or {}).get("map")
            t = (self.w or {}).get("target")
            return water_mod.routes_hint(m, mp, t, getattr(self.deps, "routes_dir", water_mod.ROUTES))
        except Exception:  # noqa: BLE001  a hint only
            return ""

    def _with_water_note(self, plan, v, main):
        """POST /api/longmove/plan (refuse_note): when the water memory refuses a start of this plan now (_water_start),
        "按现在的水下记忆，出发会被拒（<why>）" goes first of the warnings (after a danger refusal's own note) and into
        would_refuse: {text, water} when only the water refuses, else the danger's would_refuse gets water and
        water_text. An error leaves the plan as it is (one water_error line)."""
        if not isinstance(plan, dict) or not plan.get("ok"):
            return plan
        try:
            refused = self._water_start(plan, v, main)
        except Exception as x:  # noqa: BLE001
            self.log("water_error", error=f"note: {type(x).__name__}: {str(x)[:160]}")
            return plan
        if not refused:
            return plan
        say = "按现在的水下记忆，出发会被拒（" + refused["error"].removeprefix("没有出发：") + "）"
        warns = [w for w in plan.get("warnings") or [] if w != say]
        wr = plan.get("would_refuse")
        if isinstance(wr, dict):
            k = 1 if warns and warns[0] == wr.get("text") else 0
            return dict(plan, warnings=warns[:k] + [say] + warns[k:],
                        would_refuse=dict(wr, water=refused["water"], water_text=say))
        return dict(plan, warnings=[say] + warns, would_refuse={"text": say, "water": refused["water"]})

    def water_state(self):
        """GET /api/longmove/water: the remembered places (newest stop first) and the radius."""
        with self.water_lock:
            places = self.water.state(self.deps.clock())
        return {"ok": True, "yd": self.cfg["water_memory_yd"], "route_yd": self.cfg["water_route_yd"], "places": places}

    def water_forget(self, at=None, map_=None, yd=10.0, place_id=None):
        """POST /api/longmove/water/forget: drop the place with this id, or every place (on map_ when given) with a dive
        point within yd of at; writes the file; one water_forgot line -> {ok, forgot: [places], left}."""
        with self.water_lock:
            gone = self.water.forget(map_, at, yd, place_id)
            left = len(self.water.places)
        if gone:
            self._save_water()
            self.log("water_forgot", ids=[p["id"] for p in gone], at=at, map=map_, yd=yd)
        return {"ok": True, "forgot": gone, "left": left}

    @staticmethod
    def _level_of(v, name):
        lv = (((v or {}).get("members") or {}).get(name) or {}).get("level")
        return lv if isinstance(lv, (int, float)) and not isinstance(lv, bool) else None

    def _danger_levels(self):
        """danger.Levels from the config: normal mobs danger_levels, elites / rares / bosses / hostile NPCs
        danger_levels_elite (Supervisor 2026-12-08: 7 and 3), hostile NPC guards at any level with danger_guards_all."""
        return danger_mod.Levels(self.cfg["danger_levels"], self.cfg["danger_levels_elite"],
                                 self.cfg["danger_guards_all"], self.cfg.get("danger_pack_levels", 0),
                                 self.cfg.get("danger_pack_n", 3), self.cfg.get("danger_pack_yd", 30.0),
                                 self.cfg.get("danger_crowd_n", 0), self.cfg.get("danger_crowd_levels", -2),
                                 self.cfg.get("danger_crowd_yd", 30.0))

    def _danger_capitals(self):
        """danger.Capitals from the config: a rare / elite creature seen in danger_capitals counts only within
        danger_capital_yd (Supervisor 2026-12-08, msg_1c5743da3e30: Sewer Beast in Stormwind's canals)."""
        return danger_mod.Capitals(self.cfg["danger_capitals"], self.cfg["danger_capital_yd"])

    def _learn_danger(self, v, now):
        """A view's hostile mobs at or above their kind's line above the main (_danger_levels) into the memory (also while idle: a fight the party
        had without a move counts too); written at most every DANGER_SAVE_S when it changed."""
        if not v or not self._danger_levels():
            return
        main = v.get("main")
        try:
            mm = (v.get("members") or {}).get(main) or {}
            with self.danger_lock:     # the record's mobs carry no "t" (seen now): never behind a gone place
                if self.danger.learn(v.get("mobs"), mm.get("map"), self._level_of(v, main), self._danger_levels(),
                                     now):
                    self.danger_dirty = True
            self._learn_sightings(v, now)
            self._forget_unseen(v, now)
            if self.danger_dirty and now - self.danger_saved_t >= DANGER_SAVE_S and hasattr(self.deps, "save_danger"):
                self.danger_saved_t = now
                self.deps.save_danger(self.danger.to_json())
                self.danger_dirty = False
        except Exception as x:  # noqa: BLE001  the memory never stops a move
            self.danger_saved_t = now
            self.log("danger_error", error=f"{type(x).__name__}: {str(x)[:160]}")

    def _learn_sightings(self, v, now):
        """Every DANGER_SIGHTINGS_S (danger_sightings_moving_s while a move runs; start() reads at once): the hostile
        creatures and NPCs that can attack in the sightings cache and the atlas (deps.danger_sightings) into the memory (Supervisor 2026-12-08: Samantha Swifthoof, a level 40 NPC by the
        road in Stranglethorn Vale, killed Owentank once and Owenheal twice; then NPCs never came in the record's mobs,
        since 2026-12-08 the hostile ones in sight do: the cache still brings those no every-round look shows).
        Each comes with its zone (the cache's nearest viewer's), kept with its place (the capital radius).
        An error is logged once until a read works again."""
        every = self.cfg["danger_sightings_moving_s"] if self.phase == "moving" else DANGER_SIGHTINGS_S
        if now - self.danger_sight_t < every or not hasattr(self.deps, "danger_sightings"):
            return
        self.danger_sight_t = now
        lv = self._level_of(v, v.get("main"))
        if lv is None:
            return
        try:
            got = self.deps.danger_sightings() or {}     # the GETs: outside danger_lock
            with self.danger_lock:
                for m, mobs in got.items():
                    if self.danger.learn(mobs, m, lv, self._danger_levels(), now,
                                         gone=bool(self.cfg["danger_seen_yd"])):
                        self.danger_dirty = True
            self.danger_sight_err = None
        except Exception as x:  # noqa: BLE001  the cache is a help, the record's mobs go on
            err = f"sightings: {type(x).__name__}: {str(x)[:160]}"
            if self.danger_sight_err is None:
                self.log("danger_error", error=err)
            self.danger_sight_err = err

    def _forget_unseen(self, v, now):
        """W-D (Supervisor msg_33f9aaf2a8cc: "看得到却不在就删"): the viewers of this round are the members whose look in
        the view's record (at most snapshot_max_age_s old) was read (look_ok), not cut at 40 units (look_full false;
        unknown, a collector without loot_window_s, counts as cut), alive, not flying, with a position and a map; a
        remembered place within danger_seen_yd (3-D; at most the record's range_yd: its mobs are only the ones that
        near a member) of one, seen before this round, of a mob the record's mobs do not name, is dropped
        (danger.Memory.forget_unseen), one danger_dropped line each. Look's line of sight is the cost: a mob behind a
        rock that close is forgotten (it counts again once seen). An NPC's place seen within the walk's
        DANGER_RECENT_S (_recent_since) is kept: the walk counts it as in view (review-danger-fresh 1). A place
        dropped again within DANGER_DROP_QUIET_S of its last drop there is dropped without a line (review 4: an NPC
        only an NPC-only look sees now and then is learnt back from each new sighting and dropped 30 s later)."""
        yd, ts = self.cfg["danger_seen_yd"], num((v or {}).get("ts"), None)
        if not yd or ts is None or now - ts > self.cfg["snapshot_max_age_s"]:
            return
        cap = num(v.get("range_yd"), None)
        yd = min(yd, cap) if cap is not None and cap > 0 else yd
        viewers = {}
        for n, m in (v.get("members") or {}).items():
            p = pt(m.get("pos")) if isinstance(m, dict) else None
            if p is None or m.get("look_ok") is not True or m.get("look_full") is not False \
                    or m.get("life") != ALIVE or m.get("flying"):
                continue
            if isinstance(m.get("map"), int) and not isinstance(m.get("map"), bool):
                viewers.setdefault(m.get("map"), []).append((n, p))
        names = [x.get("name") for x in v.get("mobs") or [] if isinstance(x, dict) and x.get("name")]
        keep = self._recent_since(now)
        with self.danger_lock:
            dropped = [d for map_, who in viewers.items()
                       for d in self.danger.forget_unseen(map_, who, names, yd, min(ts, now), keep)]
        for d in dropped:
            self.danger_dirty = True
            if d["again_s"] is None or d["again_s"] >= DANGER_DROP_QUIET_S:
                self.log("danger_dropped", **d, age_s=round(now - d["seen_t"]))

    def _recent_since(self, now=None):
        """The walk counts the memory's NPC places seen since then as in view: DANGER_RECENT_S, or danger_fresh_s
        when that is shorter (W-D)."""
        since = (self.deps.clock() if now is None else now) - DANGER_RECENT_S
        fresh = self._fresh_since()
        return since if fresh is None else max(since, fresh)

    def _seen_now(self, v, map_):
        """The view's mobs plus every NPC place the sightings cache brought in the last DANGER_RECENT_S. Since
        2026-12-08 the record's mobs have the hostile NPCs its every-round looks see; the memory's places still bring
        the ones nobody's every-round look sees now (behind a wall, seen by an NPC-only or wide look). No place is left
        out for an NPC of its name in view: guards come in groups of one name, and neither the name (review
        hostile-npc-mobs 2026-12-08 item 1) nor a walking reach from the one in view (follow-up review item 1: a guard
        50 yd from another's place 9 s old hid it) tells the one in view from another one. The cost is the one before
        2026-12-08, when the view had no NPC at all: a place of the one in view still counts for DANGER_RECENT_S (a stop
        rather than a walk into a guard). One difference from before (second follow-up review 2): a view mob the record
        reports as a creature that the memory knows as an NPC used to hide its name's places; they count now too (a stop
        more, never a walk less). A view mob the memory knows as an NPC on this map is judged as one (kind
        npc, its rank when the view has none; review 2026-12-08 kind 1: an NPC the record reports as a creature was held
        to the normal line), and one it knows as a guard as a guard unless its own roles say."""
        seen = []
        for x in (v or {}).get("mobs") or []:
            e = None
            if isinstance(x, dict) and isinstance(map_, int) and not isinstance(map_, bool):
                e = self.danger.entries.get(f"{map_}|{x.get('name')}")
            if e and e.get("npc"):
                extra = {}
                if x.get("kind") != "npc":
                    extra.update(kind="npc", rank=x.get("rank") or e.get("rank"))
                if e.get("guard") and danger_mod.roles_guard(dict(x, **extra)) is None:
                    extra["guard"] = True
                if extra:
                    x = dict(x, **extra)
            seen.append(x)
        return seen + self.danger.recent(map_, self._recent_since())   # W-D: danger_fresh_s too

    @staticmethod
    def _one_per_name(hits):
        """One hit per mob name: the one in view when there is one (follow-up review 10), else the nearest; nearest
        first."""
        best = {}
        for hit in hits:
            b = best.get(hit["name"])
            if b is None or (hit.get("in_view") and not b.get("in_view")) or \
                    (bool(hit.get("in_view")) == bool(b.get("in_view")) and hit["yd"] < b["yd"]):
                best[hit["name"]] = hit
        return sorted(best.values(), key=lambda x: x["yd"])

    def _danger_text(self, where, hits, main, lv):
        first = hits[0]
        others = []
        for x in hits[1:]:
            if x["name"] != first["name"] and x["name"] not in others:
                others.append(x["name"])
        more = f"（另有 {'、'.join(others[:2])}）" if others else ""
        far = f"、离主力 {first['from_main_yd']} 码" if first.get("from_main_yd") is not None else ""
        kept = danger_mod.describe_kept(first, self.deps.clock() - first["seen_t"]) if first.get("always") else ""
        how = ("确实要去就带 ignore_danger: [\"{0}\"]、ignore_danger_in_view: true 重新出发" if first.get("in_view")
               else "确实要去就带 ignore_danger: [\"{0}\"] 重新出发").format(first["name"])
        return (f"{where}有高等级怪：{danger_mod.describe(first, main, lv)}，在 {first['at']} 附近，离路线 "
                f"{first['yd']} 码{far}{kept}{more}；交回给执行者：换路线或目标，{how}")

    def _danger_start(self, plan, v, main, ignore, short_yd=0.0):
        """-> an error answer when the plan's end (stop_short_yd before it on the last walk: where the move
        really stops, review 5) lies within danger_end_yd of a remembered high-level mob, or the straight line of a
        walk that does not start at the main within danger_path_yd of one, else None. The walk from the main is
        left to its path_plan route (_danger_path, before any step, with the mobs in view: review 3 / 4).
        danger.Memory.hits judges whether the route comes nearer to a mob than the main stands now; a rare / elite
        creature's place seen in a friendly capital with danger_capital_yd (_danger_capitals: Sewer Beast). Only
        places seen within danger_fresh_s count (W-D, _fresh_since; the older ones: _danger_brief), a guard's and an
        elite / rare seed mob's however old (danger.Memory.always, the W-D fix round, Supervisor msg_2aa2bbba7b6f)."""
        lv = self._level_of(v, main)
        if not self._danger_levels() or lv is None:
            return None
        found = self._danger_places(plan, v, main, ignore, short_yd, since=self._fresh_since())
        if not found:
            return None
        where, hits = found[0]
        why = self._danger_text(where, hits, main, lv)
        return {"ok": False, "error": "没有出发：" + why, "danger": [dict(h, where=w) for w, hs in found for h in hs]}

    def _danger_places(self, plan, v, main, ignore, short_yd=0.0, from_main=False, main_walk=False, **age):
        """_danger_start's checks -> [(where, hits)]: the end within danger_end_yd, each walk's straight line within
        danger_path_yd (from_main: the walk from the main too, the brief has no path_plan route yet; main_walk: only
        the walk from the main, no end: POST /api/longmove/plan's first-walk note, _danger_first_walk); age: since /
        before / latest for danger.Memory.hits."""
        c, lv = self.cfg, self._level_of(v, main)
        mm = ((v or {}).get("members") or {}).get(main) or {}
        here_map, here = mm.get("map"), pt(mm.get("pos"))
        segs = list(plan.get("segments") or [])
        end = (segs[-1].get("to") if segs else None) or plan.get("to") or {}
        found = []
        ep, em = pt(end.get("pos")), end.get("map", here_map)   # a point without its own map: the main's
        short_end = None
        if ep is not None and short_yd and segs and segs[-1].get("kind") == "walk":
            a = pt((segs[-1].get("from") or {}).get("pos"))
            if a is not None and d3(a, ep) > 0:
                ep = short_end = lerp(ep, a, min(1.0, short_yd / d3(a, ep)))
        if ep is not None and not main_walk:
            near = here if em == here_map else None
            hits = self.danger.hits(em, [ep], c["danger_end_yd"], lv, self._danger_levels(), ignore, near,
                                    c["danger_npc_yd"], self._danger_capitals(), **age)
            if hits:
                found.append(("终点附近", hits))
        for i, s in enumerate(segs):
            if s.get("kind") != "walk":
                continue
            a, b = pt((s.get("from") or {}).get("pos")), pt((s.get("to") or {}).get("pos"))
            if short_end is not None and i == len(segs) - 1:
                b = short_end                     # the last walk ends where the move stops short
            m = (s.get("to") or {}).get("map", (s.get("from") or {}).get("map", here_map))
            if a is None or b is None:
                continue
            at_main = m == here_map and here is not None and d3(a, here) <= START_AT_MAIN_YD
            if at_main and not from_main and not main_walk:
                continue                          # the walk from the main: its path_plan route is checked
            if main_walk and not at_main:
                continue
            near = here if m == here_map else None
            hits = self.danger.hits(m, [a, b], c["danger_path_yd"], lv, self._danger_levels(), ignore, near,
                                    c["danger_npc_yd"], self._danger_capitals(), **age)
            if hits:
                found.append((f"第 {s.get('n', i + 1)} 段步行路线上", sorted(hits, key=lambda h: h["yd"])))
        return found

    def _fresh_since(self):
        """W-D (Supervisor msg_33f9aaf2a8cc): a remembered place refuses / stops only danger_fresh_s after it was seen
        -> now - danger_fresh_s, None with 0 (every place counts, as before)."""
        s = self.cfg["danger_fresh_s"]
        return self.deps.clock() - s if s else None

    def _old_one(self, where, h):
        """A hit on old places -> its brief entry {name, level, at, yd, seen_t, ago_s, where, text}."""
        ago = self.deps.clock() - h["seen_t"]
        return {"name": h["name"], "level": h["level"], "at": h["at"], "yd": h["yd"], "seen_t": round(h["seen_t"]),
                "ago_s": round(ago), "where": where,
                "text": danger_mod.describe_old(h, where, ago, self.cfg["danger_fresh_s"])}

    def _danger_brief(self, plan, v, main, ignore, short_yd=0.0):
        """W-D (Supervisor msg_33f9aaf2a8cc: "简报写旧见闻"): the remembered mobs this plan would have been refused for
        by places seen longer than danger_fresh_s ago (its end, every walk's straight line, the walk from the main's
        too), one per mob with its latest such place, the mobs a fresh place still counts for left out (a guard and a
        seed mob always count: never here) -> [the _old_one entries]. They refuse nothing."""
        since, lv = self._fresh_since(), self._level_of(v, main)
        if since is None or not self._danger_levels() or lv is None:
            return []
        out = []
        fresh = {h["name"] for _, hs in self._danger_places(plan, v, main, ignore, short_yd, True, since=since)
                 for h in hs}
        for where, hs in self._danger_places(plan, v, main, ignore, short_yd, True, before=since, latest=True):
            for h in hs:
                if h["name"] not in fresh and h["name"] not in {o["name"] for o in out}:
                    out.append(self._old_one(where, h))
        return out

    def _danger_first_walk(self, plan, v, main, ignore, short_yd=0.0):
        """POST /api/longmove/plan's note on the walk from the main (review-danger-fresh-followup-20261209 low 2,
        option a): _danger_start leaves that walk to its path_plan route after the start (_danger_path), so a mob a
        place that counts now (danger_fresh_s; a guard's and an elite / rare seed mob's however old) puts on it was
        in neither the note nor the brief, and the start stopped after its first path_plan. Here its straight line
        (as the brief judges it) -> (the stop text, the hits as in a refusal's danger) or None."""
        lv = self._level_of(v, main)
        if not self._danger_levels() or lv is None:
            return None
        found = self._danger_places(plan, v, main, ignore, short_yd, main_walk=True, since=self._fresh_since())
        if not found:
            return None
        where, hits = found[0]
        return self._danger_text(where, hits, main, lv), [dict(h, where=w) for w, hs in found for h in hs]

    def _with_danger_brief(self, plan, v, main, ignore=(), short_yd=0.0, note=False):
        """plan + its brief of old places (_danger_brief): the texts at the end of its warnings, the entries as
        danger_old; an earlier brief of it (make_plan's, before start read the sightings again) is replaced. note
        (POST /api/longmove/plan, Supervisor msg_fdda1f22866f): when the memory now refuses a start of this plan
        (_danger_start with the plan request's ignore_danger: a name in it is not "would refuse", Supervisor
        msg_2aa2bbba7b6f), one more warning "按现在的危险记忆，出发会被拒（<why>）" first of all, and
        would_refuse {text, danger}; when it would not refuse but the walk from the main passes a place that counts
        now (_danger_first_walk, by its straight line), the first warning is "出发后第一段路会停下（<why>）" and
        would_stop {text, danger} (review-danger-fresh-followup-20261209 low 2 option a; first, before the route's
        own warnings: low 3, as longmove/README.md says); it changes nothing else (the start judges again). The brief
        is a help: an error leaves the plan as it is (one danger_error line)."""
        if not isinstance(plan, dict) or not plan.get("ok"):
            return plan
        try:
            old = self._danger_brief(plan, v, main, ignore, short_yd)
            refused = self._danger_start(plan, v, main, ignore, short_yd) if note else None
            stop = self._danger_first_walk(plan, v, main, ignore, short_yd) if note and not refused else None
        except Exception as x:  # noqa: BLE001
            self.log("danger_error", error=f"brief: {type(x).__name__}: {str(x)[:160]}")
            return plan
        before = [o["text"] for o in plan.get("danger_old") or []]
        if isinstance(plan.get("would_refuse"), dict):
            before.append(plan["would_refuse"].get("text"))
        if isinstance(plan.get("would_stop"), dict):
            before.append(plan["would_stop"].get("text"))
        if not old and not before and not refused and not stop:
            return plan
        say = ("按现在的危险记忆，出发会被拒（" + refused["error"].removeprefix("没有出发：") + "）") if refused else None
        halt = ("出发后第一段路会停下（按现在的危险记忆、按直线判断，出发后按 path_plan 的路线再判断：" + stop[0] + "）"
                if stop else None)
        out = dict(plan, warnings=[x for x in (say, halt) if x]
                   + [w for w in plan.get("warnings") or [] if w not in before] + [o["text"] for o in old])
        out.pop("danger_old", None)
        out.pop("would_refuse", None)
        out.pop("would_stop", None)
        if refused:
            out["would_refuse"] = {"text": say, "danger": refused["danger"]}
        if stop:
            out["would_stop"] = {"text": halt, "danger": stop[1]}
        return dict(out, danger_old=old) if old else out

    def _danger_path(self, mp, path, seg=None):
        """A planned walk (path_plan's route from mp) within danger_path_yd of a remembered high-level mob or one in
        view, coming nearer to it than the main is now -> the stop text, else None (a rare / elite creature seen in a
        friendly capital: within danger_capital_yd)."""
        c, v = self.cfg, self.view_now
        lv = self._level_of(v, self.main)
        if not self._danger_levels() or lv is None or not path:
            return None
        m = (((v or {}).get("members") or {}).get(self.main) or {}).get("map")
        ign = (self.req or {}).get("ignore_danger") or []
        short = self._short_yd() if seg is not None and self._last_walk(seg) and (self.w or {}).get("final") else 0.0
        path = danger_mod.cut_short(list(path), short) if short else list(path)
        since = self._fresh_since()           # W-D: places seen longer ago only go into the brief (_note_old_path)
        hits = self.danger.hits(m, [mp] + path, c["danger_path_yd"], lv, self._danger_levels(), ign, mp,
                                c["danger_npc_yd"], self._danger_capitals(), since=since)
        hits += danger_mod.live_hits(self._seen_now(v, m), mp, path, c["danger_path_yd"], lv, self._danger_levels(),
                                     self._view_ignore(), c["danger_npc_yd"], self._danger_capitals())
        hits = self._one_per_name(hits)
        self._note_old_path(m, [mp] + path, lv, ign, mp, hits, since)
        if not hits:
            return None
        self.danger_hit = {"where": "path", "hits": hits[:5]}
        return self._danger_text("规划的路线上", hits, self.main, lv)

    def _note_old_path(self, m, pts, lv, ign, mp, hits, since):
        """W-D: a planned route's old places (seen longer than danger_fresh_s ago: they stop nothing) into this move's
        brief, once a mob (not one the start's brief or a hit names): its text at the end of the plan's warnings
        (the state), the entry in its danger_old, one danger_old line. A help: an error is one danger_error line."""
        if since is None or not isinstance(self.plan, dict):
            return
        try:
            c = self.cfg
            noted = {o["name"] for o in self.plan.get("danger_old") or []} | {x["name"] for x in hits}
            old = [self._old_one("规划的路线上", x) for x in self.danger.hits(
                m, pts, c["danger_path_yd"], lv, self._danger_levels(), ign, mp, c["danger_npc_yd"],
                self._danger_capitals(), before=since, latest=True) if x["name"] not in noted]
            if old:
                self.plan = dict(self.plan, warnings=list(self.plan.get("warnings") or []) + [o["text"] for o in old],
                                 danger_old=list(self.plan.get("danger_old") or []) + old)
                self.log("danger_old", where="path", old=old)
        except Exception as x:  # noqa: BLE001  the brief never stops a move
            self.log("danger_error", error=f"brief: {type(x).__name__}: {str(x)[:160]}")

    def _danger_ahead(self, mp, w):
        """Walking: a mob in view danger_levels above the main within danger_path_yd of the next danger_ahead_yd of
        the path, nearer to the path than to the main (the walk leads to it) -> the stop text, else None (a rare /
        elite creature in a friendly capital, by its nearest viewer's zone: within danger_capital_yd)."""
        c, v = self.cfg, self.view_now
        lv = self._level_of(v, self.main)
        if not self._danger_levels() or lv is None or not w.get("path"):
            return None
        ahead, left, pos = [], c["danger_ahead_yd"], mp
        for q in w["path"][w.get("i") or 0:]:
            d = d3(pos, q)
            if d >= left:
                ahead.append(lerp(pos, q, left / d) if d > 0 else q)
                break
            ahead.append(q)
            left, pos = left - d, q
        m = (((v or {}).get("members") or {}).get(self.main) or {}).get("map")
        hits = self._one_per_name(danger_mod.live_hits(self._seen_now(v, m), mp, ahead, c["danger_path_yd"], lv,
                                                       self._danger_levels(), self._view_ignore(),
                                                       c["danger_npc_yd"], self._danger_capitals()))
        if not hits:
            return None
        self.danger_hit = {"where": "ahead", "hits": hits[:5]}
        return self._danger_text("前方", hits, self.main, lv)

    def _view_ignore(self):
        """The names a mob in view does not stop the move for: ignore_danger only with ignore_danger_in_view (review
        2026-12-08 2: one name used to switch off the stop for the very mob walking at the party)."""
        r = self.req or {}
        return (r.get("ignore_danger") or []) if r.get("ignore_danger_in_view") else []

    def danger_state(self):
        """GET /api/longmove/danger: the remembered high-level mobs and whether each counts for the main now, each
        with its zone (capital: the capital radius and the friendly capitals)."""
        v = self.deps.view() or {}
        lv = self._level_of(v, v.get("main"))
        with self.danger_lock:          # read outside the service's lock (http.py)
            mobs = self.danger.state(lv, self._danger_levels(), self._danger_capitals(), self._fresh_since())
        return {"ok": True, "levels": self._danger_levels().to_json(), "main": v.get("main"), "main_level": lv,
                "end_yd": self.cfg["danger_end_yd"], "path_yd": self.cfg["danger_path_yd"],
                "npc_yd": self.cfg["danger_npc_yd"], "capital": self._danger_capitals().to_json(),
                "fresh_s": self.cfg["danger_fresh_s"], "seen_yd": self.cfg["danger_seen_yd"], "mobs": mobs}

    def _learn_fights(self, sample):
        self.fights = (self.fights + [sample])[-FIGHTS_KEPT:]
        try:
            if hasattr(self.deps, "save_fights"):
                self.deps.save_fights(list(self.fights))
        except Exception:  # noqa: BLE001  knowledge is a help, never a reason to stop
            pass

    def _fight_rate(self, map_id):
        """-> {map, s_per_100yd, samples, yd}: the fight seconds every 100 yd over the last fight_learn_n walk
        segments on this map, the default while they cover less than fight_learn_min_yd."""
        c = self.cfg
        mine = [s for s in self.fights if s.get("map") == map_id][-int(c["fight_learn_n"]):]
        yd = sum(float(s["yd"]) for s in mine)
        if mine and yd >= c["fight_learn_min_yd"]:
            return {"map": map_id, "s_per_100yd": round(100.0 * sum(float(s["paused_s"]) for s in mine) / yd, 1),
                    "samples": len(mine), "yd": round(yd)}
        return {"map": map_id, "s_per_100yd": float(c["fight_s_per_100yd"]), "samples": 0, "yd": round(yd)}

    def _pause_open(self, now):
        if self.pause_t0 is None:
            self.pause_t0 = now

    def _pause_close(self, now):
        if self.pause_t0 is not None:
            self.seg_paused += max(0.0, now - self.pause_t0)
            self.pause_t0 = None

    # --- the destination ---------------------------------------------------------------------------------------
    def _last_walk(self, seg):
        return seg.get("kind") == "walk" and self.seg_i == len(self.segments) - 1 and bool(self.w) \
            and self.w.get("target") is not None

    def _near_lim(self):
        """near_fight_yd of the request (grind's moves to its centres: 40, msg_c80c16075d5c (1)), else the config's."""
        own = (self.req or {}).get("near_fight_yd")
        return self.cfg["near_fight_yd"] if own is None else float(own)

    def _near_check(self, seg, mp):
        """A fight within near_fight_yd of the move's end (field report 5: the end was a camp's centre, the walk
        went on after the first fight and pulled four more; Owenheal died): once it is over, stop and hand back.
        A request's own near_fight_yd (grind) below the config's: a fight between the two marks a crowd check at
        its calm instead (near_crowd: _crowd_at_end)."""
        lim, base = self._near_lim(), self.cfg["near_fight_yd"]
        if self.near_fight is None and self._last_walk(seg):
            left = d3(mp, self.w["target"])
            if lim > 0 and left <= lim:
                self.near_fight = round(left)
                self.log("near_fight", left_yd=self.near_fight, limit_yd=lim)
            elif lim < base and left <= base and self.near_crowd is None:
                self.near_crowd = round(left)
                self.log("near_fight", left_yd=self.near_crowd, limit_yd=lim, crowd_check=True)

    def _crowd_at_end(self, v):
        """msg_c80c16075d5c (1): living hostile mobs in view within NEAR_CROWD_YD (2-D) of the end -> them when they
        are NEAR_CROWD_N or more or one is an elite / rare (the crowd that stops a grind move as before), else []."""
        t = (self.w or {}).get("target")
        if t is None:
            return []
        near = []
        for x in (v or {}).get("mobs") or []:
            p = pt((x or {}).get("pos")) if isinstance(x, dict) else None
            if p is None or x.get("reaction") != "hostile" or (x.get("hp_pct") is not None and x["hp_pct"] <= 0):
                continue
            if d2(p, t) <= NEAR_CROWD_YD:
                near.append({"name": x.get("name"), "rank": x.get("rank"), "at": r1(p), "yd": round(d2(p, t))})
        strong = [mb for mb in near if str(mb.get("rank") or "normal").lower() not in ("normal", "trivial", "minus")]
        return near if (len(near) >= NEAR_CROWD_N or strong) else []

    def _near_clear(self, v, mp):
        """After a fight near the move's end (near_fight), at its calm (wow commander 2026-12-13 msg_c47b10b7ecad):
        the walk may go on when no living hostile mob in view (the record's mobs: the living ones only) is within
        near_clear_yd of the end or of the straight way from the main to it, and this move has walked on after fewer
        than near_resume_max such fights. The rest after the fight comes first, as after any fight (hp, the healer's
        and the mage's mana); the danger, zone, water and heading checks judge the way on as any. A camp at the end
        (field report 5) shows its idle mobs near it: the stop as before. -> True to walk on (a near_resume line)."""
        c, w = self.cfg, self.w or {}
        t = w.get("target")
        if not c["near_resume_max"] or self.near_resumes >= c["near_resume_max"] or t is None or mp is None:
            return False
        lim, near = c["near_clear_yd"], []
        for x in (v or {}).get("mobs") or []:
            p = pt((x or {}).get("pos")) if isinstance(x, dict) else None
            if p is None or x.get("reaction") != "hostile" or (x.get("hp_pct") is not None and x["hp_pct"] <= 0):
                continue
            d_end, (d_way, _) = d2(p, t), seg_near(p, mp, t)
            if min(d_end, d_way) <= lim:
                near.append({"name": x.get("name"), "at": r1(p), "yd": round(min(d_end, d_way))})
        if near:
            self.log("near_blocked", left_yd=self.near_fight, mobs=near[:5], clear_yd=lim)
            return False
        self.near_resumes += 1
        self.log("near_resume", left_yd=self.near_fight, n=self.near_resumes, max=c["near_resume_max"], clear_yd=lim)
        return True

    def _stop_near(self, now):
        self._pause_close(now)
        self.near_target = {"left_yd": self.near_fight}
        crowd, self.near_crowd_stop = self.near_crowd_stop, None
        if crowd:
            self.near_target["crowd"] = len(crowd)
            who = "、".join(f"{mb['name']}{'（' + str(mb['rank']) + '）' if mb.get('rank') not in (None, 'normal') else ''}"
                           for mb in crowd[:5])
            return self._stop(f"终点附近有怪堆：离终点 {self.near_fight} 码时打了一架，终点 {NEAR_CROWD_YD:g} 码内看到 "
                              f"{len(crowd)} 只敌对（{who}），不再自动往里走；请手动靠近（先休息）")
        return self._stop(f"终点附近有怪：离终点 {self.near_fight} 码时打了一架（near_fight_yd "
                          f"{self._near_lim():g}），终点可能就在怪堆里，不再自动往里走；请手动靠近（先休息）")

    def _stop_retreat(self, now):
        """Field report 6 (2026-12-07 00:31-00:33 UTC, Raven Hill road): after each retreat from Mor'Ladim (elite 35)
        the walk went on along the same road into it; the third time it caught the party, Owenheal and Owentank
        died. A retreat means something on the way the party cannot fight: hand back once it is over."""
        self._pause_close(now)
        self.retreated = {"why": self.retreat_seen}
        return self._stop(f"路上有打不过的怪，module 2 撤退了（{self.retreat_seen}）：不再自动沿原路走回去；"
                          f"请绕路、等它走开或换个目的地再出发")

    def _short_yd(self):
        """stop_short_yd of the request on the move's last walk, else 0."""
        if self.seg_i != len(self.segments) - 1:
            return 0.0
        return self._short_yd_req()

    def _short_yd_req(self):
        return float((self.req or {}).get("stop_short_yd") or 0.0)

    # --- outside -------------------------------------------------------------------------------------------------
    def log(self, event, **kw):
        self.seq += 1
        e = {"event": event, "t": round(self.deps.clock(), 2), "seq": self.seq, **kw}
        self.events.append(e)
        del self.events[:-int(self.cfg["events_kept"])]
        try:
            self.deps.log(e)
        except Exception:  # noqa: BLE001  a log line never changes a move
            pass

    def timing(self, now=None):
        """When the move should be where (user via the Supervisor 2026-12-07: "如果 longmove 可以计算出每一段跑动的时长，
        就可以让 AI Agent 减少轮询次数，降低 token 的消耗"): the current segment's start / expected end / seconds left
        (a walk from the yards still to go, the rest from its estimate), the whole move's remaining seconds and
        expected arrival (epoch seconds), and next_check_in_s: when a caller polling the state should look again."""
        now = self.deps.clock() if now is None else now
        out = {"segment_started_at": None, "segment_expected_done_at": None, "segment_left_s": None,
               "remaining_eta_s": None, "expected_arrival_at": None, "next_check_in_s": None}
        if self.phase != "moving" or self.seg_i >= len(self.segments):
            return out
        i, seg, c = self.seg_i, self.segments[self.seg_i], self.cfg
        eta_i = self.seg_eta[i] if i < len(self.seg_eta) else float(seg.get("seconds") or 0)
        start = self.seg_t0 if self.seg_t0 is not None else now
        left = max(0.0, start + eta_i - now)
        w = self.w or {}
        if seg.get("kind") == "walk" and self.last_mp is not None and w.get("target") is not None:
            per_yd = self.seg_cost[i] if i < len(self.seg_cost) else c["walk_factor"] / RUN_YD_S
            left = d3(self.last_mp, w["target"]) * WALK_LEFT_DETOUR * per_yd   # what is still to walk
        elif left <= 0:
            left = 5.0                                    # overdue: soon
        rest = sum(self.seg_eta[i + 1:])
        out.update(segment_started_at=round(start, 1), segment_expected_done_at=round(now + left, 1),
                   segment_left_s=round(left), remaining_eta_s=round(left + rest),
                   expected_arrival_at=round(now + left + rest, 1))
        key = (self.wait or ("",))[0]
        stage = (self.f or {}).get("stage") if seg.get("kind") == "fly" else (self.r or {}).get("stage")
        if key in ("fight", "retreat", "transport", "sheep"):
            nxt = 15.0                                     # a fight: the guards fight; look again soon
        elif key or (stage and stage not in ("air", "ride")):
            nxt = 10.0                                     # waiting for something / gathering / boarding / leaving
        else:
            nxt = min(120.0, max(10.0, 0.7 * left))
        out["next_check_in_s"] = round(nxt)
        return out

    def state(self):
        """Read without the walker's lock (the page polls it while a tick waits for the game): a field changing
        under it gives at worst a mixed view for one poll."""
        try:
            segs, i, wait, f, w = list(self.segments), self.seg_i, self.wait, self.f or {}, self.w or {}
            seg = segs[i] if self.phase == "moving" and i < len(segs) else None
            etas = list(self.seg_eta)
            tm = self.timing()
            cur = seg_brief(seg, i) if seg else None
            if cur:
                cur.update(eta_s=etas[i] if i < len(etas) else None, started_at=tm["segment_started_at"],
                           expected_done_at=tm["segment_expected_done_at"], left_s=tm["segment_left_s"])
            return {"phase": self.phase, "why": self.why, "split": self.split, "wait": wait[1] if wait else None,
                    "wait_key": wait[0] if wait else None, "to": (self.req or {}).get("to"), "main": self.main,
                    "segment": cur,
                    "segments": [dict(seg_brief(s, k), eta_s=etas[k] if k < len(etas) else None)
                                 for k, s in enumerate(segs)],
                    "remaining_eta_s": tm["remaining_eta_s"], "expected_arrival_at": tm["expected_arrival_at"],
                    "next_check_in_s": tm["next_check_in_s"], "now": round(self.deps.clock(), 1), "seq": self.seq,
                    "fly_stage": f.get("stage") if seg and seg.get("kind") == "fly" else None,
                    "ride_stage": (self.r or {}).get("stage") if seg and seg.get("kind") in ("boat", "link") else None,
                    "strikes": w.get("strikes"), "stopping": bool(self.stop_req), "since": self.t0,
                    "plan_s": (self.plan or {}).get("total_s"), "eta_s": self.eta_s,
                    "walk_eta_s": self.walk_eta_s, "fight_eta_s": self.fight_eta_s, "fight_rate": self.fight_rate,
                    "elapsed_s": round(self.deps.clock() - self.t0, 1) if self.t0 and self.phase == "moving" else None,
                    "replans": self.replans, "avoid": (self.req or {}).get("avoid") or [], "lacking": self.lacking(),
                    "known_nodes": self.usable_nodes(), "allow": (self.req or {}).get("allow") or [],
                    "stop_short_yd": (self.req or {}).get("stop_short_yd") or 0, "near_target": self.near_target,
                    "stragglers": self.stragglers,
                    "heading_ok": (self.heading or {}).get("ok"), "dist_trend": (self.heading or {}).get("dist_trend"),
                    **({"end_trap": dict(self.end_trap)} if self.end_trap else {}),
                    **({"heading": dict(self.heading)} if self.heading else {}),
                    "retreated": self.retreated, **({"notify": dict(self.notified)} if self.notified else {}),
                **({"danger": self.danger_hit} if self.danger_hit else {}),
                    **({"water": self.water_hit} if self.water_hit else {}),
                    **({"outbox_error": self.outbox_error} if self.outbox_error else {}),
                    "looted": self.looted, "bag_full": sorted(self.bag_full),
                    "busy_retries": self.busy_retries,
                    **({"swim": self._swim_text()} if self._swim_text() else {}),   # W6a: "按水面 z X 游"
                    "loot": bool((self.req or {}).get("loot", self.cfg.get("loot"))),
                    "events": list(self.events[-20:]), "warnings": (self.plan or {}).get("warnings") or []}
        except Exception as e:  # noqa: BLE001
            return {"phase": self.phase, "error": f"state: {e}"}

    # --- requests ------------------------------------------------------------------------------------------------
    def walk_cost(self, v, main):
        """The walking speed route should plan with (user 2026-12-07: "长途赶路没有飞行点时，能用多少段飞行就优先用多少段，
        目的就是运动时间最短最优"): what a yard of walking really costs, walk_factor x route's run plus the fight seconds a
        yard learnt on the main's map (2026-12-06/07: walking alone took 1.2 x the plan, Duskwood fights 10-17 s every
        100 yd), so a flight wins wherever it saves real time. -> {yd_s, fight_s_per_100yd, map} or None (off)."""
        if not self.cfg["plan_real_walk"]:
            return None
        m = (((v or {}).get("members") or {}).get(main) or {}).get("map") if main else None
        rate = self._fight_rate(m)
        per_yd = self.cfg["walk_factor"] / RUN_YD_S + rate["s_per_100yd"] / 100.0
        return {"yd_s": round(1.0 / per_yd, 2), "fight_s_per_100yd": rate["s_per_100yd"], "map": m}

    # --- no-go zones and detours (zones.py; wow commander 2026-12-12) ------------------------------------------------
    def _zones_on(self, map_, move_zones=None, v=None, main=None, ignore=(), danger=True):
        """The zones on map_: the kept ones, this move's avoid_zones (move_zones; else the running move's) and, with
        zone_detour_danger, the danger check's places that count now (radius danger_path_yd; a place the main stands
        within is left out by the detour itself)."""
        mz = (self.req or {}).get("avoid_zones") if move_zones is None else move_zones
        out = self.zones.on(map_) + [z for z in mz or [] if z.get("map") == map_]
        c = self.cfg
        if danger and c["zone_detour_danger"] and self._danger_levels() and v is not None and main:
            lv = self._level_of(v, main)
            since = self._fresh_since()
            if lv is not None:
                for e in list(self.danger.entries.values()):
                    if e["map"] != map_ or not danger_mod.entry_counts(e, lv, self._danger_levels()) or \
                            danger_mod.ignored(e["name"], ignore):
                        continue
                    always = self.danger.always(e)
                    for q in e["pts"]:
                        if since is None or always or q[3] >= since:
                            out.append({"map": map_, "x": q[0], "y": q[1], "r": float(c["danger_path_yd"]),
                                        "name": e["name"], "danger": True})
        return out

    def _split_walk(self, seg, points, why, zone=None, margin_k=1.0):
        """A walk segment -> the walks through `points` (the detour), the last one keeping the segment's end and check.
        zone / margin_k: the no-go zone these points go round and the margin's factor they took (_detour_same)."""
        frm, to = dict(seg.get("from") or {}), dict(seg.get("to") or {})
        m = to.get("map", frm.get("map"))
        a = pt(frm.get("pos"))
        speed = (float(seg["yd"]) / float(seg["seconds"])) if seg.get("yd") and seg.get("seconds") else RUN_YD_S
        extra = {"detour_zone": [zone["x"], zone["y"], zone["r"]], "margin_k": margin_k} if zone is not None else {}
        stops = [dict({"key": "Z", "kind": "point", "name": f"绕开{why}", "map": m, "pos": list(p)}, **extra)
                 for p in points]
        out, prev = [], frm
        for i, nxt in enumerate(stops + [to]):
            pa, pb = pt(prev.get("pos")) or a, pt(nxt.get("pos"))
            yd = d3(pa, pb) * 1.15 if pa is not None and pb is not None else 0.0
            last = i == len(stops)
            out.append({"n": 0, "kind": "walk", "from": dict(prev), "to": dict(nxt), "yd": round(yd),
                        "seconds": round(yd / speed), "copper": 0, "basis": "detour",
                        "check": dict(seg.get("check") or {}) if last else
                        {"state": "unknown", "detail": f"绕开{why}的点（走到这里再 path_plan）"}})
            prev = nxt
        return out

    def _with_detours(self, plan, v, main, move_zones, ignore=()):
        """Every walk of the plan on the main's map whose straight line passes a zone (_zones_on) goes round it
        (zones.detour_line): split into walks through the detour points. One that cannot: a warning, the walk as it
        was (the start then refuses: _zone_start). -> the plan (detours: [{n, zone, points}])."""
        mm = ((v or {}).get("members") or {}).get(main) or {}
        here_map = mm.get("map")
        segs = list(plan.get("segments") or [])
        if not segs:
            return plan
        out, notes, warn = [], [], []
        for s in segs:
            m = (s.get("to") or {}).get("map", (s.get("from") or {}).get("map", here_map))
            a, b = pt((s.get("from") or {}).get("pos")), pt((s.get("to") or {}).get("pos"))
            zs = self._zones_on(m, move_zones, v, main, ignore) if s.get("kind") == "walk" and a and b else []
            hit = zones_mod.line_hits(a, b, zs) if zs else []
            if not hit:
                out.append(s)
                continue
            names = "、".join(dict.fromkeys(zones_mod.label(z) for z in hit))
            # wow commander 2026-12-13 msg_891c0eb736c3 A: every detour point is path_plan'd from the main (19:23
            # STV: "绕开Grom'gol 部落营地" (-12419.6, 356.6) on the camp's sea side answered shortcut at the walk);
            # one off the ground: the other side / the wider offsets. msg_666d77ec56aa: a partial ending within
            # detour_partial_yd passes (B), a point far from the main or a failed call is left to the walk, and none
            # on the ground on either side: no move, the reason names each point (A)
            seen, grounds = {}, {}
            accept = self._point_check(main, m, here_map, seen, grounds,
                                       origin=pt((((v or {}).get("members") or {}).get(main) or {}).get("pos")),
                                       avoid=zs)
            pts = zones_mod.detour_line(a, b, zs, self.cfg["zone_detour_margin"], accept=accept)
            bad = None
            if pts is None and accept is not None:
                pts = zones_mod.detour_line(a, b, zs, self.cfg["zone_detour_margin"])
                if pts:   # refused ones only (not the far / partial_near / failed ones it took)
                    bad = {p: st for p, st in seen.items() if st not in POINT_OK + PLAN_TAKEN
                           and not str(st).startswith("error")}
            if not pts:
                warn.append(f"第 {s.get('n')} 段步行穿过 {names}，找不到绕开的路")
                out.append(dict(s, zone_blocked=[zones_mod.label(z) for z in hit]))
                continue
            note = {"n": s.get("n"), "zone": names, "points": pts}
            if seen:
                note["checked"] = [{"point": list(p), "status": st} for p, st in seen.items()]
            if bad:
                # wow commander msg_666d77ec56aa A (2026-12-13 23:03:33: the unchecked point was walked to and
                # answered no_path 811 yd on): no move with points refused on both sides; the reason names each
                why_bad = "两侧的绕路点 path_plan 都不行：" + "、".join(
                    f"({p[0]:.0f}, {p[1]:.0f}) {st}" for p, st in bad.items())
                warn.append(f"第 {s.get('n')} 段步行绕开 {names}：{why_bad}")
                out.append(dict(s, zone_blocked=[zones_mod.label(z) for z in hit], zone_why=why_bad))
                continue
            notes.append(note)
            warn.append(f"第 {s.get('n')} 段步行绕开 {names}（多走 {len(pts)} 个点）")
            pieces = self._split_walk(s, pts, names, zone=hit[0])   # the zone: _detour_same at the walk
            if accept is not None and not bad:
                self._ground_pieces(pieces, seen, grounds, names)   # every point on the ground, reachable
                note["points"] = [list(x["to"]["pos"]) for x in pieces[:-1]]
            out += pieces
        if not notes and not warn:
            return plan
        for i, s in enumerate(out):
            out[i] = dict(s, n=i + 1)
        return dict(plan, segments=out, total_s=sum(float(x.get("seconds") or 0) for x in out),
                    detours=notes, warnings=list(plan.get("warnings") or []) + warn)

    @staticmethod
    def _ground_pieces(pieces, seen, grounds, names):
        """The detour walks (all but the last) to points path_plan accepted: check connected; wow commander
        msg_c45577553b67 (21:34:45 STV: the point's z was the end's 16.6, the ground there 39.6): a point with a
        complete answer whose actual_end is less than END_GROUND_D2 across takes that z (check.ground_from: the old
        one; the next walk's from follows); every walk's yd / seconds from the new points (review-batch2 item 7)."""
        for i, x in enumerate(pieces[:-1]):
            key = tuple(round(float(c), 1) for c in x["to"]["pos"])
            st = seen.get(key)
            if st == "far":                             # msg_666d77ec56aa: checked when the walk to it starts
                x["check"] = dict(x["check"], state="unknown", detail=f"绕开{names}的点：离主力超过 "
                                  f"{PLAN_CHECK_FAR_YD:.0f} 码，走到附近再查")
                continue
            if str(st).startswith("error"):             # a failed check: as unchecked (review-plan-detour item 1)
                x["check"] = dict(x["check"], state="unknown", detail=f"绕开{names}的点：path_plan 检查失败（{st}），走到时再查")
                continue
            if st == "partial_near":                    # B: the point becomes the partial end (the ground there)
                g = grounds.get(key)[1]
                x["check"] = dict(x["check"], state="connected", partial_from=list(x["to"]["pos"]),
                                  detail=f"绕开{names}的点：path_plan partial，终点离点 {d3(g, key):.0f} 码，用这个终点")
                x["to"]["pos"] = [round(float(c), 1) for c in g]
                pieces[i + 1]["from"] = dict(pieces[i + 1]["from"], pos=list(x["to"]["pos"]))
                continue
            if st not in POINT_OK:
                continue                                # not one of the checked points (a via point)
            x["check"] = dict(x["check"], state="connected", detail=f"绕开{names}的点：path_plan {st}")
            g = grounds.get(key)
            if g is not None and d2(g, x["to"]["pos"]) < END_GROUND_D2 and abs(g[2] - x["to"]["pos"][2]) > 0.5:
                x["check"]["ground_from"] = round(float(x["to"]["pos"][2]), 1)
                x["to"]["pos"] = [x["to"]["pos"][0], x["to"]["pos"][1], round(float(g[2]), 1)]
                pieces[i + 1]["from"] = dict(pieces[i + 1]["from"], pos=list(x["to"]["pos"]))
        for x in pieces:
            fa, tb = pt((x.get("from") or {}).get("pos")), pt((x.get("to") or {}).get("pos"))
            if fa is not None and tb is not None and x.get("yd") and x.get("seconds"):
                speed = float(x["yd"]) / float(x["seconds"])
                x["yd"] = round(d3(fa, tb) * 1.15)
                x["seconds"] = round(x["yd"] / speed)

    def _point_check(self, main, m, here_map, seen, grounds=None, walk=False, origin=None, avoid=None):
        """msg_891c0eb736c3 A: accept(point) for zones.detour_line: path_plan from the main to the point (on the
        main's map only, once a point: seen {point: status}) is complete or truncated (POINT_OK); shortcut, no_path:
        not; a partial / a far point / a failed call: see below. None (nothing checked) off the main's map or without a main. grounds {point:
        actual_end} of the complete answers (msg_c45577553b67: the ground's z there). walk (the tick's detours,
        review-detour-bc items 2-3): a failed / busy call accepts the point unchecked (as before this check), at most
        WALK_POINT_CHECKS calls, and none once a stop is asked (each point after that refused). Plan time (wow
        commander msg_666d77ec56aa B): a partial answer ending within detour_partial_yd of the point passes, the point
        becomes that end (grounds: ("partial", end)); a point farther than PLAN_CHECK_FAR_YD from origin (the main)
        passes unchecked ("far": checked when the walk to it starts); a failed / busy call at plan time too
        (review-plan-detour item 1: a server error never refuses a move). avoid: the zones a partial end must not lie
        in (review-plan-detour item 2, as the walk-time rule)."""
        if not main or m != here_map:
            return None

        def accept(p):
            key = tuple(round(float(x), 1) for x in p)
            if walk and key not in seen and (len(seen) >= WALK_POINT_CHECKS or self.stop_req):
                return False                            # not checked any more: not taken (the tick is not held longer)
            if not walk and key not in seen and origin is not None and d2(origin, key) > PLAN_CHECK_FAR_YD:
                seen[key] = "far"                       # checked when the walk to it starts closer
                return True   # (a path_plan from that far only truncates: the walk-time check judges it)
            if key not in seen:
                try:
                    r = self._call(main, "path_plan", x=key[0], y=key[1], z=key[2])
                    seen[key] = (r or {}).get("status") if isinstance(r, dict) else None
                    end = pt(r.get("actual_end")) if isinstance(r, dict) else None
                    # msg_9fb277f6b966 (2), review-roadcheck 1/2/5/6 (08:33 Loch Modan: a truncated answer ending on a
                    # ridge 119 yd above the point was taken while walking): an answer whose end lies more than
                    # POINT_END_DZ above / below the point itself is no way there, at plan time and while walking;
                    # its own status (not one of POINT_OK: the refused ones are named, no fallback takes them)
                    if seen[key] in POINT_OK and end is not None and abs(end[2] - key[2]) > POINT_END_DZ:
                        seen[key] = f"{seen[key]}_z{end[2] - key[2]:+.0f}"
                    if grounds is not None and seen[key] == "complete" and end is not None:
                        grounds[key] = end
                    if not walk and seen[key] == "partial" and end is not None \
                            and d3(end, key) <= self.cfg["detour_partial_yd"] and grounds is not None \
                            and not any(zones_mod.inside(end, z) for z in avoid or []):
                        seen[key] = "partial_near"      # B: the partial end is the point
                        grounds[key] = ("partial", end)
                except Exception as e:  # noqa: BLE001  logged by _call; counts as not checked on the ground
                    seen[key] = f"error: {str(e)[:60]}"
            return seen[key] in POINT_OK + PLAN_TAKEN or str(seen[key]).startswith("error")
        return accept

    @staticmethod
    def _verified_walks(plan):
        """msg_891c0eb736c3 B: a plan counts as verified only when every walk is (verified / connected / portal) ->
        the plan with verified false and unverified [{n, state, why}] when one is not (verified stays as route gave
        it when it is not true)."""
        if not isinstance(plan, dict) or not plan.get("ok") or not plan.get("verified"):
            return plan
        open_ = [{"n": x.get("n"), "state": (x.get("check") or {}).get("state"),
                  "why": (x.get("check") or {}).get("unverified") or (x.get("check") or {}).get("detail")}
                 for x in plan.get("segments") or [] if x.get("kind") == "walk"
                 and ((x.get("check") or {}).get("state") not in ("verified", "connected", "portal")
                      or x.get("zone_blocked"))]   # review-plan-detour2 nit 5: a refused walk is no verified one
        for u, x in zip(open_, [x for x in plan.get("segments") or [] if x.get("kind") == "walk"
                                and ((x.get("check") or {}).get("state") not in ("verified", "connected", "portal")
                                     or x.get("zone_blocked"))]):
            if x.get("zone_why"):
                u["why"] = x["zone_why"]
        return dict(plan, verified=False, unverified=open_) if open_ else plan

    def _zone_start(self, plan, v, main, move_zones):
        """-> a refusal when the end lies in a kept zone or one of avoid_zones, or a walk (not the main's first, which
        its path_plan route judges) still passes one after the detours, else None. The danger places are the danger
        check's (_danger_start)."""
        mm = ((v or {}).get("members") or {}).get(main) or {}
        here_map, here = mm.get("map"), pt(mm.get("pos"))
        segs = list(plan.get("segments") or [])
        end = (segs[-1].get("to") if segs else None) or plan.get("to") or {}
        ep, em = pt(end.get("pos")), end.get("map", here_map)
        if ep is not None:
            for z in self._zones_on(em, move_zones, danger=False):
                if zones_mod.inside(ep, z) and not (here is not None and em == here_map and zones_mod.inside(here, z)):
                    return {"ok": False, "error": f"没有出发：终点在禁行区 {zones_mod.label(z)} 里（{z['x']:.0f}, "
                                                  f"{z['y']:.0f}，半径 {z['r']:.0f} 码）；换个终点，或去掉这个禁行区",
                            "zone": z}
        for s in segs:
            if s.get("zone_blocked"):
                return {"ok": False, "error": f"没有出发：第 {s.get('n')} 段步行穿过禁行区 "
                                              f"{'、'.join(s['zone_blocked'])}，找不到绕开的路"
                                              + (f"（{s['zone_why']}）" if s.get("zone_why") else "")
                                              + "；禁行区挡住了主路，需要指挥官决定（换路线 / 目标，或改这个禁行区）",
                        "zone": s["zone_blocked"]}
        return None

    def _detour_now(self, mp, seg, force=None, why="禁行区", via=None, same_stop=False, cause=None):
        """Walking: the server's route of this walk passes a zone (force: that one, the straight line may miss it)
        -> the walk from here through detour points replaces the rest of this segment (True), or False when none is
        found or zone_detour_max is used up. via: a point to walk back to first, the detour from there (the main's
        last dry point when it has just walked into water: _wet_ahead). same_stop (the no-go zone check of a planned
        walk): this walk goes to a detour point already and the new one is that point again (_detour_same) -> wider
        ones, else the stop here (True, phase stopped)."""
        c = self.cfg
        if self.zone_detours >= c["zone_detour_max"] or not self.w:
            return False
        v = self.view_now
        m = (((v or {}).get("members") or {}).get(self.main) or {}).get("map")
        zs = self._zones_on(m, None, v, self.main, (self.req or {}).get("ignore_danger") or [])
        if force is not None and force not in zs:
            zs = zs + [force]
        t = self.w["target"]
        a = list(via) if via is not None else list(mp)
        # wow commander msg_789573b16f5a (22:06:49 STV: the walk-time detour point (-13198.8, -152.8) at the main's z
        # 30.9, path_plan no_path, the stop): every point path_plan'd from the main as at plan time; off the ground ->
        # the other side, then the wider margins; a complete one takes the ground's z (_ground_pieces); none on the
        # ground: the stop, naming each point and its answer
        # review-detour-bc: not with `via` (a water detour walks back to its dry point first, as before: the points
        # are not checked from the swimming main); a failed or busy call is no refusal (the point unchecked, as
        # before); at most WALK_POINT_CHECKS calls a detour, none once a stop is asked
        seen, grounds = {}, {}
        accept = self._point_check(self.main, m, m, seen, grounds, walk=True) \
            if m is not None and via is None else None
        pts = zones_mod.detour_line(a, list(t), zs, c["zone_detour_margin"], force=force)   # as before (the same check)
        k = 1.0
        if same_stop and force is not None and via is None:
            same = self._detour_same(mp, seg, pts, t, zs, force, why, accept=accept, cause=cause)   # checked too
            if same is None:
                return True                              # stopped (_detour_same)
            if same is not False:
                seg, pts, k = same                       # this detour point skipped: wider points to the walk after it
                accept = None                            # checked in _detour_same already
        if accept is not None:
            pts = zones_mod.detour_line(a, list(t), zs, c["zone_detour_margin"], force=force, accept=accept)
            if pts is None and any(st not in POINT_OK and not str(st).startswith("error") for st in seen.values()):
                for kk in DETOUR_WIDER:   # only when points were refused (no candidate at all: the stop as before)
                    pts = zones_mod.detour_line(a, list(t), zs, c["zone_detour_margin"] * kk, force=force,
                                                accept=accept)
                    if pts is not None:
                        k = kk
                        break
                bad = [{"point": list(q), "status": st} for q, st in seen.items()
                       if st not in POINT_OK and not str(st).startswith("error")]
                if pts is None and self.stop_req:          # review-detour-bc2 item 1: the operator's stop, as asked
                    self._stop(self.stop_req)
                    return True
                if pts is None and bad:
                    capped = len(seen) >= WALK_POINT_CHECKS
                    self.log("detour_refused", n=self.seg_i + 1, why=why, at=r1(mp), checked=bad, capped=capped)
                    self._stop(f"走路中要绕开{why}，两侧（含放宽的偏移）的绕路点 path_plan 都不行："
                               + "、".join(f"({b['point'][0]:.0f}, {b['point'][1]:.0f}) {b['status']}" for b in bad[:6])
                               + (f"（检查了 {len(seen)} 个点，到上限）" if capped else "") + "：交回给执行者")
                    return True
        if not pts:
            if self.stop_req and seen:                     # a stop asked while it checked: that stop
                self._stop(self.stop_req)
                return True
            return False
        if via is not None:
            pts = [[round(x, 1) for x in a]] + pts
        if all(d2(q, mp) <= DETOUR_HERE_YD for q in pts):
            # a detour to where the main stands gets nowhere: the same plan, the same zone, the same detour again
            # (2026-12-13 05:20:18-05:20:28 Dustwallow: five detours 1 yd from the main every 2 s, then the stop);
            # the stop now, the first time
            self.log("detour_here", n=self.seg_i + 1, why=why, points=pts, at=r1(mp))
            return False
        here = dict(seg.get("from") or {}, name=self.main, pos=[round(x, 2) for x in mp])
        pieces = self._split_walk(dict(seg, **{"from": here}), pts, why, zone=force, margin_k=k)
        if seen:
            self._ground_pieces(pieces, seen, grounds, why)
            pts = [list(x["to"]["pos"]) for x in pieces[:-1]]
        self.zone_detours += 1
        self.log("detour", n=self.seg_i + 1, why=why, points=pts, at=r1(mp), detours=self.zone_detours)
        self.segments[self.seg_i:self.seg_i + 1] = pieces
        for i, x in enumerate(self.segments):
            x["n"] = i + 1
        self._eta()
        self._begin_segment()
        return True

    def _detour_same(self, mp, seg, pts, t, zs, force, why, accept=None, cause=None):
        """wow commander 2026-12-13 msg_fc1ff4085858 (14:04:58-14:05:04 Dustwallow: the route to a detour point 10 yd
        outside the Mirefin camp cut into the camp's edge; the detour found for that walk was the same point, six
        times, then the stop): this walk goes to a detour point made for this very zone (basis detour, its end a
        "point" with detour_zone, a walk after it) and its route crosses that zone again -> the next wider margin
        (x 3, then x 9 of zone_detour_margin; the point keeps the factor it took, margin_k) from here to the walk after
        it, this detour point skipped: (that walk, the points, the factor); none left, or each still the same point
        (within DETOUR_SAME_YD of it) -> the stop now with its reason (None); not this case: False. One detour_same
        line either way. The zone itself is never made smaller (msg_fc1ff4085858: no edge tolerance)."""
        c = self.cfg
        to = seg.get("to") or {}
        nxt = self.segments[self.seg_i + 1] if self.seg_i + 1 < len(self.segments) else None
        dz = to.get("detour_zone")
        same_zone = dz == [force["x"], force["y"], force["r"]] or (
            force.get("danger") and isinstance(dz, list) and len(dz) == 3 and dz[2] == force["r"]
            and d2(dz, [force["x"], force["y"]]) <= DETOUR_SAME_YD)   # a danger place: the mob's sighting moves a bit
        if seg.get("basis") != "detour" or to.get("kind") != "point" or not nxt or nxt.get("kind") != "walk" \
                or not same_zone:
            return False
        chk = nxt.get("check") or {}
        t2 = (pt(chk.get("actual_end")) if chk.get("state") == "verified" else None) or pt((nxt.get("to") or {}).get("pos"))
        k0 = float(to.get("margin_k") or 1.0)
        tried, found, k = [], None, None
        for kk in (1.0,) + DETOUR_WIDER:
            if kk <= k0:
                tried.append(c["zone_detour_margin"] * kk)
                continue
            mg = c["zone_detour_margin"] * kk
            tried.append(mg)
            p2 = zones_mod.detour_line(list(mp), list(t2), zs, mg, force=force, accept=accept) \
                if t2 is not None else None          # review-detour-bc item 5: its wider points checked too
            if p2 and d2(p2[0], t) > DETOUR_SAME_YD:
                found, k = p2, kk
                break
        self.log("detour_same", n=self.seg_i + 1, why=why, at=r1(mp), point=r1(t), again=r1(pts[0]) if pts else None,
                 margins=tried, points=found, ok=found is not None)
        if found is None and self.stop_req:              # review-plan-detour2 nit 1: the operator's stop, as asked
            self._stop(self.stop_req)
            return None
        if found is None:
            if cause:   # review-plan-detour item 3: the walk-time go-round of a point path_plan refused
                self._stop(f"去绕路点 {r1(t)}（{why}）时 path_plan 回答 {cause}，从这里换更远的绕路点（余量 "
                           f"{'、'.join(f'{x:g}' for x in tried)} 码）也没有能走的：交回给执行者，请手动给一个中转点")
            elif force.get("danger"):   # review-danger-same 1: a mob, not a zone's edge
                self._stop(f"去绕行点 {r1(t)} 的路线又经过{why}附近，换更远的绕行点（余量 "
                           f"{'、'.join(f'{x:g}' for x in tried)} 码）也绕不开：交回给执行者，换路线或目标；确实要去就带 "
                           f"ignore_danger: [\"{force.get('name') or ''}\"] 重新出发")
            else:
                self._stop(f"去绕行点 {r1(t)} 的路线本身也穿过{why}（服务器寻路切进了区域边缘），"
                           f"换更远的绕行点（余量 {'、'.join(f'{x:g}' for x in tried)} 码）也不行：交回给执行者，请手动给一个中转点")
            return None
        here = dict(seg.get("from") or {}, name=self.main, pos=[round(x, 2) for x in mp])
        del self.segments[self.seg_i]                    # this detour point: skipped
        self.segments[self.seg_i] = dict(nxt, **{"from": here})
        for i, x in enumerate(self.segments):
            x["n"] = i + 1
        self._begin_segment()
        return self.segments[self.seg_i], found, k

    def make_plan(self, to, frm=None, avoid=None, walk_only=False, allow=None, refuse_note=False, ignore_danger=None,
                  ignore_water=False, avoid_zones=None):
        """_make_plan; a plan from the main also carries the brief of the old places it passes (W-D,
        _with_danger_brief: warnings and danger_old) and, with refuse_note (POST /api/longmove/plan only), what the
        memory says of a start now (would_refuse): POST /api/longmove/plan, a start's plan, a replan. ignore_danger
        (POST /api/longmove/plan's, as a start would take it): those mobs are left out of the brief and the note
        (Supervisor msg_2aa2bbba7b6f: a plan with ignore_danger does not say "出发会被拒" for them). With refuse_note
        the water memory's note too (small-4 C, _with_water_note), also while the danger check is off; ignore_water
        (as a start would take it): none.
        One view for both (review-danger-fresh 5: no second read, no second GET /api/party); the memory is read under
        danger_lock (the HTTP side plans outside the service's lock while a tick may be learning)."""
        v = self.deps.view()
        plan = self._make_plan(v, to, frm, avoid=avoid, walk_only=walk_only, allow=allow)
        if not isinstance(plan, dict) or not plan.get("ok"):
            return plan
        main = (v or {}).get("main")
        if not main or (frm and str(frm).strip().lower() != f"char:{main}".lower()):
            return plan
        here_map = (((v or {}).get("members") or {}).get(main) or {}).get("map")
        if avoid_zones:   # a zone without its map: the main's
            avoid_zones[:] = [dict(z, map=here_map) if z.get("map") is None else z for z in avoid_zones]
        try:      # no-go zones (zones.py): a walk that passes one goes round it
            with self.danger_lock:
                plan = self._with_detours(plan, v, main, avoid_zones, [str(x) for x in ignore_danger or []])
        except Exception as x:  # noqa: BLE001  a help: the plan as route made it (the start still checks the zones)
            self.log("zone_error", error=f"detour: {type(x).__name__}: {str(x)[:160]}")
        plan = self._verified_walks(plan)         # msg_891c0eb736c3 B
        if self._danger_levels():
            ignore = [str(x) for x in ignore_danger or []]
            with self.danger_lock:
                plan = self._with_danger_brief(plan, v, main, ignore, note=refuse_note)
        if refuse_note and not ignore_water:    # small-4 C: "按现在的水下记忆，出发会被拒"
            plan = self._with_water_note(plan, v, main)
        return plan

    def _make_plan(self, v, to, frm=None, avoid=None, walk_only=False, allow=None):
        """The route plan from the main (or frm) to `to`, nothing moves. -> the route answer (ok false on errors).
        v: the view (make_plan's).
        avoid: flight node ids / name fragments to leave out, besides every node a member is known to lack.
        walk_only: one walk from the main, whatever route would choose. From the main, a route plan that flies but
        walks more than detour_ratio x the straight line is checked against one path_plan straight there (field
        report 7, 2026-12-07 00:57: Abercrombie -> Darkshire came back as a 4,421 yd walk to Nethergarde Keep plus
        a flight; route had cached one partial path_plan as unreachable; the direct walk was about 1,600 yd).
        Needs no lock: it only reads the view, asks the planner (which has its own lock) and path_plans."""
        main = (v or {}).get("main")
        if not frm and not main:
            return {"ok": False, "error": "没有主力（module 2 的 main 为空，或数据不新鲜）：不知道从谁出发"}
        own = not frm or str(frm).strip().lower() == f"char:{main}".lower()
        if walk_only and not own:
            return {"ok": False, "error": "walk_only 只能从主力现在的位置规划（path_plan 从角色脚下算）"}
        req = {"from": frm or f"char:{main}", "to": to}
        if main:
            req["char"] = main
        cost = self.walk_cost(v, main)
        if cost:
            req["walk_yd_s"] = cost["yd_s"]
        if self.cfg["known_nodes_only"]:
            req["discovered"] = self.usable_nodes(sorted((v or {}).get("members") or {}))
            req["depart_yd"] = self.cfg["depart_new_yd"]
            if allow:
                req["allow"] = list(allow)
        av = list(avoid or []) + [i for i in self.lacking() if i not in (avoid or [])]
        if av:
            req["avoid"] = av
        if walk_only:
            req["verify"] = False            # route only names the end; the walk is checked below
        try:
            plan = self.deps.plan(req)
        except Exception as e:  # noqa: BLE001
            plan = {"ok": False, "error": f"规划失败：{str(e)[:200]}"}
        if cost and isinstance(plan, dict) and plan.get("ok"):
            plan = dict(plan, walk_cost=cost)
        if walk_only and not (isinstance(plan, dict) and plan.get("ok")):
            end = point_of(to)                # a plain point needs no route to name it
            if end is None:
                return plan
            plan = {"ok": True, "to": {"key": "E", "kind": "end", "name": to, "map": end[0], "pos": end[1]},
                    "segments": [], "warnings": [f"route 没给出路线（{(plan or {}).get('error')}）：按坐标直接步行"]}
        if not own or not isinstance(plan, dict) or not plan.get("ok"):
            return plan
        try:
            return self._direct_check(plan, v, main, walk_only)
        except Exception as e:  # noqa: BLE001  the check is a help: route's own plan stands (not for walk_only)
            if walk_only:
                return {"ok": False, "error": f"walk_only：path_plan 失败：{str(e)[:160]}"}
            return dict(plan, warnings=list(plan.get("warnings") or []) + [f"直接步行的检查出错：{str(e)[:120]}"])

    def _direct_check(self, plan, v, main, walk_only):
        c = self.cfg
        mm = ((v or {}).get("members") or {}).get(main) or {}
        mp, end = pt(mm.get("pos")), plan.get("to") or {}
        ep = pt(end.get("pos"))
        segs = plan.get("segments") or []
        if mp is None or ep is None or end.get("map") != mm.get("map"):
            if walk_only:
                return {"ok": False, "error": "walk_only：终点不在主力所在的地图上，或位置不知道"}
            return plan
        walk_yd = sum(float(s.get("yd") or 0) for s in segs if s.get("kind") == "walk")
        straight = d3(mp, ep)
        detour = any(s.get("kind") != "walk" for s in segs) and walk_yd > c["detour_ratio"] * straight
        if not walk_only and not detour:
            return plan
        r = self._call(main, "path_plan", x=ep[0], y=ep[1], z=ep[2])
        r = r if isinstance(r, dict) else {}
        aend = pt(r.get("actual_end"))
        yd = float(r.get("total_yd") or 0)
        reach = aend is not None and d2(aend, ep) <= 5.0 and abs(aend[2] - ep[2]) <= c["arrive_dz"]
        ok = r.get("status") == "complete" or (r.get("status") == "partial" and reach)
        info = {"route_walk_yd": round(walk_yd), "straight_yd": round(straight), "status": r.get("status"),
                "yd": round(yd) if yd else None, "end_left_yd": round(d3(aend, ep)) if aend else None}
        yd_cmp = yd or straight * 1.3            # no length in the answer: route's own detour estimate
        left = d3(aend, ep) if aend else None
        # a partial that got most of the way: the server's search ran out on a long route (field report 7: 230 yd
        # short of 1,400). Walk to where it ended, then plan the rest from there (a partial again stops as usual).
        two = (not ok and r.get("status") == "partial" and left is not None and yd > 0
               and left <= c["direct_partial_left"] * straight)
        if two:
            yd_cmp = yd + left * 1.3
        if not walk_only and not ((ok or two) and yd_cmp < walk_yd):
            return dict(plan, direct=info, warnings=list(plan.get("warnings") or []) + [
                f"这条路线绕路可疑：步行 {walk_yd:.0f} 码再坐车 / 飞，而直线只有 {straight:.0f} 码；直接 path_plan "
                f"{r.get('status')}" + (f"，停在离终点 {info['end_left_yd']} 码处" if aend and not ok else "") +
                "。可以用 walk_only 直接走，或换个终点坐标"])
        speed = next((float(s["yd"]) / float(s["seconds"]) for s in segs
                      if s.get("kind") == "walk" and s.get("yd") and s.get("seconds")), RUN_YD_S)
        start_pl = {"key": "S", "kind": "start", "name": main, "map": mm.get("map"), "pos": [round(x, 2) for x in mp]}
        if two:
            mid = {"key": "D", "kind": "point", "name": "直接 path_plan 的终点", "map": mm.get("map"),
                   "pos": [round(x, 2) for x in aend]}
            new = [{"n": 1, "kind": "walk", "from": start_pl, "to": mid, "yd": round(yd), "seconds": round(yd / speed),
                    "copper": 0, "basis": "direct",
                    "check": {"state": "verified", "actual_end": aend, "detail": "path_plan partial（走到这里再规划）"}},
                   {"n": 2, "kind": "walk", "from": dict(mid), "to": dict(end), "yd": round(left * 1.3),
                    "seconds": round(left * 1.3 / speed), "copper": 0, "basis": "estimate",
                    "check": {"state": "unknown", "detail": "第一段走完后再 path_plan"}}]
            why = (f"route 的路线步行 {walk_yd:.0f} 码再坐车 / 飞；直接 path_plan 走了 {yd:.0f} 码停在离终点 {left:.0f} 码处"
                   f"（服务器单次寻路走不完长路）：改成直接步行，到那里再规划剩下的")
            return dict(plan, segments=new, total_s=sum(s["seconds"] for s in new), copper=0,
                        direct=dict(info, used=True, legs=2), warnings=list(plan.get("warnings") or []) + [why])
        yd_w = yd_cmp
        seg = {"n": 1, "kind": "walk", "from": start_pl,
               "to": dict(end), "yd": round(yd_w), "seconds": round(yd_w / speed), "copper": 0, "basis": "direct",
               "check": ({"state": "verified", "actual_end": aend, "detail": f"path_plan {r.get('status')}"} if ok else
                         {"state": "unknown", "detail": f"path_plan {r.get('status')}"})}
        why = ("walk_only：只步行" if walk_only else
               f"route 的路线步行 {walk_yd:.0f} 码再坐车 / 飞，直接步行只要 {yd_cmp:.0f} 码（path_plan {r.get('status')}）："
               f"改成直接步行")
        warn = [why] + ([] if ok else [f"直接 path_plan {r.get('status')}，没走到终点（离终点 "
                                       f"{info['end_left_yd']} 码）：走到那里会停下"])
        return dict(plan, segments=[seg], total_s=seg["seconds"], copper=0, direct=dict(info, used=True),
                    warnings=list(plan.get("warnings") or []) + warn)

    def check_start(self):
        """-> an error answer when a move cannot start now, else None."""
        if self.closing:
            return {"ok": False, "error": "长途移动程序正在退出，不能出发"}
        if self.phase == "moving":
            return {"ok": False, "error": "已经在长途移动中，先停止"}
        v = self.deps.view()
        if not v or not v.get("main"):
            return {"ok": False, "error": "没有主力（module 2 的 main 为空，或数据不新鲜），不能出发"}
        mm = (v.get("members") or {}).get(v["main"]) or {}
        if mm.get("map") not in (0, 1):
            return {"ok": False, "error": f"{v['main']} 不在大陆地图上（map {mm.get('map')}）：v1 不在副本里长途移动"}
        return None

    def start(self, to, plan=None, avoid=None, stop_short_yd=0.0, walk_only=False, allow=None, notify=None,
              loot=None, ignore_danger=None, ignore_danger_in_view=False, ignore_water=False, avoid_zones=None,
              near_fight_yd=None):
        """Start a move. plan: one made outside the lock by make_plan (the HTTP side plans first, then commits).
        stop_short_yd: the move ends this many yards (straight line) before `to`, the main stopped there.
        walk_only: one walk (make_plan). notify: {to, reply_to?, subject_prefix?, cc?} (checked by the HTTP side):
        an Orca message when the move ends (_notify). loot: False = no loot after fights this move (None: config).
        ignore_danger: mob names this move does not refuse or stop for when remembered (danger.py; the executor
        knows the risk); ignore_danger_in_view: also not when one of them is in view on the way. ignore_water (small-4
        C): a remembered water place (water.py) neither refuses the start nor stops a planned route."""
        if self.exit_req:
            # review-lootplus-1b item 1: a stop all / quit asked for since the last tick stops loot+'s run as asked (B)
            # now, and is done with: neither the A stop below takes its place nor a later stop of this move repeats it
            self._lp_exit()
        bad = self.check_start()
        if bad:
            return bad
        main = self.deps.view()["main"]
        plan = plan if plan is not None else self.make_plan(to, avoid=avoid, walk_only=walk_only, allow=allow,
                                                            ignore_danger=ignore_danger, avoid_zones=avoid_zones)
        if not plan.get("ok"):
            return plan
        ignore = [str(x) for x in ignore_danger or []]
        v0 = self.deps.view()
        blocked = self._zone_start(plan, v0, main, avoid_zones or [])
        if blocked:
            self.log("zone_refused", to=to, main=main, why=blocked["error"])
            return blocked
        if self._danger_levels():         # review npc 7: the start judges the end and later walks by the memory, which
            self.danger_sight_t = 0.0     # idle reads the cache only every 15 s: read it now (two GETs, ~36 ms)
            try:
                self._learn_sightings(v0 or {}, self.deps.clock())
            except Exception as x:  # noqa: BLE001  the memory never stops a move
                self.log("danger_error", error=f"{type(x).__name__}: {str(x)[:160]}")
        refused = self._danger_start(plan, v0, main, ignore, float(stop_short_yd or 0.0))
        plan = self._with_danger_brief(plan, v0, main, ignore, float(stop_short_yd or 0.0))   # W-D: after the read
        if refused:
            if plan.get("danger_old"):
                refused = dict(refused, warnings=[o["text"] for o in plan["danger_old"]], danger_old=plan["danger_old"])
            self.danger_hit = {"where": "start", "hits": refused["danger"][:5]}
            self.log("danger_refused", to=to, main=main, why=refused["error"], hits=refused["danger"][:5])
            return refused
        wet = None if ignore_water else self._water_start(plan, v0, main)     # small-4 C
        if wet:
            self.water_hit = {"where": "start", "hits": wet["water"][:5]}
            self.log("water_refused", to=to, main=main, why=wet["error"], hits=wet["water"][:5])
            return wet
        self._lp_stop("longmove start")   # loot+ ends its run, sending nothing (3.3 A): the long move leads now
        t0 = self.deps.clock()
        self.req, self.plan, self.main = {"to": to, "avoid": list(avoid or []), "walk_only": bool(walk_only),
                                          "allow": list(allow or []),
                                          "stop_short_yd": float(stop_short_yd or 0.0),
                                          "notify": dict(notify) if notify else None,
                                          "loot": bool(self.cfg["loot"]) if loot is None else bool(loot),
                                          "ignore_danger": ignore,
                                          "ignore_danger_in_view": bool(ignore_danger_in_view),
                                          "ignore_water": bool(ignore_water),
                                          "avoid_zones": list(avoid_zones or []),
                                          # wow commander msg_c80c16075d5c (1): grind's moves to its centres
                                          "near_fight_yd": None if near_fight_yd is None else float(near_fight_yd)}, \
            plan, main
        self.notified = {"to": notify["to"], "state": "armed"} if notify else None
        self.lt, self.post_stop, self.rested, self.loot_due, self.loot_retreat = None, False, None, False, False
        self.mage_wait, self.rest_saved = False, None
        self.looted, self.looted_ids, self.bag_full = 0, set(), set()
        self.busy_retries = 0
        self.main_air, self.surfaced, self.main_track, self.air_walk_t = None, {}, [], {}
        self.main_dry = None         # W6a item 1: where the main stood when its status last said not swimming
        self.start_map = (((self.deps.view() or {}).get("members") or {}).get(main) or {}).get("map")
        self.segments = list(plan.get("segments") or [])
        self.w = self.f = None
        self._reset_timers()
        self.replans, self.t0 = 0, t0
        self.zone_detours = 0
        self.wet_zones = []
        self.pause_t0, self.seg_paused = None, 0.0
        self.near_fight = self.near_target = None
        self.near_crowd, self.near_crowd_stop = None, None   # msg_c80c16075d5c (1)
        self.near_resumes = 0
        self.portal_hops = 0
        self.heading = self.end_trap = None
        self.end_high_said = set()
        self.end_level_said = set()   # the ends _end_level warned of this move
        self.danger_hit = self.water_hit = None
        self.gather_t, self.stragglers = {}, None
        self.nudge = {}
        self.retreat_seen = self.retreated = None
        self.seg_i, self.phase, self.why, self.wait, self.split, self.stop_req = 0, "moving", None, None, False, None
        self._eta()
        self.log("start", to=to, main=main, segments=[seg_brief(s, i) for i, s in enumerate(self.segments)],
                 total_s=plan.get("total_s"), eta_s=self.eta_s, walk_eta_s=self.walk_eta_s,
                 fight_eta_s=self.fight_eta_s, fight_rate=self.fight_rate, warnings=plan.get("warnings"),
                 walk_only=bool(walk_only) or None, walk_cost=plan.get("walk_cost"), direct=plan.get("direct"),
                 **({"notify": dict(notify)} if notify else {}), **({} if self.req["loot"] else {"loot": False}),
                 **({"ignore_water": True} if ignore_water else {}))
        if notify:
            self.beat_t, self.stall_for = t0, None
            self._outbox_arm(notify, t0)
        self._begin_segment()
        low = self._mage_low((v0 or {}).get("members") or {})
        if low and self.cfg["rest_max_s"] > 0 and self.phase == "moving":
            # the mage drinks first (Supervisor 2026-12-08 msg_91055706efa4 "longmove 出发前和打完架以后，也等法师喝水")
            self.wait, self.rest_since = ("rest_start", "出发前休息：" + "、".join(low)), t0
            self.log("wait", key="rest_start", why=self.wait[1])
        return {"ok": True, "plan": plan, "eta_s": self.eta_s,
                "segment_eta_s": list(self.seg_eta), **{k: v for k, v in self.timing().items()
                                                        if k in ("remaining_eta_s", "expected_arrival_at",
                                                                 "next_check_in_s")},
                "seq": self.seq,
                "wait": "GET /api/longmove/wait?since=<seq>&timeout=<1-300 s>: answers at once when the move ends, "
                        "stops, a segment is done, a fight / retreat pause begins or it plans again, else at the "
                        "timeout; pass the answer's seq as the next since. Or GET /api/longmove after next_check_in_s"}

    def request_stop(self, why="停止（请求）", exit=False, how="exit"):
        """Thread-safe: the next tick stops the move (and the main). exit (the console's quit / stop all / kill all,
        POST /api/longmove/stop {"exit": true}; Supervisor msg_bba252347100): loot+ stops first as at the service's
        exit (B: the members it sent walking stopped once each), then the move; while the walker is not moving, loot+'s
        own run is stopped so at the next tick (or at a start before it). how (EXIT_HOWS, Supervisor msg_b3ad6ef05219):
        what loot+'s stop line says, "exit" only when the service exits. Without exit the stop is as always (A for
        loot+)."""
        if exit:
            self.exit_req = how
        if self.phase == "moving":
            self.stop_req = why
            return {"ok": True, "phase": "stopping"}
        return {"ok": True, "phase": self.phase}

    def stop(self, why="停止（请求）"):
        """Stop now (the caller holds the lock: the service's exit)."""
        if self.phase != "moving":
            return {"ok": True, "phase": self.phase}
        self._stop(why)
        return {"ok": True, "phase": self.phase}

    # --- the tick ------------------------------------------------------------------------------------------------
    def tick(self):
        self.tick_t = self.deps.clock()
        self._follow_backoff(self.tick_t)
        try:
            self._drain_notify()
            self._outbox_retry(self.tick_t)
        except Exception as x:  # noqa: BLE001  the outbox never stops a move
            self.log("outbox_error", error=f"{type(x).__name__}: {str(x)[:160]}")
        if self.phase != "moving":
            self.stop_req = None
            if self.exit_req:
                self._lp_exit()
            if self._danger_levels() and self.tick_t - (self.danger_seen_t or 0.0) >= 2.0:
                self.danger_seen_t = self.tick_t      # idle: the memory learns every 2 s (a view reads two sources)
                self._learn_danger(self.deps.view(), self.tick_t)
            return
        try:
            self._outbox_beat(self.tick_t)
        except Exception as x:  # noqa: BLE001
            self.log("outbox_error", error=f"{type(x).__name__}: {str(x)[:160]}")
        if self.stop_req:
            why, self.stop_req = self.stop_req, None
            return self._stop(why)
        c = self.cfg
        v = self.deps.view()
        now = self.deps.clock()   # review-small11 low 1: after the view (live.view may wait 1.5 s for /api/party)
        # low 3: one record read unchanged less long than stuck_s (else it looks like a main standing still: a strike)
        if not v or now - float(v.get("ts") or 0) > min(c["snapshot_max_age_s"], c["stuck_s"] - 1.0):
            if self.stale_since is None:
                self.stale_since = now
            if now - self.stale_since > c["stale_max_s"]:
                return self._stop(f"采集或共享信息的数据断了 {c['stale_max_s']:.0f} 秒（模块没在运行？）")
            self.stale_n += 1
            if self.stale_n < STALE_TICKS:
                return              # small-11 C: no order this tick; the walk, its wait, its clocks as they are
            return self._wait("stale", "采集 / 共享信息的数据不新鲜，等待")
        self.stale_since, self.stale_n = None, 0
        self.view_now = v
        self.view_age_s = max(0.0, now - num(v.get("ts"), now))
        self._learn_danger(v, now)
        mem = v.get("members") or {}
        gone = [n for n, m in mem.items() if m.get("life") in GONE]
        if gone:
            return self._stop("、".join(f"{n}（{mem[n].get('life')}）" for n in gone) + " 死了")
        seg = self.segments[self.seg_i]
        riding = seg.get("kind") in ("boat", "link") and self.r is not None
        nxt = self.segments[self.seg_i + 1] if self.seg_i + 1 < len(self.segments) else None
        entering = (seg.get("kind") == "walk" and nxt is not None and nxt.get("kind") in ("boat", "link") and self.w
                    and self.last_mp is not None and self.w.get("target") is not None
                    and d3(self.last_mp, self.w["target"]) <= 30.0)   # about to walk into an entrance
        limit = c["load_max_s"] if riding or entering else c["unread_max_s"]   # a map change shows a loading screen
        unread = [n for n, m in mem.items() if m.get("life") != ALIVE]
        switched = not unread and v.get("main") != self.main and (riding or entering)
        if switched:
            unread = [self.main]                  # module 2 may switch the main while the tank loads: wait it out
        if unread:
            if self.unread_since is None:
                self.unread_since = now
            if now - self.unread_since > limit:
                return self._stop(f"主力从 {self.main} 换成了 {v.get('main')}，{limit:.0f} 秒没换回来" if switched
                                  else f"{'、'.join(unread)} 连续 {limit:.0f} 秒读不到")
            return self._wait("unread", f"等 {self.main} 读图（主力暂时是 {v.get('main')}）" if switched
                              else "这一轮读不到 " + "、".join(unread))
        self.unread_since = None
        if v.get("main") != self.main:
            return self._stop(f"主力从 {self.main} 变成了 {v.get('main')}")
        self.aboard = any(m.get("transport") for m in mem.values())
        mp = pt((mem.get(self.main) or {}).get("pos"))
        if mp is None:
            return self._wait("unread", f"{self.main} 的位置不知道")
        self.last_mp = mp
        self._air_track(mem, mp, now)
        if self.wait and self.wait[0] in ("stale", "unread"):
            back = self.rest_saved
            self._resumed(now, replan=False)
            if back:   # a rest it was in when the data broke goes on (review-mage-mana-20261208 item 6)
                self.wait, self.rest_saved = back, None
                self.log("wait", key=back[0], why=back[1])
        if seg.get("kind") == "fly" and self.f and self.f["stage"] == "air":
            return self._fly(v, mem, mp, seg, now)    # in the air nothing pauses it
        if riding and self.r["stage"] in ("board", "ride", "leave", "clear", "exit"):
            return self._ride(v, mem, mp, seg, now)   # someone may be aboard: nothing pauses it
        why = self._pause_reason(v, mem, seg, now)
        if why:
            key = why[0]
            if key == "grace":
                return self._wait("grace", why[1])
            if self.lt is not None:
                self._loot_end(now, f"interrupted: {key}")
            if self.lp is not None:
                self._lp_end(now, f"longmove pause: {key}")   # loot+ ends sending nothing (3.1 item 2)
            self.post_stop, self.rested, self.loot_due = False, None, False
            self.rest_saved = None   # a fight ends that rest; the one after the fight starts afresh
            self.mage_wait = False   # ... and judges the mage afresh (review-mage-mana-followup suggestion 1: a rest
            #                          cut short or run out left the latch on, the next one waited for a mage at 50 %)
            if not self.wait or self.wait[0] != key:
                self.log("pause", key=key, why=why[1])
                main_hit = (mem.get(self.main) or {}).get("combat") or (mem.get(self.main) or {}).get("attacked")
                if key == "fight" and v.get("travel") not in ("released", "fight") and not main_hit:
                    self._halt_main(mp)
            if key in FIGHT_KEYS:
                self._pause_open(now)
                self._near_check(seg, mp)
            if key == "retreat" and not self.retreat_seen:
                self.retreat_seen = v.get("retreat_why") or "大撤退"
            self.wait, self.calm_since = why, None
            if self.w:
                self.w["hist"] = []
                self._restart_progress()
            return
        if self.wait and self.wait[0] == "grace":
            self.wait = None                      # module 2 called it a hold (or it is over): go on
        if self.wait and self.wait[0] in ("fight", "retreat", "transport", "sheep"):
            if self.calm_since is None:
                self.calm_since = now
                return
            if now - self.calm_since < c["calm_s"]:
                return
            self.log("calm")
            # loot (user 2026-12-07): on a walk segment only (loot review 1: at a pier the boat stage never walks the
            # main back); after the rest when the walk goes on (review 8: the healer has nothing left to heal, no cast
            # bar is cut), before the stop when it hands back
            self.loot_due = (self.wait[0] in FIGHT_KEYS and seg.get("kind") == "walk"
                             and bool((self.req or {}).get("loot", c["loot"])))
            self.loot_retreat = self.wait[0] == "retreat" or bool(self.retreat_seen)
            crowd = []
            if self.near_crowd is not None:           # msg_c80c16075d5c (1): a grind move's fight past its 40 yd
                crowd = self._crowd_at_end(v)
                self.log("near_crowd", left_yd=self.near_crowd, stop=bool(crowd), mobs=crowd[:6] or None,
                         count=len(crowd), crowd_yd=NEAR_CROWD_YD)
                if crowd:
                    self.near_fight, self.near_crowd_stop = self.near_crowd, crowd
                self.near_crowd = None
            if self.near_fight is not None and not crowd and not (self.retreat_seen and not c["resume_after_retreat"]) \
                    and self._near_clear(v, mp):
                self.near_fight = None                # the way on is clear: rest, then walk on (_near_clear)
            if (self.retreat_seen and not c["resume_after_retreat"]) or self.near_fight is not None:
                self.post_stop = True
                if self.loot_due:
                    self.loot_due = False
                    self._loot_begin(mem, mp, now)
            else:
                self.wait, self.rest_since = ("rest", "战斗结束，休息"), now
        if self.wait and self.wait[0] == "rest":
            low = self._low(mem)
            if low and now - self.rest_since < c["rest_max_s"]:
                self.wait = ("rest", "休息：" + "、".join(low))
                return
            h = mem.get(c["healer"]) or {}
            g = mem.get(c["mage"]) or {}
            self.rested = dict(rested_s=round(now - self.rest_since, 1), still_low=low or None,
                               hp={n: m.get("hp_pct") for n, m in mem.items()}, healer_mana=h.get("mana_pct"),
                               mage_mana=g.get("mana_pct"), mage_drinking=bool(g.get("drinking")))
            if self.loot_due:
                self.loot_due = False
                self._loot_begin(mem, mp, now)
        if self.wait and self.wait[0] == "rest_start":
            # before the start: the mage drinks first (msg_91055706efa4 "出发前 ... 也等法师喝水"), rest_max_s at most
            low = self._mage_low(mem)
            if low and now - self.rest_since < c["rest_max_s"]:
                self.wait = ("rest_start", "出发前休息：" + "、".join(low))
                return
            g = mem.get(c["mage"]) or {}
            self._resumed(now, replan=False, rested_s=round(now - self.rest_since, 1), still_low=low or None,
                          mage_mana=g.get("mana_pct"), mage_drinking=bool(g.get("drinking")))
        if self.lt is not None:
            if not self._loot_tick(mem, now):
                return
        if self.lp is not None:
            if not self._lp_tick(now):
                return
        if self.post_stop:
            self.post_stop = False
            if self.retreat_seen and not c["resume_after_retreat"]:
                return self._stop_retreat(now)
            if self.near_fight is not None:
                return self._stop_near(now)
        if self.rested is not None:
            self.log("resume", **self.rested)
            self.rested = None
            self._resumed(now, replan=True)
        if seg.get("kind") == "walk":
            return self._walk(v, mem, mp, seg, now)
        if seg.get("kind") == "fly":
            return self._fly(v, mem, mp, seg, now)
        if self.r is not None:
            return self._ride(v, mem, mp, seg, now)
        return self._stop(f"第 {seg.get('n')} 段是{KIND_ZH.get(seg.get('kind'), seg.get('kind'))}"
                          f"{'（' + str((seg.get('info') or {}).get('type')) + '）' if seg.get('kind') == 'link' else ''}，"
                          f"长途移动不会做：{seg.get('how') or ''}。手动完成这一段后，从新位置再出发")

    # --- pieces --------------------------------------------------------------------------------------------------
    def _pause_reason(self, v, mem, seg, now):
        """-> (key, text) of the pause this tick, or None: the fight / retreat / transport / grace ones (_fight_reason),
        else a live sheep (_sheep_reason, G2)."""
        why = self._fight_reason(v, mem, seg, now)
        return why if why is not None else self._sheep_reason(now)

    def _sheep_reason(self, now):
        """G2 (Supervisor msg_b282b61c5973): a live sheep in the guards' marks (deps.sheep, judged by SheepWatch) ->
        ("sheep", text): while one is left the party does not move on (the tank opens on it: tank.py sheep_only); a
        read that fails, nothing known: ("sheep", text) for SheepWatch's READ_TRIES reads at most, then None (it goes
        on; one sheep_read line when a failure streak starts, one when it gives up). No deps.sheep (an old caller, the
        tests' fakes): None, as before."""
        read = getattr(self.deps, "sheep", None)
        if read is None:
            return None
        got = self.sheep_watch.check(now, read)
        if got["error"] and got["fails"] == 1:
            self.log("sheep_read", how="failed", error=got["error"], known=len(got["sheep"]))
        if got["gave_up"]:
            self.log("sheep_read", how="gave_up", fails=got["fails"], error=got["error"])
        if got["sheep"]:
            left = max(got["sheep"].values()) - now
            return ("sheep", f"还有 {len(got['sheep'])} 只被变羊的怪没杀（变羊最多还剩 {left:.0f} 秒）：等它被杀了再走")
        if got["unknown"]:
            return ("sheep", f"读不到变羊标记（第 {got['fails']}/{self.sheep_watch.tries} 次）：先等一下")
        return None

    def _fight_reason(self, v, mem, seg, now):
        if v.get("retreat"):
            return ("retreat", "队伍在大撤退")
        up = [n for n, m in mem.items() if m.get("flying") or m.get("transport")]
        if up and not (self.r is not None and seg.get("kind") in ("boat", "link")):
            return ("transport", "、".join(up) + " 在飞行 / 交通工具上")
        hit = [n for n, m in mem.items() if m.get("combat") or m.get("attacked")]
        if seg.get("kind") == "fly" and hit:
            return ("fight", "、".join(hit) + " 在战斗：战斗中不能坐飞行点，打完再飞")
        travel = v.get("travel")
        if travel in ("released", "fight"):
            return ("fight", f"队伍在战斗（{travel}）")
        if not hit or travel == "hold":
            self.hit_since = None
            return None
        if travel == "travelling":
            # module 2 reads the same round a second later: no orders for hold_grace_s while it decides (stopping
            # the main would itself end a hold: the main stands -> released -> fight)
            if self.hit_since is None:
                self.hit_since = now
            if now - self.hit_since < self.cfg["hold_grace_s"]:
                return ("grace", "有人被打，等 module 2 判断是不是赶路不还手")
        return ("fight", "、".join(hit) + " 在战斗")

    def _resumed(self, now, replan, **extra):
        """Back from a wait / pause: the paused time does not count for the straggler and gathering timers. extra: more
        fields for the resume event (the pre-start rest's)."""
        if replan or (self.lt is None and self.lp is None):
            self._pause_close(now)    # a stale / unread wait inside the loot stage keeps the fight time open
        gap = bool(self.wait and self.wait[0] in GAP_KEYS)
        if self.wait:
            self.log("resume", key=self.wait[0], **extra)
        self.wait, self.far_since, self.hit_since = None, None, None
        if self.f and self.f.get("stage") == "gather":
            self.f["t0"], self.f["sent"] = now, {}
        if self.r and self.r.get("stage") in ("enter", "station", "dock"):
            self.r["t0"], self.r["sent"] = now, {}
        if self.w:
            self.w["hist"] = []
            gap_t = self.w.pop("gap_t", None)
            if gap and not replan and gap_t is not None:
                self.w["gap_s"] = self.w.get("gap_s", 0.0) + max(0.0, now - gap_t)   # small-11 B
            else:
                self._restart_progress()
            self.w["start_wait"] = None     # D': the start's wait for a companion starts again too (as far_since)
            # the water wait starts again too (review-breath-w1-w5-20261209 item 4: a fight / rest while someone was
            # short of air counted for water_max_s; as the straggler's far_since above). Not water_air: it says this
            # dive of the main is counted (and sent it back to its last point with air); cleared here, one stale
            # round, one unread member or a short fight during the main's first water wait counted the same dive
            # again and stopped the move as "这段路线在水下" (review-breath-w1-w5-followup-20261209 low 1). It goes
            # when nobody is short of air any more (_walk)
            self.w["water_since"] = None
            if replan:
                self.w["path"] = None          # it moved during the fight: plan the walk again from here
                self.w["rebase"] = True        # ... and that plan is what the next strike compares with

    def _low(self, mem):
        c = self.cfg
        low = [f"{n} 血 {m.get('hp_pct')}%" for n, m in mem.items()
               if isinstance(m.get("hp_pct"), (int, float)) and m["hp_pct"] < c["rest_hp_pct"]]
        h = mem.get(c["healer"]) or {}
        if isinstance(h.get("mana_pct"), (int, float)) and h["mana_pct"] < c["rest_mana_pct"]:
            low.append(f"{c['healer']} 蓝 {h['mana_pct']}%")
        return low + self._mage_low(mem)

    def _mage_low(self, mem):
        """The mage drinks (its drink aura) or is below rest_mage_mana_pct out of combat: its guard drinks / conjures
        there until full (decide/trees/mage.py; Supervisor 2026-12-08 msg_91055706efa4 "longmove 出发前和打完架以后，也等
        法师喝水"). Once a rest waits for it (mage_wait), it waits until rest_mage_full_pct: between two drinks there is
        always a round with no aura and the mana above 40 % (review-mage-mana-20261208 item 1: the move left then and the
        mage drank alone 30 yd behind). The latch is cleared when a pause begins (fight, retreat, transport) and at each
        start, so a rest cut short or run out does not carry it into the next (review-mage-mana-followup suggestion 1).
        -> the reasons, [] when it need not be waited for (mage_wait cleared)."""
        c = self.cfg
        m = mem.get(c["mage"]) or {}
        pct = m.get("mana_pct")
        why = None
        if m.get("life") != ALIVE or m.get("combat") or m.get("attacked"):
            why = None
        elif m.get("drinking"):
            why = f"{c['mage']} 在喝水"
        elif isinstance(pct, (int, float)) and pct < c["rest_mage_mana_pct"]:
            why = f"{c['mage']} 蓝 {pct}%"
        elif self.mage_wait and isinstance(pct, (int, float)) and pct < c["rest_mage_full_pct"]:
            why = f"{c['mage']} 喝水中（蓝 {pct}%，等到 {c['rest_mage_full_pct']}%）"
        self.mage_wait = why is not None
        return [why] if why else []

    # --- loot after a fight (user 2026-12-07 "注意，打完怪，要loot") -------------------------------------------------
    def _loot_begin(self, mem, mp, now):
        """A fight / retreat pause is calm: the main's look -> the party's corpses to loot (loot_corpses), nearest
        first, as the loot stage. Nothing to loot: no stage (the walk goes on this tick, as before).
        loot+ delegation (docs/design-loot-plus-20261209.md 3.1 item 2; looter.delegating(): longmove_delegate on and
        loot+'s loot live): looter.start_run("longmove", ...) first; accepted: the walker waits for that run (_lp_tick,
        wait key loot) and looks at nothing itself; refused: it loots as always, its loot_scan line with
        lootplus_refused. Not delegating: exactly as before (start_run is not called). Refused, its own loot picks by
        loot+'s rule (loot_corpses' pick, Supervisor msg_32f5906e5ee8 B); when lootplus.bags / config / plan did not
        import (LP_RULES_ERROR, review-small5-small6-followup-20261210 low 3) by the rule of before (the owner, else the
        nearest member), the first such loot_scan line saying so (lootplus_rules)."""
        c = self.cfg
        enemy_yd = c["loot_enemy_retreat_yd"] if self.loot_retreat else c["loot_enemy_yd"]
        refused = None
        if self._lp_delegating():
            try:
                r = self.looter.start_run("longmove", loot_yd=c["loot_yd"], enemy_yd=enemy_yd, max_s=c["loot_max_s"])
            except Exception as e:  # noqa: BLE001  loot+'s trouble never stops the move: the walker loots
                r = {"accepted": False, "why": f"error: {type(e).__name__}"}
            if not isinstance(r, dict):
                r = {"accepted": False, "why": f"error: {type(r).__name__} answer"}   # host review item 7
            if r.get("accepted"):
                self.lp = {"run": r.get("run"), "t0": now}
                self.wait = ("loot", "loot+ 拾取中")
                self.log("loot_scan", lootplus_run=r.get("run"), enemy_yd=enemy_yd)
                return
            refused = r.get("why") or "?"
        extra = {"lootplus_refused": refused} if refused else {}
        if refused and lp_plan is None and not self.lp_rules_said:
            self.lp_rules_said = True
            extra["lootplus_rules"] = f"loot+ 的拾取规则读不到（{LP_RULES_ERROR}），自己捡按原来的规则：归属的人，没有归属就最近的人"
        try:
            ans = self._call(self.main, "look", kinds=["creature"])
        except Exception as e:  # noqa: BLE001  no loot this time, the walk goes on
            self.log("loot_scan", error=str(e)[:160], **extra)
            return
        pick = self._lp_pick(mem) if refused and lp_plan is not None else None
        todo, skipped = loot_corpses(ans, mem, mp, c, self.bag_full, enemy_yd=enemy_yd, done_ids=self.looted_ids,
                                     main=self.main, pick=pick)
        if todo or skipped or refused:
            self.log("loot_scan", corpses=[f"{t['name']} ({t['who']}, {t['yd']} yd)" for t in todo],
                     skipped=skipped or None, enemy_yd=enemy_yd, **extra)
        if todo:
            self.lt = {"t0": now, "queue": todo, "cur": None, "done": 0, "failed": 0}
            if pick is not None:              # loot+'s rule: the scan's bag read, what this stage's loots took
                self.lt.update(pick=pick, free0=loot_free(mem, pick), took={})
            self.wait = ("loot", f"战后拾取：{len(todo)} 具")

    def _lp_delegating(self):
        try:
            return self.looter is not None and bool(self.looter.delegating())
        except Exception:  # noqa: BLE001
            return False

    def _lp_pick(self, mem):
        """loot_corpses' pick when loot+ declined the handed loot step (Supervisor msg_32f5906e5ee8 B): loot+'s own
        config (the hosted Looter's cfg; not readable: its defaults) -> the loot method where the main is
        (lootplus.config.loot_method), min_free, escort_yd, bags_max_age_s."""
        c = getattr(self.looter, "cfg", None) if self.looter is not None else None
        c = c if isinstance(c, dict) else dict(lp_config.DEFAULTS)
        out = {k: c.get(k, lp_config.DEFAULTS[k]) for k in ("min_free", "escort_yd", "bags_max_age_s")}
        try:
            out["method"] = lp_config.loot_method(c, ((mem or {}).get(self.main) or {}).get("map"))[0]
        except Exception:  # noqa: BLE001  a bad config: no method known, the owners as before
            out["method"] = None
        return out

    def _lp_items(self):
        """The hosted loot+'s item cache (data/lootplus/items.json as it keeps it), for the loot line's quality; no
        game call, no file read here. {} when none."""
        items = getattr(self.looter, "items", None) if self.looter is not None else None
        return items if isinstance(items, dict) else {}

    def _lp_tick(self, now):
        """Waiting for the loot+ run the loot step was handed to: its end (run_done: done / off / error / ...), or
        loot_max_s + 5 s of the walker's own clock (loot+ stuck: it is told to stop, sending nothing). -> True when
        the wait is over (the walk goes on: rest / stop / walk as after its own loot stage)."""
        lp = self.lp
        try:
            done = self.looter.run_done(lp["run"])
        except Exception:  # noqa: BLE001
            done = {"how": "error", "summary": None}
        if done is not None and not isinstance(done, dict):
            done = {"how": "error", "summary": None}          # host review item 7: not loot+'s answer
        if done is None and now - lp["t0"] < self.cfg["loot_max_s"] + 5.0:
            self.wait = ("loot", "loot+ 拾取中")
            return False
        if done is None:
            self._lp_stop("longmove wait over")
            done = {"how": "wait_over", "summary": None}
        self.lp = None
        self.log("loot_done", how=f"lootplus: {done.get('how')}", lootplus_run=lp["run"],
                 summary=done.get("summary"), took_s=round(now - lp["t0"], 1), looted=self._lp_looted(done))
        if self.wait and self.wait[0] == "loot":
            self.wait = None
        return True

    def _lp_looted(self, done):
        """The corpses loot+ looted in the handed-over run (run_done's "looted" ids) count as this move's looted ones
        (state / brief; host review item 9), and the walker's own loot of a later fight skips them. -> how many."""
        ids = (done or {}).get("looted") if isinstance(done, dict) else None
        ids = {str(i) for i in ids if isinstance(i, (str, int)) and not isinstance(i, bool)} \
            if isinstance(ids, (list, tuple, set)) else set()
        self.looted_ids |= ids
        self.looted = len(self.looted_ids)
        return len(ids)

    def _lp_stop(self, why):
        """loot+ ends its run sending nothing (3.3 A); never raises."""
        if self.looter is None:
            return
        try:
            self.looter.stop(why)
        except Exception:  # noqa: BLE001
            pass

    def _lp_exit(self):
        """The console's quit / stop all / kill all (request_stop(exit=True, how)): loot+ stops as at the service's
        exit, before the walker's own stop (shutdown's order: B, each member loot+ sent walking stopped once, 1 s in
        all; never the main), its stop line's how the request's; never raises."""
        how, self.exit_req = self.exit_req or "exit", None
        if self.looter is None:
            return
        try:
            self.looter.stop(how, halt=True)
        except Exception:  # noqa: BLE001
            pass

    def _lp_end(self, now, why):
        """The walker pauses / stops / aborts while it waits for loot+: loot+ ends sending nothing; the walker's own
        halt of the main is as always (the pause branch, _stop)."""
        lp, self.lp = self.lp, None
        self._lp_stop(why)
        try:
            done = self.looter.run_done(lp["run"])     # its result once it ended: what it looted counts too
        except Exception:  # noqa: BLE001
            done = None
        self.log("loot_done", how=why, lootplus_run=lp["run"], took_s=round(now - lp["t0"], 1),
                 looted=self._lp_looted(done))
        if self.wait and self.wait[0] == "loot":
            self.wait = None

    def _loot_tick(self, mem, now):
        """One tick of the loot stage (at most one order per character, one loot call): the looter (and the main
        when the looter is a guard-follower, follow_skip: its guard keeps it within 5 yd of the main) walks to the
        corpse, loots it within loot_reach_yd, the next one after loot_corpse_s at most; all within loot_max_s.
        Someone hit while module 2 holds fire (a hold does not pause the move): the stage ends, the walk goes on
        (loot review 3: walking between corpses kept the hold going). -> True when the stage is over."""
        lt, c = self.lt, self.cfg
        hit = [n for n, m in mem.items() if m.get("combat") or m.get("attacked")]
        if hit:
            self._loot_end(now, "attacked: " + "、".join(hit))
            return True
        if now - lt["t0"] >= c["loot_max_s"]:
            self._loot_end(now, f"loot_max_s {c['loot_max_s']:.0f} s")
            return True
        cur = lt["cur"]
        while cur is None and lt["queue"]:
            cur = lt["queue"].pop(0)
            if cur["who"] in self.bag_full:
                self._loot_log(cur, ok=False, error="bag_full", bag_full=True)
                cur = None
            elif not self._loot_room(cur, mem):
                cur = None
        if cur is None:
            self._loot_end(now, "done")
            return True
        if lt["cur"] is not cur:
            cur["t0"], cur["sent"], lt["cur"] = now, None, cur
        who, m = cur["who"], mem.get(cur["who"]) or {}
        self.wait = ("loot", f"战后拾取：{who} 拾取 {cur['name']}（还剩 {len(lt['queue'])} 具）")
        wp = pt(m.get("pos"))
        if m.get("life") != ALIVE or wp is None:
            self._loot_log(cur, ok=False, error=f"{who} 读不到或不在了")
        elif d3(wp, cur["pos"]) <= c["loot_reach_yd"]:
            if self._held(who):
                return False                       # the backoff: loot once the looter's spacing allows it
            self._loot_one(cur)
        elif now - cur["t0"] >= c["loot_corpse_s"]:
            self._loot_log(cur, ok=False, error=f"{c['loot_corpse_s']:.0f} 秒没走到", left_yd=round(d3(wp, cur["pos"]), 1))
        else:
            pair = [who] + ([self.main] if who != self.main and who in c["follow_skip"] else [])
            if (cur["sent"] is None or now - cur["sent"] >= c["resend_s"]) and not self._held_of(pair):
                x, y, z = (round(v, 2) for v in cur["pos"])   # (the backoff: both on a later tick, together)
                for n in pair:
                    try:
                        self._call(n, "move_to", x=x, y=y, z=z)
                    except Exception:  # noqa: BLE001  logged in _call; the corpse times out
                        pass
                cur["sent"] = now
            return False
        lt["cur"] = None
        return False

    def _loot_room(self, cur, mem):
        """Before the looter of a corpse loot_pick gave walks to it (loot+'s rule, review-small5-small6-followup-
        20261210 low 2; as loot+'s _room): his free slots now = the scan's bag read - what this stage's loots gave him
        (lt["took"]: one slot per item of each reply, loot_took); enough (min_free; the main by his usable ones, free
        - 4), or not known: he goes. Short: loot_pick again on that count for everyone (the scan's read, not a newer
        one, so nothing counts twice): another one loots it, the loot line's why "Owentank 包满，换人：选 …"; nobody:
        the corpse is skipped, error "Owentank 包满：…". An owner's corpse (no why), or no pick: as before. -> True
        when somebody goes."""
        lt = self.lt
        pick = lt.get("pick")
        if pick is None or cur.get("why") is None:
            return True
        took = lt["took"]
        free = {n: f - took.get(n, 0) if f is not None else None for n, f in lt["free0"].items()}
        who, need = cur["who"], loot_pick_cfg(pick)["min_free"]
        u = lp_plan.usable_free(who, self.main, free.get(who))
        if u is None or u >= need:
            return True
        held = {n: f"扫描时读到 {lt['free0'][n]} 格，这次已拾 {k} 件" for n, k in took.items()
                if k and lt["free0"].get(n) is not None}
        mp = pt(((mem or {}).get(self.main) or {}).get("pos"))
        new, why = loot_pick(mem, cur["pos"], mp, self.main, self.bag_full, pick, free=free, held=held)
        if new is None:
            self._loot_log(cur, ok=False, error=f"{who} 包满：{why}")
            return False
        cur["who"], cur["why"] = new, f"{who} 包满，换人：{why}"
        return True

    def _loot_one(self, cur):
        try:
            ans = self._call(cur["who"], "loot", target=cur["id"])
        except Exception as e:  # noqa: BLE001  one corpse failed: the next one
            return self._loot_log(cur, ok=False, error=str(e)[:160])
        finally:
            self._loot_seen(cur["id"])
        if self.lt is not None and "took" in self.lt:   # loot+'s rule: what this loot gave him (_loot_room)
            self.lt["took"][cur["who"]] = self.lt["took"].get(cur["who"], 0) + loot_took(ans)
        r = loot_result(ans)
        if r.get("bag_full"):
            self.bag_full.add(cur["who"])     # its bags are full: skip its corpses for this move, destroy nothing
        self.looted_ids.add(cur["id"])
        self.looted = len(self.looted_ids)
        self._loot_log(cur, ok=True, quality=loot_quality(ans, self._lp_items()), **r)

    def _loot_seen(self, cid):
        """Each loot this walker sends (answered or not): its corpse id and the time (recent_loots)."""
        now = self.deps.clock()
        self.loot_seen = {k: t for k, t in self.loot_seen.items() if now - t <= LOOT_SEEN_KEEP_S}
        self.loot_seen[str(cid)] = now

    def recent_loots(self, within_s=10.0):
        """Supervisor msg_37f4bd51eda8 item 2: the corpses this walker sent a loot for within within_s -> {id: seconds
        ago} (its own clock); loot+ leaves them out of its plan (the 1a run 1 at 13:25:23.06 planned the corpse the
        walker had looted at 13:25:22.23)."""
        now = self.deps.clock()
        return {k: round(now - t, 2) for k, t in self.loot_seen.items() if now - t <= within_s}

    def _loot_log(self, cur, ok, **kw):
        """One loot line: the corpse, its level when the look gave one, who and why him (loot_pick; an owner's corpse
        has none), ok, and what the answer says (Supervisor msg_32f5906e5ee8 B: level and quality as loot+'s
        corpse line)."""
        if self.lt is not None:
            self.lt["done" if ok else "failed"] += 1
        known = {k: cur[k] for k in ("level", "why") if cur.get(k) is not None}
        self.log("loot", corpse=cur["name"], id=cur["id"], who=cur["who"], ok=ok, **known,
                 **{k: v for k, v in kw.items() if v not in (None, [], "", False)})

    def _loot_end(self, now, how, halt=False):
        """End the stage (one loot_done). halt: the move ends: a looter other than the main still walking to its
        corpse is stopped where it stands (the main is halted by the stop; loot review 9). That stop goes at once
        while the collector backs off (deps.call_now, msg_9760a9a6f6b4: "拾取结束时停下拾取人也豁免 3 秒限制（和停下主力
        一样，停止类命令都立刻发）")."""
        lt = self.lt
        self.lt = None
        if lt is None:
            return
        cur = lt["cur"]
        if halt and cur and cur.get("sent") is not None and cur["who"] != self.main:
            try:
                p = pt((((self.deps.view() or {}).get("members") or {}).get(cur["who"]) or {}).get("pos"))
                if p is not None:
                    self._call(cur["who"], "move_to", now=True, x=round(p[0], 2), y=round(p[1], 2), z=round(p[2], 2))
            except Exception:  # noqa: BLE001  logged in _call
                pass
        left = len(lt["queue"]) + (1 if cur else 0)
        self.log("loot_done", how=how, looted=lt["done"], failed=lt["failed"], left=left or None,
                 took_s=round(now - lt["t0"], 1), looted_this_move=self.looted)
        if self.wait and self.wait[0] == "loot":
            self.wait = None

    def _wait(self, key, text):
        if key in ("stale", "unread") and self.wait and self.wait[0] in ("rest", "rest_start"):
            self.rest_saved = self.wait    # one round without data does not end a rest (review-mage-mana item 6)
        if not self.wait or self.wait[0] != key:
            self.log("wait", key=key, why=text)
        self.wait = (key, text)
        if self.w:
            self.w["hist"] = []        # standing while it waits is no sign of being stuck
            if key in GAP_KEYS:
                self.w.setdefault("gap_t", self.deps.clock())   # small-11 B: the no-progress clock pauses
            else:
                self._restart_progress()

    def _restart_progress(self):
        """The no-progress clock (w["prog"], noprog_s) starts again at the next walking tick: every wait, pause, plan
        and the held step's stand. Not a data gap (small-11 B, GAP_KEYS): _wait notes when it began, _resumed adds its
        seconds to w["gap_s"], and the next walking tick moves the clock on by them, so the seconds before the gap
        still count (22:11-22:14 Silverpine: 31 stale waits restarted it, the longest stretch without one was 15.8 s,
        and the swing went on for 218 s)."""
        if self.w:
            self.w["prog"] = None
            self.w.pop("gap_t", None)
            self.w.pop("gap_s", None)

    def _call(self, member, tool, patient=False, now=False, **args):
        """patient (only where one failure stops the whole move): deps.call_patient, which sends a call the server
        refused as busy again after short pauses (live.BUSY_WAITS_S); every other call is sent once. now (the stops:
        the halt of the main, Supervisor msg_931eb11493bf; the stop of a looter when the move ends while it walks to
        its corpse, msg_9760a9a6f6b4 "停止类命令都立刻发"): deps.call_now, not held by the collector's backoff pace.
        These two are every stop the walker sends: it sends no stop_follow / stop_attack / cancel (a follower stops
        with the main it follows). A ride's leave_transport goes at once too (Supervisor msg_52ca00475b5e: "下船时机错过
        就会坐回去，代价大，调用很少"): the leave on the far side and the leave of one on deck too early."""
        try:
            if patient and hasattr(self.deps, "call_patient"):
                return self.deps.call_patient(member, tool, on_busy=self._busy_note, cancelled=self._cancelled, **args)
            if now and hasattr(self.deps, "call_now"):
                return self.deps.call_now(member, tool, **args)
            return self.deps.call(member, tool, **args)
        except Exception as e:  # noqa: BLE001
            self.log("call_failed", member=member, tool=tool, args=args, error=str(e)[:200])
            raise

    def _cancelled(self):
        """A patient call's pauses end: a stop is asked for (the console's quit asks first) or the service exits."""
        return bool(self.stop_req or self.closing)

    def _follow_backoff(self, now):
        """The collector's backoff this tick (deps.backoff, live.backoff_of; Supervisor msg_c559a8784f0f: one backoff
        state, the long move follows it instead of its own judgement) -> self.bo: the backoff while it is on, else None
        (also when no fresh record says anything: the collector stopped, the pacing is as always). One log line when
        following it starts {"event": "backoff", "backoff": "start", ...} or ends {"backoff": "end", "how": "ended" /
        "stale", ...}, at most one every BACKOFF_LOG_S: a change in between is logged once that time is up, if it
        still holds then, and counted (flips: the changes with no line of their own)."""
        b = None
        if hasattr(self.deps, "backoff"):
            try:
                b = self.deps.backoff()
            except Exception:  # noqa: BLE001  no backoff known: the pacing is as always
                b = None
        on = bool(isinstance(b, dict) and b.get("on"))
        self.bo = b if on else None
        lg = self.bo_log
        if on != lg["seen"]:
            lg.update(seen=on, chg_t=now, flips=lg["flips"] + 1)
        if on == lg["on"] or (lg["t"] is not None and now - lg["t"] < BACKOFF_LOG_S):
            return
        flips, at = lg["flips"] - 1, lg.get("chg_t", now)
        lg.update(on=on, t=now, flips=0)
        extra = {"flips": flips} if flips > 0 else {}
        if now - at >= 1.0:
            extra["late_s"] = round(now - at, 1)     # the change itself came this long before its (rate-limited) line
        if on:
            lg["t_on"] = at
            self.log("backoff", backoff="start", why=b.get("why"), since=utc_text(b.get("since")),
                     pace_s=b.get("pace_s"), poll_s=b.get("poll_s"), configured_s=b.get("configured_s"),
                     phase=self.phase, **extra)
        else:
            self.log("backoff", backoff="end", how="stale" if (b or {}).get("stale") else "ended",
                     after_s=round(at - lg["t_on"], 1) if lg["t_on"] is not None else None, phase=self.phase,
                     **extra)

    def _held(self, member):
        """The collector backs off and this member's last game call went out less than pace_s ago (deps.pace_wait):
        the calls that can as well go on a later tick wait for one (the main's step and path_plan, follow, the
        flight's two rounds, the rides' moves and boards, loot), so a tick never waits and each round of
        orders goes out together on a fresh view. The stops (the halt of the main, the stop of a looter when the move
        ends) and a ride's leave_transport go at once (deps.call_now: Supervisor msg_931eb11493bf, msg_9760a9a6f6b4,
        msg_52ca00475b5e); the rest (the loot scan, a
        plan request with route's path_plan checks for it, a stuck re-plan) wait in deps (live.Live._enter, outside the member's lock)."""
        if self.bo is None or not hasattr(self.deps, "pace_wait"):
            return False
        try:
            return self.deps.pace_wait(member) > 0
        except Exception:  # noqa: BLE001
            return False

    def _held_of(self, members):
        return [n for n in members if self._held(n)]

    def _held_text(self, what, held, left):
        """A ride's wait while some to board are held for the backoff (all board in one tick, on a fresh view: the
        car's time left is checked again then; too little by then and the party waits for the next one)."""
        return (f"等{what}：后端退避中，{'、'.join(held)} 离上一次调用不到 {num((self.bo or {}).get('pace_s'), 3.0):g} 秒，"
                f"下一轮再一起上" + (f"（{left:.0f} 秒后开）" if isinstance(left, (int, float)) else ""))

    def _busy_note(self, **kw):
        """Before each pause of a patient call: logged (call_busy, in the events) and counted (busy_retries)."""
        if self._cancelled():
            return False
        self.busy_retries += 1
        self.log("call_busy", **kw)
        return True

    def _halt_main(self, mp=None, air_from=None, floor=False):
        """Stop the main where it stands (a new move_to supersedes the current one); the last known position when
        there is no fresh one. air_from: the main short of air stands there and mp is its last point with air (W5): it
        goes back there (the halt line says so); floor: ... mp is its x, y on the W6a floor (the halt line says floor).
        Any other halt under a W6a floor (a fight pause, a straggler, stop_short, a stop, abort) is at the main's x, y
        on that floor while its status says it swims (review-breath-w6a-20261209 item 5): not under water."""
        try:
            v = self.view_now
            if mp is None:
                v = self.deps.view() or {}
                mp = pt(((v.get("members") or {}).get(self.main) or {}).get("pos")) or self.last_mp
            if mp is not None and air_from is None:
                swimming = (((v or {}).get("members") or {}).get(self.main) or {}).get("swimming")
                up = self._at_floor(mp, self.w, swimming=bool(swimming))
                if up is not mp:
                    mp, air_from, floor = up, mp, True
            if mp is not None and self.main:
                self._call(self.main, "move_to", now=True, x=round(mp[0], 2), y=round(mp[1], 2), z=round(mp[2], 2))
                self.log("halt", at=r1(mp), **({"floor" if floor else "air": True, "frm": r1(air_from),
                                                "yd": round(d3(mp, air_from), 1)} if air_from is not None else {}))
        except Exception:  # noqa: BLE001  logged in _call
            pass

    def _stop(self, why, split=False, halt_at=None, air_from=None, floor=False):
        """halt_at: the main stops there instead of where it stands (W5: its last point with air, from air_from; floor:
        its x, y on the W6a floor)."""
        if self.exit_req:
            self._lp_exit()             # the console's quit: loot+'s B stop first, then the main (msg_bba252347100)
        on_board = bool(self.r and (self.r["boarded"] - self.r["left"]))
        if not (self.f and self.f.get("stage") == "air") and not self.aboard and not on_board and self.r is None:
            self._halt_main(halt_at, air_from=air_from if halt_at else None, floor=bool(halt_at) and floor)   # a ride
            #                                       (maps change, decks) is never
            #                                       halted: move_to is refused aboard
        self.split = split
        self._end("stopped", why)

    def _end(self, phase, why):
        if self.lt is not None:
            self._loot_end(self.deps.clock(), f"the move {phase}", halt=True)
        if self.lp is not None:
            self._lp_end(self.deps.clock(), "longmove stop")
        if phase == "arrived" and self.end_trap:
            why = f"{why}；注意：{self.end_trap['why']}"   # the end's way back failed (_end_probe)
        self.phase, self.why, self.wait, self.stop_req = phase, why, None, None
        self.log("end" if phase == "arrived" else "stop", why=why, segment=self.seg_i + 1, split=self.split or None,
                 after_s=round(self.deps.clock() - (self.t0 or self.deps.clock()), 1),
                 plan_s=(self.plan or {}).get("total_s"), eta_s=self.eta_s,
                 **({"near_target": self.near_target} if self.near_target else {}),
                 **({"retreated": self.retreated} if self.retreated else {}),
                 **({"end_trap": self.end_trap} if self.end_trap else {}),
                 **({"danger": self.danger_hit} if self.danger_hit and phase == "stopped" else {}))
        self._notify(phase)

    # --- notify (a start's Orca message when the move ends) ---------------------------------------------------------
    # Every notify is kept in the outbox (deps.load_outbox / save_outbox: data/longmove/notify_outbox.json) until it is
    # sent (user 2026-12-07: "如果longmove过程中异常，不就丢失了唤醒消息吗，所以异常要处理呀"): "armed" while its move
    # runs (with the move's last state, outbox_beat_s), "pending" once the move ended (subject and body ready),
    # "failed" after a failed send, "gave_up" when no retry can help. A sent entry is removed. Failures by kind
    # (deps.notify answers kind): "error" (Orca down ...): again after notify_retry_s, 2x, 4x ..., notify_tries in all;
    # "timeout" (it may have arrived): once more, marked [重发]; "gone" (the terminal does not exist): never again to
    # it, forwarded to orca_cc instead (gave_up without one). Each notice carries its number (#nid) so a receiver can
    # tell a repeat. The next start of the service (recover_outbox, also `python -m longmove outbox`) sends what a
    # crash or a kill left: an armed entry as "the service ended abnormally, the move is broken off", a pending one
    # again and a failed / gave_up one once more ([补发]). An entry whose last sign of life (armed: its last beat,
    # else its end) is older than notify_outbox_max_s is dropped (logged), never one being sent.
    def _notify_text(self, phase):
        """-> (subject, body): phase, why, where the main stands (and how far from `to`), time vs eta, seq, the brief
        state as one JSON line."""
        n, to = self.req.get("notify") or {}, self.req.get("to")
        subject = f"{n.get('subject_prefix') or ''}longmove {phase}: {to}"
        b = brief_of(self.state())
        b.pop("notify", None)          # this message is the notify
        where, mp, m = "unknown", self.last_mp, None
        try:
            mm = (((self.deps.view() or {}).get("members") or {}).get(self.main) or {})
            m, mp = mm.get("map"), pt(mm.get("pos")) or mp
        except Exception:  # noqa: BLE001  the text goes out anyway
            pass
        if mp:
            where = f"{m if m is not None else '?'}:{mp[0]:.1f},{mp[1]:.1f},{mp[2]:.1f}"
            tgt = point_of(to)
            if tgt and (m is None or tgt[0] == m):
                where += f" ({d3(mp, tgt[1]):.0f} yd from the destination)"
        flags = [f"{k} {json.dumps(b[k], ensure_ascii=False)}" for k in ("split", "near_target", "retreated")
                 if k in b]
        lines = [subject, f"phase {phase}: {self.why}", f"main {self.main} at {where}",
                 f"took {b.get('after_s')} s, eta {self.eta_s} s"] + flags + [
                 f"seq {self.seq}; state: {self._state_url()}", "brief " + json.dumps(b, ensure_ascii=False)]
        return subject, "\n".join(lines)

    def _state_url(self):
        return f"GET http://127.0.0.1:{int(self.cfg.get('port', 8772))}/api/longmove?brief=1"

    def _outbox_save(self):
        """The outbox to its file (the caller holds outbox_lock). A failed write is kept in outbox_error (the next
        tick logs it once, the state shows it); the in-memory outbox still sends."""
        if not hasattr(self.deps, "save_outbox"):
            return
        if self.outbox_no_write:
            return
        try:
            self.deps.save_outbox([{k: v for k, v in e.items() if k != "sending"} for e in self.outbox])
            self.outbox_error = None
        except Exception as x:  # noqa: BLE001
            self.outbox_error = f"{type(x).__name__}: {str(x)[:160]}"

    def _new_entry(self, notify, now, **kw):
        nid = hashlib.sha1(f"{now:.3f}-{id(self)}-{len(self.outbox)}".encode()).hexdigest()[:6]
        return dict({"id": f"{now:.2f}", "nid": nid, "move_t0": self.t0, "notify": dict(notify),
                     "to": (self.req or {}).get("to"), "main": self.main, "created": now, "last_t": now, "tries": 0,
                     "sent": {}}, **kw)

    def _outbox_arm(self, notify, now):
        with self.outbox_lock:
            self.outbox.append(self._new_entry(notify, now, state="armed"))
            self._outbox_save()

    def _outbox_beat(self, now):
        """A running move with a notify: its last state into the outbox entry, every outbox_beat_s (what a crash
        notice can say)."""
        if not (self.req or {}).get("notify") or now - (self.beat_t or 0.0) < self.cfg.get("outbox_beat_s", 15.0):
            return
        self.beat_t = now
        b = brief_of(self.state())
        b.pop("notify", None)
        if self.last_mp:
            b["main_at"] = r1(self.last_mp)
        with self.outbox_lock:
            e = next((x for x in self.outbox if x.get("move_t0") == self.t0 and x.get("state") == "armed"), None)
            if e is not None:
                e["last_t"], e["last"] = now, b
                self._outbox_save()

    def _notify(self, phase):
        """The move ended (arrived / stopped, split, a death, no_path, a service exit, a tick that failed: every
        hand-back) and its start asked for notify: its outbox entry gets the message (pending) and a thread sends it
        (_send_entry; the tick never waits for it)."""
        n = (self.req or {}).get("notify")
        if not n or not hasattr(self.deps, "notify"):
            return
        try:
            subject, body = self._notify_text(phase)
        except Exception as x:  # noqa: BLE001
            subject, body = f"{n.get('subject_prefix') or ''}longmove {phase}: {self.req.get('to')}", \
                f"phase {phase}: {self.why} (text: {type(x).__name__})"
        now = self.deps.clock()
        with self.outbox_lock:
            e = next((x for x in self.outbox if x.get("move_t0") == self.t0 and x.get("state") == "armed"), None)
            if e is None:
                e = self._new_entry(n, now)
                self.outbox.append(e)
            e.update(state="pending", subject=subject, body=body, phase=phase, ended=now)
            self._outbox_save()
        self.notified = {"to": n["to"], "state": "pending", "phase": phase, "nid": e.get("nid")}
        self._send_entry(e)

    def _send_entry(self, e, marker=None):
        """Send one outbox entry from a daemon thread (an orca call that hangs never keeps the service from exiting):
        a reply to reply_to (it wakes that message's sender), else (or when the reply fails) a handoff to `to` (a
        status never wakes), forwarded to orca_cc once the target is known not to exist; cc: a copy to orca_cc or
        the handle given. What went out (or was given up) is remembered: a retry sends only the rest. The result
        is put in the entry (sent: removed; else failed with a retry time, or gave_up) and logged by the next tick.
        marker: "[重发] " / "[补发] " before the subject of a repeat."""
        n = dict(e.get("notify") or {})
        fwd = self.cfg.get("orca_cc")
        cc = fwd if n.get("cc") is True else n.get("cc") or None
        subject0, body0 = str(e.get("subject") or ""), str(e.get("body") or "")
        done = dict(e.get("sent") or {})
        nid, tries = e.get("nid") or "?", int(num(e.get("tries"), 0))
        subject = f"{marker or ''}{subject0}"
        lines = body0.split("\n")
        note = f"notice #{nid}" + (f"（第 {tries + 1} 次发送，同一个 # 号只算一次）" if tries or marker else "")
        body = "\n".join([f"{marker or ''}{lines[0]}", note] + lines[1:])
        e["sending"] = True

        def send(how, target, **kw):
            s, b = subject, body
            if how == "forward":
                s = f"[转发：{n['to']} 不存在] {subject}"
                b = f"通知对象 {n['to']} 在 Orca 里不存在（已关闭或 handle 写错），这条长途移动的结束通知转给你：\n{body}"
            try:
                r = dict(self.deps.notify(target if how != "reply" else n["to"], s, b, **kw) or {})
            except Exception as x:  # noqa: BLE001  a failed send never touches the move; the next step still runs
                r = {"ok": False, "error": f"{type(x).__name__}: {str(x)[:160]}"}
            if not r.get("ok") and not r.get("kind"):
                r["kind"] = "gone" if gone_target(r.get("error")) else "error"
            return dict(r, how=how, to=target)

        def run():
            out = []
            if not done.get("main"):
                if n.get("reply_to") and not done.get("gone"):
                    out.append(send("reply", n["reply_to"], reply_to=n["reply_to"]))
                if not done.get("gone") and not any(r.get("ok") for r in out):
                    r = send("handoff", n["to"])
                    out.append(r)
                    if r.get("kind") == "gone":
                        done["gone"] = True
                if done.get("gone") and not any(r.get("ok") for r in out):
                    if fwd and fwd != n["to"]:
                        r = send("forward", fwd)
                        out.append(r)
                        if r.get("ok"):
                            done["forwarded"] = True
                    else:
                        done["main_given_up"] = "通知对象不存在，也没有可转给的 orca_cc"
                if any(r.get("ok") for r in out if r.get("how") != "cc"):
                    done["main"] = True
            if cc and not done.get("cc") and not (done.get("forwarded") and cc == fwd):
                r = send("cc", cc)
                out.append(r)
                if r.get("ok"):
                    done["cc"] = True
                elif r.get("kind") == "gone":
                    done["cc"], done["cc_given_up"] = True, "cc 的终端不存在"
            if done.get("forwarded") and cc == fwd:
                done["cc"] = True
            main_ok, cc_ok = bool(done.get("main")), not cc or bool(done.get("cc"))
            fails = [r for r in out if not r.get("ok")]
            now = self.deps.clock()
            with self.outbox_lock:
                e["sent"], e["sending"] = done, False
                if (main_ok or done.get("main_given_up")) and cc_ok:
                    if e in self.outbox:
                        self.outbox.remove(e)
                    e["state"] = "sent" if main_ok else "gave_up"
                    if not main_ok:
                        e["error"] = done["main_given_up"]
                else:
                    e["tries"] = tries + 1
                    e["error"] = "; ".join(str(r.get("error")) for r in fails)[:300]
                    timeouts = int(num(e.get("timeouts"), 0)) + (1 if any(r.get("kind") == "timeout" for r in fails)
                                                                  else 0)
                    e["timeouts"] = timeouts
                    if done.get("main_given_up") or e["tries"] >= int(self.cfg.get("notify_tries", 6)) \
                            or timeouts >= 2:
                        e["state"] = "gave_up"   # a second timeout: it may well have arrived; no third copy
                        e["final"] = timeouts >= 2   # ... not even after a restart
                    else:
                        e["state"] = "failed"
                        e["next_t"] = now + min(900.0, float(self.cfg.get("notify_retry_s", 60.0)) * 2 ** tries)
                        e["marker"] = "[重发] " if timeouts else None   # an earlier copy may have arrived
                self._outbox_save()
                state = e["state"]
            self.notify_inbox.append((e.get("move_t0"), out, state, e.get("tries"), e.get("nid")))
        th = threading.Thread(target=run, name="longmove-notify", daemon=True)
        self.notify_threads.append(th)
        th.start()

    def _age(self, e, now):
        """How long since the entry's last sign of life: an armed one's last beat, else its end (else its start)."""
        ref = e.get("last_t") if e.get("state") == "armed" else (e.get("ended") or e.get("last_t") or e.get("created"))
        return now - num(ref, now)

    def _outbox_retry(self, now):
        """Failed entries whose time has come are sent again; stale ones (not being sent) leave."""
        if now - (self.retry_t or 0.0) < 5.0:
            return
        self.retry_t = now
        todo, dropped = [], []
        with self.outbox_lock:
            for e in list(self.outbox):
                if e.get("sending") or e.get("state") == "armed":
                    continue
                if self._age(e, now) > self.cfg.get("notify_outbox_max_s", 7200.0):
                    self.outbox.remove(e)
                    dropped.append(e)
                elif e.get("state") == "failed" and now >= num(e.get("next_t"), 0.0):
                    todo.append(e)
            if dropped:
                self._outbox_save()
        for e in dropped:
            self.log("notify_dropped", to=e.get("to"), nid=e.get("nid"), state=e.get("state"), tries=e.get("tries"),
                     age_s=round(self._age(e, now)))
        for e in todo:
            self.log("notify_retry", to=e.get("to"), nid=e.get("nid"), tries=e.get("tries"))
            self._send_entry(e, marker=e.get("marker"))

    def recover_outbox(self):
        """The service starts: what the last run left in the outbox goes out now. An armed entry means that run
        ended while its move was running (a crash, a kill, a reboot): it becomes a "stopped" notice that says so,
        with the move's last state. A pending one (never confirmed) is sent again; a failed / gave_up one gets one
        more try. All marked [补发]. Stale ones are dropped, bad ones were set aside at load. -> the entries sent."""
        now, c = self.deps.clock(), self.cfg
        todo, dropped, changed = [], [], False
        for x in self.outbox_bad:
            self.log("outbox_bad", entry=str(x)[:200])
        self.outbox_bad = []
        if self.outbox_bad_raw and hasattr(self.deps, "save_outbox_bad"):
            try:
                self.deps.save_outbox_bad(self.outbox_bad_raw)    # kept whole, not only in the log line
            except Exception:  # noqa: BLE001
                pass
        self.outbox_bad_raw = []
        with self.outbox_lock:
            for e in list(self.outbox):
                try:
                    if self._age(e, now) > c.get("notify_outbox_max_s", 7200.0):
                        self.outbox.remove(e)
                        dropped.append(e)
                        changed = True
                        continue
                    n = e.get("notify") or {}
                    if e.get("state") == "armed":
                        age = self._age(e, now)
                        subject = f"{n.get('subject_prefix') or ''}longmove stopped: {e.get('to')}"
                        body = "\n".join([
                            subject,
                            "phase stopped: 长途移动进程异常结束（崩溃、被强制结束或电脑重启），这一趟中断了，没有正常停下或到达。"
                            "主力停在中断时的位置附近；请先看角色和状态，再决定是否重新出发",
                            f"last heartbeat {utc_text(e.get('last_t'))} ({age:.0f} s before this notice), "
                            f"started {utc_text(e.get('created'))}, main {e.get('main')}",
                            "last " + json.dumps(e.get("last") or {}, ensure_ascii=False),
                            f"state: {self._state_url()}"])
                        e.update(state="pending", subject=subject, body=body, phase="stopped", ended=now,
                                 recovered=True, marker=None)
                    elif e.get("state") in ("pending", "failed", "gave_up"):
                        if e.get("final"):
                            continue              # given up after two timeouts: it most likely arrived
                        if e.get("state") != "pending":
                            e["tries"] = max(0, int(c.get("notify_tries", 6)) - 1)   # one more try
                        e["state"], e["marker"] = "pending", "[补发] "
                    else:
                        continue
                    e["sending"] = False
                    todo.append(e)
                    changed = True
                except Exception as x:  # noqa: BLE001  one bad entry never blocks the others or the service
                    self.outbox.remove(e)
                    self.outbox_bad.append(f"{e!r:.160} ({type(x).__name__})")
                    changed = True
            if changed:
                self._outbox_save()
        for x in self.outbox_bad:
            self.log("outbox_bad", entry=x)
        self.outbox_bad = []
        for e in dropped:
            self.log("notify_dropped", to=e.get("to"), nid=e.get("nid"), state=e.get("state"), tries=e.get("tries"))
        for e in todo:
            self.log("notify_recover", to=e.get("to"), nid=e.get("nid"), was="armed" if e.get("recovered") else
                     "unsent", subject=e.get("subject"))
            self._send_entry(e, marker=e.get("marker"))
        return todo

    def _drain_notify(self):
        """Log the sender threads' results (on the tick's thread: events and seq stay single-writer)."""
        if self.outbox_error and self.outbox_error != self.outbox_error_logged:
            self.log("outbox_save_failed", error=self.outbox_error)
        self.outbox_error_logged = self.outbox_error
        while self.notify_inbox:
            t0, out, state, tries, nid = self.notify_inbox.pop(0)
            for r in out:
                self.log("notify" if r.get("ok") else "notify_failed", how=r.get("how"), to=r.get("to"), nid=nid,
                         message_id=r.get("message_id"), kind=r.get("kind"), error=r.get("error"))
            if state == "gave_up":
                self.log("notify_gave_up", nid=nid, tries=tries)
            main = [r for r in out if r.get("how") != "cc"]
            ok = next((r for r in main if r.get("ok")), None)
            if t0 == self.t0 and self.notified is not None and state != "stall":
                if ok or main:
                    self.notified.update(state="sent" if ok else state, how=(ok or {}).get("how"),
                                         message_id=(ok or {}).get("message_id") or self.notified.get("message_id"),
                                         error=None if ok else "; ".join(str(r.get("error")) for r in main)[:300])
                ccs = [r for r in out if r.get("how") == "cc"]
                if ccs:
                    self.notified["cc"] = "sent" if ccs[0].get("ok") else "failed"
                if tries and state not in ("sent",):
                    self.notified["tries"] = tries
        self.notify_threads = [t for t in self.notify_threads if t.is_alive()]

    def flush_notify(self, timeout=None):
        """The service's exit: wait (bounded: default 3 orca calls x notify_timeout_s + 5 s) for the sender threads,
        then log their results. What is still not sent stays in the outbox for the next start."""
        if timeout is None:
            timeout = 3 * float(self.cfg.get("notify_timeout_s") or 10.0) + 5.0
        end = self.deps.clock() + timeout
        for t in list(self.notify_threads):
            t.join(max(0.0, end - self.deps.clock()))
        self._drain_notify()

    def abort(self, why):
        """A stop that itself failed (the service's tick handler): the main (and a looter) are halted if they can
        be, the move ends here anyway and its notify goes out."""
        now = self.deps.clock()
        try:
            on_board = bool(self.r and (self.r["boarded"] - self.r["left"]))
            if not (self.f and self.f.get("stage") == "air") and not self.aboard and not on_board and self.r is None:
                self._halt_main()               # as _stop: never in the air or aboard (never raises itself)
        except Exception:  # noqa: BLE001
            pass
        try:
            if self.lt is not None:
                self._loot_end(now, "aborted", halt=True)
        except Exception:  # noqa: BLE001
            pass
        try:
            if self.lp is not None:
                self._lp_end(now, "longmove stop")
        except Exception:  # noqa: BLE001
            pass
        self.lt = self.lp = None
        self.phase, self.why, self.wait, self.stop_req = "stopped", why, None, None
        try:
            self.log("stop", why=why, aborted=True)
        except Exception:  # noqa: BLE001
            pass
        self._notify("stopped")

    def notify_target_ok(self, handle):
        """Before a start with notify (the HTTP side): True / False (Orca says the terminal does not exist) / None
        (could not tell, or no check: the start goes on)."""
        try:
            return self.deps.check_terminal(handle) if hasattr(self.deps, "check_terminal") else None
        except Exception:  # noqa: BLE001
            return None

    def check_stall(self, now):
        """The service's watchdog (another thread, no lock): a move whose tick has not finished for tick_stall_s
        (3x while it plans again: route's path_plan checks take seconds each) gets one "stalled" notice to its
        notify target (forwarded to orca_cc when that terminal is gone; one more try after notify_retry_s when
        it fails; the move is not stopped: its tick holds the lock). The result is logged by the next tick.
        -> True when a notice was started."""
        n = (self.req or {}).get("notify")
        limit = self.cfg.get("tick_stall_s", 120.0) * (3 if self.busy else 1)
        if self.phase != "moving" or not n or self.tick_t is None or self.stall_for == self.t0 \
                or now - self.tick_t < limit or not hasattr(self.deps, "notify"):
            return False
        self.stall_for, t0, stalled = self.t0, self.t0, now - self.tick_t
        stall_t = self.tick_t
        subject = f"{n.get('subject_prefix') or ''}longmove stalled: {(self.req or {}).get('to')}"
        body = "\n".join([subject, f"长途移动 {stalled:.0f} 秒没有完成一轮（{self.busy or '一次游戏调用'}）："
                                    "这一趟还没结束，也没有停下。请看状态；需要时 POST /api/longmove/stop",
                           f"state: {self._state_url()}"])
        fwd = self.cfg.get("orca_cc")

        def one(to, s, b):
            try:
                r = dict(self.deps.notify(to, s, b) or {})
            except Exception as x:  # noqa: BLE001
                r = {"ok": False, "error": str(x)[:160]}
            if not r.get("ok") and not r.get("kind"):
                r["kind"] = "gone" if gone_target(r.get("error")) else "error"
            return r

        def run():
            out = []
            for attempt in (0, 1):
                r = dict(one(n["to"], subject, body), how="stall", to=n["to"])
                out.append(r)
                if r.get("kind") == "gone" and fwd and fwd != n["to"]:
                    out.append(dict(one(fwd, f"[转发：{n['to']} 不存在] {subject}", body), how="stall_forward", to=fwd))
                if out[-1].get("ok") or r.get("kind") in ("gone", "timeout") or attempt:
                    break                     # a timeout may have arrived: no second copy
                time.sleep(float(self.cfg.get("notify_retry_s", 60.0)))
                if self.t0 != t0 or self.phase != "moving" or (self.tick_t or 0.0) > stall_t:
                    out.append({"ok": True, "how": "stall_skipped", "to": n["to"],
                                "error": "the move went on or ended before the retry"})
                    break                     # recovered (or over): the notice would be wrong now
            self.notify_inbox.append((t0, out, "stall", None, None))
        threading.Thread(target=run, name="longmove-stall", daemon=True).start()
        return True

    def _begin_segment(self):
        self.seg_t0 = self.deps.clock()
        self.pause_t0, self.seg_paused = None, 0.0
        if self.seg_i >= len(self.segments):
            short = (self.w or {}).get("short")
            return self._end("arrived", "到达目的地" if short is None else
                             f"到达目的地附近：离终点 {short} 码停下（stop_short_yd {self._short_yd_req():g}）")
        seg = self.segments[self.seg_i]
        prev_w = self.w
        self.w = self.f = self.r = None
        self.wait, self.far_since = None, None
        if seg.get("kind") == "link" and (seg.get("info") or {}).get("type") in TELEPORT_TYPES:
            self.r = {"kind": "teleport", "stage": "enter", "t0": self.deps.clock(), "sent": {}, "boarded": set(),
                      "left": set()}          # nobody boards anything: the ride fields _stop and state read stay empty
        if seg.get("kind") == "link" and (seg.get("info") or {}).get("type") == "tram":
            self.r = {"kind": "tram", "stage": "enter", "t0": self.deps.clock(), "sent": {}, "car": None,
                      "origin": None, "boarded": set(), "left": set(), "t_board": None, "off_since": None,
                      "off_ticks": 0, "arrived_at": None}
        elif seg.get("kind") == "boat":
            sw = (prev_w or {}).get("ship_wait") or {}
            land = list(sw["at"]) if sw.get("at") is not None else self._wait_point(seg, prev_w)
            self.r = {"kind": "boat", "stage": "dock", "t0": self.deps.clock(), "sent": {}, "car": None,
                      "origin": None, "boarded": set(), "left": set(), "t_board": None, "off_since": None,
                      "off_ticks": 0, "arrived_at": None, "land": land, "flags": {},
                      "early_left": {}, "early": [], "left_t": {},
                      # small-3 item 1: how the wait point came (route: the walk ended there; old: _wait_point after a
                      # walk that did not, as before), the walk's last dry checkpoint, whether the main's spot there
                      # was checked for water (a zeppelin: never), whom the ship docked around (_carried)
                      "land_how": "route" if sw.get("at") is not None else "old" if land is not None else None,
                      "dry": (prev_w or {}).get("dry_pt"), "land_checked": not self._ship_seg(seg), "carried": {},
                      "docked_t": {},
                      # fix round item 2: the walk's route there and its rest from the wait point to the pier point
                      # (_ship_wait_cut), for the walk back from a dry checkpoint (_dry_walk)
                      "walk_path": [list(q) for q in ((prev_w or {}).get("path") or (prev_w or {}).get("last_path")
                                                      or [])],
                      "pier_rest": sw.get("rest_yd")}
        if seg.get("kind") == "walk":
            chk = seg.get("check") or {}
            target = pt(chk.get("actual_end")) if chk.get("state") == "verified" else None
            target = target or pt((seg.get("to") or {}).get("pos"))
            self.w = {"target": target, "tol": self._tol(seg), "path": None, "i": 0, "final": False, "partial": None,
                      "sent": None, "sent_t": None, "sent_pos": None, "strikes": 0, "strike_at": None, "hist": [],
                      "map": None, "zone": None,   # where the main walks it (the fight time sample)
                      # D': the start (_start_on): where the main stood at the segment's first tick, the seconds it
                      # walked since (waits / pauses left out), its last walking tick, over (from the beginning for a
                      # walk that goes on from a walk: _start_due); the start wait's since
                      "start_at": None, "start_used_s": 0.0, "start_tick": None, "start_done": not self._start_due(),
                      "start_wait": None}
        elif seg.get("kind") == "fly":
            self.f = {"stage": "find", "fm": None, "t0": None, "sent": {}, "flew_t": None, "air": set()}
        self.log("segment", **seg_brief(seg, self.seg_i))

    def _tol(self, seg):
        nxt = self.segments[self.seg_i + 1] if self.seg_i + 1 < len(self.segments) else None
        if nxt and nxt.get("kind") == "fly":
            return 10.0     # route's flight tolerance: near the flight master is enough
        if nxt and nxt.get("kind") == "boat":
            return 40.0     # route's dock tolerance: the jetty
        if nxt and nxt.get("kind") == "link":
            return 15.0     # a tram entrance: just outside its area trigger (radius 10), the ride walks in
        return 5.0

    def _eta(self):
        """eta_s = walk_eta_s (the walks' yards at route's run speed x walk_factor) + fight_eta_s (their yards x the
        fight seconds a yard learnt on their map) + the flights / rides as planned (module docstring)."""
        f = self.cfg["walk_factor"]
        walk = fight = other = 0.0
        rates = {}
        self.seg_eta, self.seg_cost = [], []
        for x in self.segments:
            s = float(x.get("seconds") or 0)
            if x.get("kind") != "walk":
                other += s
                self.seg_eta.append(round(s))
                self.seg_cost.append(None)
                continue
            yd = float(x.get("yd") or 0)
            w_s = (yd / RUN_YD_S if yd else s) * f          # route's seconds carry the real-walk cost (walk_cost)
            walk += w_s
            m = (x.get("to") or {}).get("map")
            m = self.start_map if m is None else m
            if m not in rates:
                rates[m] = self._fight_rate(m)
            f_s = yd * rates[m]["s_per_100yd"] / 100.0
            fight += f_s
            self.seg_eta.append(round(w_s + f_s))
            self.seg_cost.append(f / RUN_YD_S + rates[m]["s_per_100yd"] / 100.0)
        self.walk_eta_s, self.fight_eta_s = round(walk), round(fight)
        self.fight_rate = list(rates.values()) or None
        self.eta_s = self.walk_eta_s + self.fight_eta_s + round(other)
        return self.eta_s

    def _next(self):
        seg = self.segments[self.seg_i]
        now = self.deps.clock()
        self._pause_close(now)
        after = round(now - self.seg_t0, 1) if self.seg_t0 is not None else None
        self.log("segment_done", n=self.seg_i + 1, kind=seg.get("kind"), planned_s=seg.get("seconds"),
                 after_s=after, paused_s=round(self.seg_paused, 1))
        if seg.get("kind") == "walk" and self.w and isinstance(seg.get("yd"), (int, float)) and seg["yd"] > 0:
            m = self.w.get("map")
            m = (seg.get("to") or {}).get("map") if m is None else m
            self._learn_fights({"t": round(now), "map": self.start_map if m is None else m,
                                "zone": self.w.get("zone"), "yd": seg["yd"], "planned_s": seg.get("seconds"),
                                "after_s": after, "paused_s": round(self.seg_paused, 1)})
        self.seg_i += 1
        self._begin_segment()

    def _back_point(self, w):
        """The route's point end_check_yd before its end (along the path, walking back from the end), at least half
        of that from the end in a straight line; None when the path is shorter."""
        path, want = w.get("last_path") or w.get("path") or [], self.cfg["end_check_yd"]
        if not want or len(path) < 2:
            return None
        end, along = path[-1], 0.0
        for k in range(len(path) - 1, 0, -1):
            along += d3(path[k], path[k - 1])
            if along >= want and d3(path[k - 1], end) >= want / 2:
                return list(path[k - 1])
        return None

    def _end_ground(self, seg, t, end):
        """wow commander 2026-12-13 msg_c978cdb08615: a walk to a point the plan worked out itself (a detour point:
        its "to" key Z, its check unknown; never an end the executor gave) whose complete path_plan ends less than
        END_GROUND_D2 across from it but arrive_dz or more above / below: its z was a guess (18:59 STV, the end asked at
        z 0, the detour point (-12675.8, -227.9) at z 10.2, the ground there 37.9). The walk's target takes the plan's
        end (the ground) and one end_ground line says so. -> True when it did."""
        to, chk = seg.get("to") if isinstance(seg.get("to"), dict) else {}, seg.get("check") or {}
        if (end is None or t is None or to.get("key") != "Z" or not isinstance(chk, dict)
                or chk.get("state") not in ("unknown", "connected")   # connected: checked at plan time (msg_c45577553b67)
                or d2(end, t) >= END_GROUND_D2 or abs(end[2] - t[2]) < self.cfg["arrive_dz"]):
            return False
        self.log("end_ground", segment=seg.get("n"), name=to.get("name"), was=r1(t), to=r1(end),
                 dz=round(end[2] - t[2], 1), across_yd=round(d2(end, t), 1))
        self.w["target"] = list(end)
        return True

    def _end_level(self, seg, mp, t, end):
        """wow commander msg_81c854748ec7 (log only, nothing decided on it): the asked end t at least END_LEVEL_DZ above
        / below the walk's start (the segment's from point, else where the main stands) or path_plan's actual_end, and
        within END_LEVEL_D2 of it across: one end_level line a move per end and reference, and a plan warning. ->
        the lines' dicts (tests)."""
        out = []
        fr = seg.get("from") if isinstance(seg.get("from"), dict) else {}
        start = pt(fr.get("pos")) or (list(mp) if mp else None)
        for ref, q in (("start", start), ("actual_end", end)):
            if q is None or t is None or len(t) < 3 or d2(q, t) >= END_LEVEL_D2 or abs(t[2] - q[2]) < END_LEVEL_DZ:
                continue
            key = (ref, *(round(x) for x in t))
            if key in self.end_level_said:
                continue
            self.end_level_said.add(key)
            dz = t[2] - q[2]
            name = (fr.get("name") or "起点") if ref == "start" else "path_plan 给的终点"
            text = (f"终点 z {t[2]:.0f} 比{name}（z {q[2]:.0f}）{'高' if dz > 0 else '低'} {abs(dz):.0f} 码，水平只差 "
                    f"{d2(q, t):.0f} 码：可能是另一层，确认 z")
            rec = {"segment": seg.get("n"), "ref": ref, "ref_pos": r1(q), "end": r1(t), "dz": round(dz, 1),
                   "across_yd": round(d2(q, t), 1), "why": text}
            self.log("end_level", **rec)
            out.append(rec)
            if self.plan is not None:
                ws = self.plan.setdefault("warnings", [])
                if text not in ws:
                    ws.append(text)
        return out

    def _end_high(self, w):
        """A final route whose last end_check_yd rise / fall more than end_rise_yd (the end on another level: a floor
        up, a ledge, a roof; wow commander msg_8a9fe2021053, 02:46 Ironforge: 501.3 -> 513.7 in the last 25 yd): one
        end_high line and a warning in the state. -> the rise (yd) or None."""
        b = self._back_point(w)
        if b is None or not w.get("path"):
            return None
        rise = w["path"][-1][2] - b[2]
        if abs(rise) <= self.cfg["end_rise_yd"]:
            return None
        text = (f"终点比路线 {self.cfg['end_check_yd']:g} 码前{'高' if rise > 0 else '低'} {abs(rise):.0f} 码（z {b[2]:.0f} → "
                f"{w['path'][-1][2]:.0f}）：终点可能在楼上 / 台子上 / 另一层，确认 z 是对的")
        end_key = tuple(round(x) for x in w["path"][-1])
        if end_key in self.end_high_said:
            return rise                               # once a move per end (a detour plans the last segment again)
        self.end_high_said.add(end_key)
        self.log("end_high", rise_yd=round(rise, 1), at=r1(b), end=r1(w["path"][-1]), why=text)
        if self.plan is not None:
            ws = self.plan.setdefault("warnings", [])
            if text not in ws:
                ws.append(text)
        return rise

    def _end_probe(self, mp, w):
        """At the move's end (its last walk arrived): a path_plan from the main back to the route's point
        end_check_yd before the end (_back_point). Complete and there: nothing more; else the end line and the state
        say the main may stand in a pocket it cannot walk out of (self.end_trap; 02:46 Ironforge: the next walk from
        that end got no_path). One call, not patient; none while the collector backs off (self.bo). A failed call
        says nothing (no line). -> the trap dict or None."""
        b = self._back_point(w)
        if b is None or self.bo is not None or self._held(self.main):
            return None                             # nor while the collector backs off: no call more then
        try:
            r = self._call(self.main, "path_plan", x=b[0], y=b[1], z=b[2])   # once (not patient: a check only)
        except Exception:  # noqa: BLE001  logged in _call; the move ends as it would
            return None
        st = (r or {}).get("status") if isinstance(r, dict) else None
        end = pt((r or {}).get("actual_end")) if isinstance(r, dict) else None
        ok = st == "complete" and (end is None or d3(end, b) <= 5.0)
        self.log("end_probe", ok=ok, status=st, to=r1(b), at=r1(self._real(mp)), actual_end=r1(end))
        if ok:
            return None
        self.end_trap = {"to": r1(b), "status": st, "at": r1(self._real(mp)), "actual_end": r1(end),
                         "why": f"从终点回不到路线 {self.cfg['end_check_yd']:g} 码前的点 {r1(b)}（path_plan 回答 {st}）："
                                f"主力可能站在走不出去的死角里"}
        return self.end_trap

    def _hand_over(self, mem, mp, w, nxt):
        """A walk segment followed by another walk (a detour's point, the next leg) ends _lead yd from its end, while
        the main still walks there: the next one's path_plan (about 0.8 s) and first step go out before it stands
        (wow commander 2026-12-13 msg_f84fd153e78b: "段与段之间不要停顿"; before, 1.2 s from segment_done to the next
        step, the main standing at the end). Only with a complete plan to that end, on its last leg, within arrive_dz
        of the end's height; not before a flight, a ship or a tram (their tolerances, _tol), nor at the move's end. The
        next walk plans afresh from where the main is: the no-go zones, the danger and the water checks judge its
        path as any."""
        if not nxt or nxt.get("kind") != "walk" or not self.cfg["step_lead_yd"] or not w.get("final") \
                or not w.get("path") or w["i"] < len(w["path"]) - 2:
            return False
        t = w["target"]
        return d3(mp, t) <= self._lead(mem) and abs(mp[2] - t[2]) <= self.cfg["arrive_dz"]

    def _arrived(self, mp, w):
        t = w["target"]
        if d3(mp, t) <= w["tol"]:
            return True
        short = self._short_yd()
        if short and d3(mp, t) <= short:
            w["short"] = round(d3(mp, t))
            return True
        done = w["path"] is not None and w["final"] and w["i"] >= len(w["path"]) - 1
        return done and d2(mp, t) <= min(w["tol"], 5.0) and abs(mp[2] - t[2]) <= self.cfg["arrive_dz"]

    def _follow(self, mem, mp, now):
        c = self.cfg
        mid = (mem.get(self.main) or {}).get("id")
        main_ok = self._air(mem.get(self.main) or {}) == "ok"
        far = []
        for n, m in mem.items():
            p = pt(m.get("pos"))
            if n == self.main or p is None:
                continue
            d = d3(p, mp)
            # not one short of air under water (W5): its guard stops the server follow and surfaces (decide/trees/
            # breath.py W1), a follow from here would pull it back down. One that was and is not out of the water with
            # the bar gone or full yet (self.surfaced, review-breath-w1-w5-20261209 item 2): no follow either, it would
            # lead him back to where he was held; he walks to where the main stands (a real point) while the main
            # breathes, as the guard's b_follow does then: again whenever the main is AIR_WALK_YD from where he was
            # sent or after AIR_WALK_S, not every follow_every_s (review-breath-w1-w5-followup-20261209 low 3)
            # the healer / the mage (follow_skip: their guards follow the main) only beyond gather_guarded_yd (wow
            # commander 2026-12-13 msg_919519359d8a): within it their guards' own follow, and its walk once that follow
            # stalls (decide follow_stalled), keep up; a gather move_to every few seconds hid the stall from the guard
            # (600 yd: 113 s, the main stopped 15 times, the guard's walk never came; without: 98 s, none)
            gather_yd = max(c["group_yd"], c["gather_guarded_yd"]) if n in c["follow_skip"] else c["group_yd"]
            if d > c["group_yd"] and main_ok and self._air(m) != "short" and n not in self.surfaced:
                # gathering (wow commander 2026-12-12): out of a follow's reach (out of sight: "no such target here")
                # he walks to where the main stands, the healer / the mage too (their guards' follow fails as well)
                if d > gather_yd and now - self.gather_t.get(n, -1e9) >= c["follow_every_s"] and not self._held(n):
                    first = n not in self.gather_t
                    self.gather_t[n] = now
                    try:
                        self._call(n, "move_to", x=round(mp[0], 2), y=round(mp[1], 2), z=round(mp[2], 2))
                        if first:
                            self.log("gather", member=n, to=r1(mp), yd=round(d))
                    except Exception:  # noqa: BLE001  logged; next time again
                        pass
            elif d > c["follow_yd"] and mid and n not in c["follow_skip"] and self._air(m) != "short":
                if n not in self.surfaced:
                    if now - self.follow_t.get(n, -1e9) >= c["follow_every_s"] and not self._held(n):
                        self.follow_t[n] = now
                        try:
                            self._call(n, "follow", target=str(mid))
                        except Exception:  # noqa: BLE001  logged; next time again
                            pass
                elif main_ok and self._air_walk_due(n, mp, now) and not self._held(n):
                    self.air_walk_t[n] = {"t": now, "to": list(mp)}
                    try:
                        self._call(n, "move_to", x=round(mp[0], 2), y=round(mp[1], 2), z=round(mp[2], 2))
                        self.log("air_walk", member=n, to=r1(mp), yd=round(d, 1))
                    except Exception:  # noqa: BLE001  logged; next time again
                        pass
            if d > c["group_yd"]:
                far.append((n, d, p))
            elif n in self.gather_t:
                del self.gather_t[n]                   # with the main again: the next gather is logged anew
        return far

    def _air_walk_due(self, n, mp, now):
        """A just-surfaced member's walk to the main (air_walk) goes out again: none sent yet, the main is more than
        AIR_WALK_YD from where the last one went, or AIR_WALK_S passed (review-breath-w1-w5-followup-20261209 low 3)."""
        last = self.air_walk_t.get(n)
        return last is None or now - last["t"] >= AIR_WALK_S or d3(last["to"], mp) > AIR_WALK_YD

    # --- a member waits ashore for the main to leave the water (review-small4-20261210 medium 2) -------------------
    def _shore_waits(self):
        """The members whose guard says it waits for the main to leave the water (deps.shore_waits: the shore_wait of
        each guard's last decision record, live.Live.shore_waits) -> {member: wait}; {} when not known."""
        if not hasattr(self.deps, "shore_waits"):
            return {}
        try:
            got = self.deps.shore_waits()
        except Exception:  # noqa: BLE001  not known: the straggler wait as before
            return {}
        return got if isinstance(got, dict) else {}

    def _shore_back(self, mm, mp, now, far):
        """review-small4-20261210 medium 2 (Supervisor msg_ce1b1a40d89b, decision b): a member farther than group_yd
        from a main that swims (at a walk segment's start, D': farther than start_group_yd, the start's own radius:
        _start_hold hands him here before its wait; Supervisor msg_f15b3db74045 (1), review-merge-s34-20261210), whose
        guard says it waits ashore for the main to leave the water (small-4 B: the
        guard's own word, the shore_wait of its decision record, _shore_waits; not a guess from positions: a member
        whose guard does not run, or who stands for another reason, is none) gets no straggler wait (the main halted in
        the water while he waits for it to leave: 40 s, then "掉队", the same again after a restart). The main walks
        back to where that member stands (a real point, on dry ground), sent again every SHORE_BACK_RESEND_S; there (or
        after straggle_max_s) the move stops and hands back, and the place (where the main went into the water, its
        dives, where it turned back) goes into the water memory: a later start there is refused. Only a follow_skip
        member's word counts (the healer, the mage: their guards keep them out of the water while longmove sends them
        nothing); Owenlight / Owenblade get longmove's own follow back to the main once they breathe, so a wait of theirs
        would stop a trip that arrives (review-small4-followup-20261210 medium 1; their guards no longer publish one
        either). Never for a main aboard a transport (its transport flag; one swimming aboard is under a deck), and a
        main aboard is not "there" (Supervisor msg_314d55adc34e / msg_3cd1b82ea22a: a ship's deck, docked or sailing,
        is no dry land; review-small4-followup2-20261210 merge item 4). -> True when it took this tick."""
        c, w = self.cfg, self.w
        sb = w.get("shore_back")
        if sb is None:
            if not far or mm.get("swimming") is not True or mm.get("transport"):
                return False
            waits = {n: x for n, x in self._shore_waits().items() if n in c["follow_skip"]}
            ashore = [(n, d, p) for n, d, p in far if (waits.get(n) or {}).get("ashore") is True]
            if not ashore:
                return False
            n, d, p = max(ashore, key=lambda x: x[1])
            others = sorted(m for m, x in waits.items() if m not in (n, self.main) and (x or {}).get("ashore") is True)
            sb = w["shore_back"] = {"to": n, "who": [n] + others,
                                    "at": [round(float(v), 2) for v in p], "t": now, "sent_t": None,
                                    "turn": [round(float(v), 2) for v in mp], "map": mm.get("map")}
            self.far_since = None
            self.log("shore_back", to=n, who=sb["who"], at=r1(p), yd=round(d, 1), main_at=r1(mp))
        to, n = sb["at"], sb["to"]
        there = not mm.get("transport") and (d2(mp, to) <= SHORE_BACK_THERE_YD
                                             or (d3(mp, to) <= c["reach_yd"] and mm.get("swimming") is False))
        if there or now - sb["t"] > c["straggle_max_s"]:
            self._shore_stop(mm, mp, now, sb, there)
            return True
        if (sb["sent_t"] is None or now - sb["sent_t"] >= SHORE_BACK_RESEND_S) and not self._held(self.main):
            sb["sent_t"] = now
            try:
                self._call(self.main, "move_to", x=to[0], y=to[1], z=to[2])
            except Exception:  # noqa: BLE001  logged in _call; sent again in SHORE_BACK_RESEND_S
                pass
        self._wait("shore_back", f"主力回到 {n} 旁边：{'、'.join(sb['who'])} 在岸上等主力出水（离主力 {d3(mp, to):.0f} 码）")
        return True

    def _shore_stop(self, mm, mp, now, sb, there):
        """_shore_back's end: the water memory gets the place (the main's last dry point before the water, self.main_dry
        on this map, never a deck's: _air_track keeps none while the main is aboard; its dive points of this walk,
        where it turned back), then the stop (the Supervisor's text, the place's id and how to forget it); the main's
        halt goes to the member's point."""
        n, who = sb["to"], "、".join(sb["who"])
        mp_map = sb.get("map")
        dry = self.main_dry if self.main_dry and self.main_dry.get("map") == mp_map else None
        pts = ([list(dry["pos"])] if dry else []) + list((self.w.get("dive") or {}).get("pts") or []) + [sb["turn"]]
        why = (f"{who} 在岸上等主力出水，这段是水路（这个队伍不游泳过河），主力回到 {n} 旁边，交回执行者" if there else
               f"{who} 在岸上等主力出水，这段是水路（这个队伍不游泳过河），主力往 {n} 那里走了 "
               f"{now - sb['t']:.0f} 秒还没到（离他 {d3(mp, sb['at']):.0f} 码），交回执行者")
        place = self._water_learn(mp_map, [r1(q) for q in pts], why)
        if place:
            self.water_hit = {"where": "shore_back", "hits": [{"id": place["id"], "map": place["map"], "at": place["at"],
                                                               "stops": place["stops"]}]}
            why += f"（记作水下记忆第 {place['id']} 处；确定能游过去可以 POST /api/longmove/water/forget " \
                   f"{json.dumps({'id': place['id']})}）"
        self.log("shore_back_end", to=n, there=there, after_s=round(now - sb["t"], 1), main_at=r1(mp),
                 **({"place": place["id"]} if place else {}))
        self._stop(why, halt_at=list(sb["at"]))

    def _air(self, m):
        """air_of with this tick's view age and water_status_max_s (W5)."""
        return air_of(m, self.view_age_s, self.cfg["water_status_max_s"])

    def _air_track(self, mem, mp, now):
        """W5 bookkeeping, every tick with fresh data and the main's position: the main's last point with air
        (self.main_air: where it stood when its fresh status was read saying it breathes, not in water or its bar not
        draining: the newest of its positions (self.main_track, the view's time, the last AIR_TRACK_S) taken at or
        before that read, as the status is older than the position (a status read 0.5 s before the look still says "no
        bar" one step into the water); review-breath-w1-w5-20261209 item 3; none while its map is not known) and the
        members
        who were short of air and are not out of the water with the bar gone or full yet (self.surfaced; item 2), one
        "air_ok" event when one is. Neither point from a reading while the main is aboard a transport (its transport
        flag in that read, or in the view the position came from): a ship's deck, docked or sailing, is no dry land and
        no point to swim back to for air (Supervisor msg_314d55adc34e / msg_3cd1b82ea22a; 2026-12-10 17:36 Menethil:
        the first dive after the landing went back to [-3915.6, -576.9, 3.1], where he stood on the deck)."""
        mm = mem.get(self.main) or {}
        ts = num((self.view_now or {}).get("ts"), now)
        tr = self.main_track
        aboard = bool(mm.get("transport"))
        tr[:] = [x for x in tr if ts - x[0] <= AIR_TRACK_S and x[0] < ts] + [(ts, list(mp), mm.get("map"), aboard)]
        age = num(mm.get("status_age_s"), None)
        if self._air(mm) == "ok" and age is not None and not aboard:
            seen = [x for x in tr if x[0] <= ts - age]
            if seen and seen[-1][2] is not None and not seen[-1][3]:
                self.main_air = {"pos": list(seen[-1][1]), "map": seen[-1][2], "t": seen[-1][0]}
        # W6a fix round item 1 a) (Supervisor msg_73b10123f57e decision 1): where the main stood when a status said it
        # was not swimming, its position at that read as above (the entry floor: _swim_floor); not aboard (above)
        if mm.get("swimming") is False and age is not None and not aboard:
            at_read = [x for x in tr if x[0] <= ts - age]
            if at_read and at_read[-1][2] is not None and not at_read[-1][3]:
                self.main_dry = {"pos": list(at_read[-1][1]), "map": at_read[-1][2], "t": at_read[-1][0]}
        for n, m in mem.items():
            a = self._air(m)
            if a == "short":
                self.surfaced.setdefault(n, now)
            elif n in self.surfaced and a == "ok" and dry_again(m):
                self.log("air_ok", member=n, after_s=round(now - self.surfaced.pop(n), 1))
                self.air_walk_t.pop(n, None)

    def _main_air_point(self, mm, mp):
        """W5, the main itself short of air: its last point with air when that is on its map, more than 2 yd and at
        most water_air_yd away (review-breath-w1-w5-20261209 item 3), else None (it stops where it stands)."""
        a = self.main_air
        if not a or mm.get("map") is None or a.get("map") != mm.get("map"):
            return None
        d = d3(a["pos"], mp)
        return list(a["pos"]) if 2.0 < d <= self.cfg["water_air_yd"] else None

    def _main_up(self, mm, mp, w):
        """W5 with the main itself short of air: where it goes -> (point, "floor") on a W6a floor above it (its x, y;
        Supervisor msg_27792d83f292), else (point, "air") its last point with air (_main_air_point), else (None,
        None): it stops where it stands."""
        up = self._at_floor(mp, w, swimming=bool(mm.get("swimming")))
        if up is not mp:
            return up, "floor"
        to = self._main_air_point(mm, mp)
        return (to, "air") if to else (None, None)

    @staticmethod
    def _up_text(to, how):
        return f"主力上浮到水面 z {to[2]:.1f}" if how == "floor" else f"主力回到最后能呼吸的点 {r1(to)}"

    def _water_raise(self, mp, w, swims, main_wet):
        """W6a item 3 (review-breath-w6a-20261209): in a W5 wait, a floor found or raised by SURFACE_RAISE_YD since the
        wait's last halt on one, more than SURFACE_RAISE_YD above the swimming main: it goes up to it again (its x, y);
        the main short of air takes it as its way up (the wait text says so)."""
        floor, last = w.get("swim_floor"), w.get("water_up")
        if floor is None or not swims or mp[2] >= floor - SURFACE_RAISE_YD:
            return
        if last is not None and floor < last + SURFACE_RAISE_YD:
            return
        to = [mp[0], mp[1], floor]
        w["water_up"] = floor
        if main_wet:
            w["water_air"], w["water_how"] = to, "floor"
        self._halt_main(to, air_from=mp, floor=True)

    def _path_low(self, w, mp, ahead):
        """The lowest z of the route from where the main is (w["path"] from w["i"]) over the next `ahead` yd, or None."""
        path = w.get("path") or []
        low, along, prev = None, 0.0, list(mp)
        for q in path[w.get("i") or 0:]:
            along += d3(prev, q)
            if along > ahead:
                break
            low = q[2] if low is None else min(low, q[2])
            prev = q
        return low

    def _shallow_on(self, w, wet, mm, mp, now):
        """wow commander msg_7aad48169489 (2): someone short of air (wet) in shallow water: True -> the walk goes on
        (no halt, no dive count, the swim steps at the floor). Shallow: the reference (the swim floor, else the main's
        last point with air on this map) at most shallow_dz_yd above the main, the route's next shallow_ahead_yd not
        more than shallow_deep_yd under it, every one short of air with shallow_min_air_s or more left, and the main
        shallow_progress_yd on in each shallow_check_s. Any of that failing: False, as before, until everyone breathes
        again (w["shallow"]["off"]); one shallow_swim line on / off / no."""
        c = self.cfg
        if not c["shallow_swim"] or mp is None:
            return False
        st = w.get("shallow")
        if st and st.get("off"):
            return False
        ref = w.get("swim_floor")
        if ref is None:
            a = self.main_air
            ref = a["pos"][2] if a and a.get("map") == mm.get("map") else None
        why, low = None, None
        if ref is None:
            why = "no_surface"
        elif ref - mp[2] > c["shallow_dz_yd"]:
            why = "deep_here"
        else:
            low = self._path_low(w, mp, c["shallow_ahead_yd"])
            if low is not None and ref - low > c["shallow_deep_yd"]:
                why = "deep_ahead"
            elif any(left is None or left < c["shallow_min_air_s"] for _n, _d, left in wet):
                why = "air"
            elif st and now - st["t"] >= c["shallow_check_s"] - 0.05:   # (a tick a little early)
                if d3(mp, st["at"]) < c["shallow_progress_yd"]:
                    why = "no_progress"
                else:
                    st["at"], st["t"] = list(mp), now
        facts = {"ref_z": round(ref, 1) if ref is not None else None, "at": r1(mp),
                 "low_z": round(low, 1) if low is not None else None,
                 "wet": {n: (round(left) if left is not None else None) for n, _d, left in wet}}
        if why:
            w["shallow"] = {"off": True, "since": (st or {}).get("since", now)}
            self.log("shallow_swim", state="off" if st else "no", why=why, **facts,
                     **({"after_s": round(now - st["since"], 1)} if st else {}))
            return False
        if not st:
            w["shallow"] = {"since": now, "t": now, "at": list(mp)}
            self.log("shallow_swim", state="on", **facts)
        return True

    def _under_water(self, mem, mp):
        """W5: the members short of air under water (short_of_air, a status at most water_status_max_s old), the main
        itself included, wherever they are (the Supervisor's first version waited only for one farther than 5 yd from
        the main; 2026-12-09 13:05-13:07 Duskwood all five were short of air within 2 yd of a main that was too, so that
        never held the walk) -> [(name, yd from the main, seconds left as their status read it or None)], the least air
        first."""
        out = []
        for n, m in mem.items():
            p = pt(m.get("pos"))
            if p is None or self._air(m) != "short":
                continue
            left = (m.get("breath") or {}).get("remaining_sec")
            out.append((n, d3(p, mp), float(left) if num(left, None) is not None else None))
        return sorted(out, key=lambda x: (x[2] if x[2] is not None else math.inf, x[0]))

    def _walk(self, v, mem, mp, seg, now):
        c, w = self.cfg, self.w
        self._trail_note((mem.get(self.main) or {}).get("map"), mp)
        if w["target"] is None:
            return self._stop(f"第 {seg.get('n')} 段步行没有终点坐标")
        if w.get("start_at") is None:
            w["start_at"] = list(mp)              # D': the segment's start
        nxt = self.segments[self.seg_i + 1] if self.seg_i + 1 < len(self.segments) else None
        mm = mem.get(self.main) or {}
        here_map = mm.get("map")
        if w["map"] is None:
            w["map"], w["zone"] = here_map, mm.get("zone")
        if nxt and nxt.get("kind") == "link" and here_map is not None and here_map != (seg.get("to") or {}).get("map"):
            return self._next()                     # it walked into the entrance: the ride takes over
        if nxt and nxt.get("kind") == "link" and (nxt.get("info") or {}).get("type") in TELEPORT_TYPES \
                and self._landed(mm, nxt):
            return self._next()                     # the main came through the portal on its way to it
        if self._arrived(mp, w) or self._hand_over(mem, mp, w, nxt):
            if w.get("short") is not None:
                self._halt_main(mp)                 # stop_short_yd: its step point lies farther on
                self.log("stop_short", left_yd=w["short"], stop_short_yd=self._short_yd())
            elif nxt is None:
                self._end_probe(mp, w)              # the move's end: can the main walk back from there?
            if w.get("dock_stop"):
                return self._stop(w["dock_stop"])   # the last dry point before an unmeasured pier (_dock_wet_cut)
            return self._next()
        self._swim_floor(mem, mp)                   # W6a: the lowest z of its steps while the main swims
        if w.get("swim_start") and not w.get("wet_tried") and self._wet_ahead(mm, mp, seg):
            return                                  # the route ahead lies under water: round it (msg_c9d39565e617)
        # someone short of air under water, the main included (W5, Supervisor msg_9405d7109706 / msg_f6a3591e5bf6;
        # 12-09 12:10:36 Hillsbrad: this walk set off from Owenheal and Owenfrost drowning 8 yd away; 13:05-13:07
        # Duskwood: it stepped all five along the river bed, and again right after their guards had surfaced them): no
        # new step and no follow to anyone (a follow to one who breathes leads him to a main under water: the W6a
        # review), until no one is short of air, at most water_max_s. The main stops where it stands; the main itself
        # short of air goes back to its last point with air instead (review-breath-w1-w5-20261209 item 3: stopped in
        # the water, all five waited for their guards' surfacing at 30 s), when that is within water_air_yd
        wet = self._under_water(mem, mp)
        if wet and self._shallow_on(w, wet, mm, mp, now):
            wet = []                                # msg_7aad48169489 (2): shallow, air enough: swim on at the floor
        elif not wet and w.get("shallow"):
            st = w.pop("shallow")                   # everyone breathes: the next shortness is judged afresh
            if not st.get("off"):
                self.log("shallow_swim", state="done", after_s=round(now - st["since"], 1), at=r1(mp))
        if wet:
            main_wet = any(n == self.main for n, _d, _l in wet)
            swims = bool(mm.get("swimming"))
            if w.get("water_since") is None:
                w["water_since"] = now              # water_air stays: set, the main's dive is counted already (a
                #                                     resume cut this wait short: review-breath-w1-w5-followup-20261209
                #                                     low 1); else None since the last wait ended (below)
                self.far_since = None               # the straggler timer does not count the water wait (item 5): it
                w["start_wait"] = None              # (D': nor the start's wait for a companion)
                #                                     starts again once nobody is short of air (_walk's far below)
                w["sent"] = None
                w["water_up"] = None                # W6a item 3: the floor z of this wait's last halt there
                if not main_wet:
                    up = self._at_floor(mp, w, swimming=swims)   # stop here (at the surface under a W6a floor)
                    self._halt_main(up, **({"air_from": mp, "floor": True} if up is not mp else {}))
                    w["water_up"] = up[2] if up is not mp else None
                elif w.get("water_air") is not None:
                    # the main still short of air in a new wait of the same dive (a fight pause, a data gap or a stale
                    # status of its own cut the last one short): not counted again, but up again from where it is now
                    # (a fight pause halted it where it stood, under water; review-breath-w1-w5-postapproval-20261209
                    # low 1: else it stood until its guard's surfacing and the wait text said it was on its way back)
                    to, how = self._main_up(mm, mp, w)
                    w["water_air"], w["water_how"] = to or "here", how
                    w["water_up"] = to[2] if how == "floor" else None
                    if to:
                        self._halt_main(to, air_from=mp, floor=how == "floor")
                    else:
                        self._halt_main(mp)
            if w.get("water_air") is None and main_wet:
                # W5's halt with the main itself short of air (Supervisor msg_27792d83f292, after the W1-W5 fix round's
                # item 3): its x, y on a W6a floor when one is known above it, else its last point with air
                to, how = self._main_up(mm, mp, w)
                w["water_air"], w["water_how"] = to or "here", how   # once a wait (also when it became short in it)
                w["water_up"] = to[2] if how == "floor" else None
                # the main short of air again near where it was before (a route under water: path_plan's checkpoints
                # lie on the river bed; back up and on again would dive again for ever): stop and hand back on the
                # water_dives_max-th; one stuck_reset_yd on counts again from 1
                dive = w.get("dive")
                n_dive = dive["n"] + 1 if dive and d3(dive["at"], mp) <= c["stuck_reset_yd"] else 1
                pts = (list(dive.get("pts") or [dive["at"]]) if n_dive > 1 else []) + [list(mp)]   # small-4 C
                w["dive"] = {"at": list(mp), "n": n_dive, "pts": pts}
                self.log("dive", at=r1(mp), n=n_dive, air=r1(to), **({"floor": True} if how == "floor" else {}))
                if n_dive >= c["water_dives_max"]:
                    # small-4 C: the route lies under water here; a later start near it is refused (water.py)
                    self._water_learn(mm.get("map"), [r1(q) for q in pts],
                                      f"主力第 {n_dive} 次在 {r1(mp)} 附近潜到水下没气（这段路线在水下）")
                    return self._stop(f"主力第 {n_dive} 次在 {r1(mp)} 附近潜到水下没气（这段路线在水下，长途移动走不过去），"
                                      f"{self._up_text(to, how) + ' ' if to else '原地'}停下，交回执行者"
                                      + (self._routes_hint(mp) if c["water_detour"] else ""),
                                      halt_at=to, air_from=mp, floor=how == "floor")
                if to:
                    self._halt_main(to, air_from=mp, floor=how == "floor")
                else:
                    self._halt_main(mp)
            else:
                self._water_raise(mp, w, swims, main_wet)
            who = "、".join(f"{n} 在水下（{'主力自己' if n == self.main else f'离主力 {d:.0f} 码'}"
                           f"{f'，剩约 {left:.0f} 秒气' if left is not None else ''}）" for n, d, left in wet)
            if now - w["water_since"] > c["water_max_s"]:
                here = self._at_floor(mp, w, swimming=swims)    # _stop's halt goes there (on the floor: item 5)
                return self._stop(f"{who}，等了 {c['water_max_s']:.0f} 秒还没浮上来，停在 {r1(here)}，交回执行者")
            to = w.get("water_air")
            back = f"；{self._up_text(to, w.get('water_how'))}" if isinstance(to, list) else ""
            return self._wait("water", f"等人浮上来：{who}{back}")
        if w.get("water_since") is not None:
            self.log("resume", key="water", after_s=round(now - w["water_since"], 1))
            w["water_since"] = None
            if self.wait and self.wait[0] == "water":
                self.wait = None
        # nobody short of air: the main's next one is a new dive, also after a wait that a resume cut short (_resumed
        # keeps water_air: review-breath-w1-w5-followup-20261209 low 1). Only when a fresh status says the main
        # breathes: one too old says nothing about its air (_under_water leaves it out), and a dive counted again after
        # it stopped the move as "这段路线在水下" (review-breath-w1-w5-postapproval-20261209 low 2)
        if self._air(mm) == "ok":
            w["water_air"] = None
        far = self._follow(mem, mp, now)
        if self._shore_back(mm, mp, now, far):       # review-small4-20261210 medium 2: not the straggler wait below
            return
        if far:
            n, d, p = max(far, key=lambda x: x[1])
            if self.far_since is None:
                self.far_since = now
                self._halt_main(mp)                 # wait here, do not walk the step on
                w["sent"] = None
            if now - self.far_since > c["regroup_max_s"]:
                self.stragglers = [{"member": x, "yd": round(dd), "at": r1(pp)}
                                   for x, dd, pp in sorted(far, key=lambda x: -x[1])]
                who = "、".join(f"{x['member']} 离主力 {x['yd']} 码" for x in self.stragglers)
                return self._stop(f"没到齐：{who}，叫他们走到主力身边等了 {c['regroup_max_s']:.0f} 秒没跟上"
                                  f"（{n} 掉队，停在 {r1(p)}）")
            return self._wait("group", f"集合：等 {'、'.join(f'{x}（离主力 {dd:.0f} 码）' for x, dd, _ in far)}"
                                       f"走到主力身边")
        self.far_since = None
        if self.wait and self.wait[0] == "group":
            self.log("resume", key="group")
            self.wait = None
        # W6a item 6 (review-breath-w6a-20261209): the main above the walk's end, which lies more than arrive_dz under
        # the floor: it cannot get there at the surface (else it stood there and stopped as stuck after 3 strikes)
        deep = self._deep_end(mp, w)
        if deep:
            return self._stop(deep)
        # W6a: from here on, while the main swims under a floor, the walk's own geometry (path index, step point,
        # reached, stuck) takes its x, y at the depth of the path below it, so the steps' x, y come out as before; only
        # the z sent is raised (_send_step). Not swimming: mp itself
        mp = self._walk_pos(mp)
        if w["path"] is None:
            if self._held(self.main):
                return                                # the collector backs off: path_plan once the main's spacing allows
            out = self._plan_walk(mem, mp, seg)
            if w.pop("rebase", False) and w.get("strike_left") is not None:
                w["strike_left"] = self._route_left(mp)   # after a fight: the low from before it is gone
            return out
        ahead = self._danger_ahead(mp, w)
        if ahead:
            return self._stop(ahead)
        self._track_dry(mm)                       # small-3 item 1: the last dry checkpoint on the way to a ship's pier
        fresh = not w["hist"]                     # every wait / pause / plan empties it: progress starts again
        self._start_clock(now, fresh)
        w["hist"] = [h for h in w["hist"] if now - h[0] <= c["stuck_s"] + 1.5] + [(now, mp)]
        gap = w.pop("gap_s", None)
        if fresh:
            if gap is not None and w.get("prog") is not None:
                w["prog"]["t"] += gap             # small-11 B: after a data gap the clock goes on, less the gap
            else:
                w["prog"] = None
        if w["strike_at"] is not None and d3(mp, w["strike_at"]) >= c["stuck_reset_yd"] and self._gained(mp, w):
            w["strikes"], w["strike_at"] = 0, None   # it got going again: earlier stops do not add up
        if w["sent"] is not None and now - w["hist"][0][0] >= c["stuck_s"] and \
                max(d3(h[1], mp) for h in w["hist"]) < c["stuck_yd"]:
            return self._strike(mem, mp, seg, "still", f"{c['stuck_s']:.0f} 秒走不到 {c['stuck_yd']:.0f} 码")
        carrot, at_end = self._carrot(mp, w, self._step(mem))
        # a truncated plan plans its next piece _lead yd before its end (the main still walking); a partial one
        # walks to its end (it hands back there)
        if at_end and not w["final"] and d3(mp, w["path"][-1]) <= (c["reach_yd"] if w["partial"] else self._lead(mem)):
            if w["partial"]:
                return self._stop(w["partial"])
            w["path"] = None                       # a truncated plan's end: plan the rest from here
            if self._held(self.main):
                return                             # ... on a later tick while the collector backs off
            return self._plan_walk(mem, mp, seg)
        # no progress along the path (2026-12-06 22:20 UTC, Stormwind: the main swung 2-4 yd back and forth for
        # 100 s between two step points; every swing beat the stuck_yd test above): no checkpoint passed and no
        # stuck_yd closer to the next one for noprog_s -> a strike as well
        d_next = d3(mp, w["path"][w["i"]])
        p = w.get("prog")
        if p is None or w["i"] > p["i"] or d_next < p["d"] - c["stuck_yd"]:
            w["prog"] = {"t": now, "i": w["i"], "d": d_next}
        elif now - p["t"] >= c["noprog_s"]:
            return self._strike(mem, mp, seg, "no_progress", f"{c['noprog_s']:.0f} 秒没有沿路线前进（来回走）")
        wrong = self._heading(mm, mp, w, now)
        if wrong:
            return self._stop(wrong)
        lead = self._lead(mem)
        new = w["sent"] is None or (d3(mp, w["sent"]) <= lead and d3(carrot, w["sent"]) > 1.0)
        # standing resend_s short of the step point: sent again. While the collector backs off the reading itself
        # must be taken resend_s after the step: with the step held up to 3 s and the rounds of a slower configured
        # period, a reading from before the step would resend a step the main is walking
        seen_t = num(v.get("ts"), now) if self.bo is not None else now
        again = (w["sent"] is not None and seen_t - w["sent_t"] >= c["resend_s"]
                 and d3(mp, w["sent_pos"]) < 1.0 and d3(mp, w["sent"]) > c["reach_yd"])
        # W6a item 1 b) (Supervisor msg_73b10123f57e decision 1): the tick the main starts to swim, the step it walks
        # (sent on land, maybe to a point on the river bed: 13:05:34 / 13:07:00) goes again at once at the floor
        floor = w.get("swim_floor")
        lift = bool(w.get("swim_start") and floor is not None and w["sent"] is not None and w["sent"][2] < floor)
        if not lift:
            w.pop("swim_start", None)
        if (new or again) and self._start_hold(mem, now):
            # D': a companion not with it yet at the start: no step on. W6a's lift goes all the same (review-small2-
            # 20261210 item 3: this return used to skip it, and the main walked on to the step sent on land, under
            # the water line): the step it walks, again at the floor, not a step farther. Not when the start handed it
            # to _shore_back (msg_f15b3db74045 (1)): its move_to back to the one ashore went out this tick
            if w.get("shore_back"):
                return
            if lift and not self._held(self.main):
                self._send_step(mp, w["sent"], again=True, lift=True)
            return
        if new or again or lift:
            if self._held(self.main):
                # held for the backoff. At its step point waiting for the next step (new): standing there is no sign
                # of being stuck. A held resend (it stands short of the step point) keeps the history, so a stuck
                # main is still judged stuck (review-mcp-keepalive-final-20261209 item 1: each held resend cleared it)
                if new:
                    w["hist"] = []
                    self._restart_progress()
                return
            if lift and not new:
                return self._send_step(mp, w["sent"], again=True, lift=True)
            self._send_step(mp, carrot, again=bool(again and not new))

    def _heading(self, mm, mp, w, now):
        """The heading check (wow commander 2026-12-13 msg_2980f8a1cbf3, the user's order "长途移动时务必检查方向是否
        正确"; 01:45 a walk to (-2030, -3260, 60) took the party up the hill above Witherbark Village to z 140, then
        path_plan said no_path). One sample a walking tick, in w["dir"]:
          - how far the segment's end is: with a complete plan the yards still to walk along it (_route_left; its way
            round, away from the end for a while, is no wrong way: 2026-12-11 Stranglethorn, test_engine.DangerFresh);
            with a truncated / partial one the straight line (its route is the server's guess and may lead away, as
            the 01:45 one did, and the yards along it shrink all the same);
          - the main's height gap: with a complete plan to the route's own z where the main is (the route's leg
            nearest to it, its z there: wow commander 2026-12-13 msg_c1e933a0c6f8, 10:45 Stranglethorn -> Duskwood the
            complete route climbed over a hill to z 90 and down to the end at z 27, and the climb stopped as "高度不对";
            following the planned heights is no wrong way), with a truncated / partial one to the end's z (the asked
            z; an asked z of 0: no height check, 0 is how a z is left out); none while it swims.
        A wait going on (self.wait: the start's wait for a companion is decided after this, the same tick) takes
        no sample and starts them again, so does more than DIR_GAP_S since the last one (a pause: no walking tick);
        the route's yards also start again with each new plan (w["plan_n"]: its length jumps), the straight line and
        the height do not (a truncated plan's end reached plans the next piece every few seconds).
          - dir_check_s of samples and the least distance in them not dir_gain_yd less than at the first ->
            "方向不对";
          - the gap now above dir_dz_yd and dir_dz_grow_yd larger than dir_dz_s ago -> "高度不对" (the 01:45 climb: 42
            yd above the end at the start, 59 yd 6 s later).
        Keeps self.heading for the state (heading_ok; dist_trend closer / same / farther over the samples, at most
        dir_check_s back). -> the stop's why or None."""
        c, t = self.cfg, w.get("target")
        if t is None:
            return None
        real = self._real(mp)
        route = self._route_left(mp) if w.get("final") else None
        pz = self._path_z(real, w) if w.get("final") else None
        tz = pz if pz is not None else (t[2] if t[2] != 0 else None)
        against = "路线" if pz is not None else f"第 {self.seg_i + 1} 段终点"
        left = d3(mp, t) if route is None else route
        gap = abs(real[2] - tz) if tz is not None and not mm.get("swimming") else None
        if self.wait:
            w["dir"] = []                           # standing in a wait (the start's for a companion ...): no walk
            return None
        old = w.get("dir") or []
        if old and now - old[-1][0] > DIR_GAP_S:
            old = []
        keep = max(c["dir_check_s"], c["dir_dz_s"]) + 2.0
        plan_n = w.get("plan_n") if route is not None else None
        w["dir"] = [x for x in old if now - x[0] <= keep] + [(now, left, gap, plan_n)]
        hz = w["dir"]
        h = [x for x in hz if x[3] == plan_n]       # the distance: one metric (and one route) only

        def base(win, xs):
            older = [x for x in xs if now - x[0] >= win - 0.01]
            return older[-1] if win and older else None

        b = base(c["dir_check_s"], h)
        first = b or next((x for x in h if now - x[0] <= c["dir_check_s"]), h[0])
        diff = left - first[1]
        trend = "closer" if diff < -c["dir_gain_yd"] else "farther" if diff > c["dir_gain_yd"] else "same"
        self.heading = {"ok": True, "dist_trend": trend if len(h) > 1 else None, "left_yd": round(left),
                        "by": "route" if route is not None else "straight", "from_yd": round(first[1]),
                        "over_s": round(now - first[0], 1),
                        **({"dz": round(gap, 1), ("route_z" if pz is not None else "end_z"): round(tz, 1)}
                           if gap is not None else {})}
        why = None
        if b is not None and min(x[1] for x in h if x[0] > b[0]) > b[1] - c["dir_gain_yd"]:
            how = "沿路线" if route is not None else "直线"
            why = (f"方向不对：走了 {now - b[0]:.0f} 秒，{how}离第 {self.seg_i + 1} 段终点从 {b[1]:.0f} 码变 {left:.0f} 码"
                   f"（没有近 {c['dir_gain_yd']:g} 码），停在 {r1(real)}，交回执行者")
        bz = base(c["dir_dz_s"], hz)
        if why is None and gap is not None and bz is not None and bz[2] is not None and gap > c["dir_dz_yd"] \
                and gap - bz[2] >= c["dir_dz_grow_yd"]:
            why = (f"高度不对：{now - bz[0]:.0f} 秒里离{against}的高度差从 {bz[2]:.0f} 码变 {gap:.0f} 码"
                   f"（主力 z {real[2]:.0f}，{'这里的路线' if pz is not None else '终点'} z {tz:.0f}），"
                   f"离终点 {d3(real, t):.0f} 码，停在 {r1(real)}，交回执行者")
        if why:
            self.heading["ok"] = False
            hist = [x for x in getattr(self, "heading_stops", []) if now - x[0] <= HEADING_HINT_S
                    and d2(x[1], real) <= HEADING_HINT_YD] + [(now, list(real))]
            self.heading_stops = hist
            if len(hist) >= HEADING_HINT_N:
                why += (f"（这附近 {HEADING_HINT_S / 60:.0f} 分钟内第 {len(hist)} 次方向不对：地面可能走不过去，"
                        f"可能有传送门或升降梯，先 look 找一下，找到后把它写进 longmove/links.json）")
            self.log("heading", ok=False, why=why, stops_here=len(hist),
                     **{k: v for k, v in self.heading.items() if k != "ok"})
        return why

    @staticmethod
    def _path_z(p, w):
        """A complete plan's z where the main is: the leg of w["path"] (from the main's start to it, then the
        checkpoints) nearest to p in 2-D, around the path index (w["i"] - 2 .. + 8), its z interpolated there.
        None without a path."""
        path = w.get("path") or []
        if not path:
            return None
        i = int(w.get("i") or 0)
        lo, hi = max(0, i - 2), min(len(path) - 1, i + 8)
        legs = [(path[j], path[j + 1]) for j in range(lo, hi)] or [(path[lo], path[lo])]
        best = None
        for a, b in legs:
            dx, dy = b[0] - a[0], b[1] - a[1]
            L2 = dx * dx + dy * dy
            u = 0.0 if L2 <= 1e-9 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
            q = (a[0] + u * dx, a[1] + u * dy, a[2] + u * (b[2] - a[2]))
            d = math.hypot(p[0] - q[0], p[1] - q[1])
            if best is None or d < best[0]:
                best = (d, q[2])
        return best[1]

    def _lead(self, mem):
        """How close to its step point the main is when the next step goes (wow commander 2026-12-13
        msg_f84fd153e78b, "在主力到达当前步终点之前就发下一步"): step_lead_yd, at most a quarter of this step, at
        least reach_yd (the start's 15 yd steps and the swim's 8 yd ones: reach_yd, as before)."""
        c = self.cfg
        return max(c["reach_yd"], min(c["step_lead_yd"], 0.25 * self._step(mem)))

    def _step(self, mem):
        """The step's length: swim_step_yd while the main swims; at a walk segment's start (D', _start_on) at most
        start_step_yd; else step_yd."""
        c = self.cfg
        if (mem.get(self.main) or {}).get("swimming"):
            return c["swim_step_yd"]
        if c["start_step_yd"] and self._start_on():
            return min(c["step_yd"], c["start_step_yd"])
        return c["step_yd"]

    # --- D': the start of a walk segment (Supervisor msg_9399531c52e9, 2026-12-10) -----------------------------
    # 00:39:40 Thunder Axe Fortress (Desolace): the five stood on one point, the first step went to (-339.3, 1733.0)
    # 31 yd off; Owenheal's server follow had silently ended and it stood there. The start goes slower: short steps,
    # and none before every companion is with the main.
    def _start_due(self):
        """D' for the walk segment beginning now (_begin_segment): the move's first segment (also of a plan made again
        at a flight master: the party gathered there), or the walk after a ride landed (START_AFTER: a flight, a ship /
        zeppelin, a tram / elevator link). Not a walk after a walk: make_plan's second half of a direct walk whose
        path_plan was cut short (D, "直接 path_plan 的终点"), where the party walks together already and the start's
        15 yd steps and waits would only slow it down (review-small2-20261210, the reviewer's note)."""
        if self.seg_i == 0:
            return True
        return (self.segments[self.seg_i - 1] or {}).get("kind") in START_AFTER

    def _start_on(self):
        """The walk segment's start: the main less than start_yd (straight line) from where it stood at the
        segment's first tick and less than start_s of walking since (_start_clock: waits and pauses left out, so the
        start's own wait can last straggle_max_s); whichever comes first ends it (one start_end line). A limit of 0
        does not count; both 0: no start. Before the segment's first tick (its first step's plan): on."""
        c, w = self.cfg, self.w
        if not w or w.get("start_done") or not (c["start_yd"] or c["start_s"]):
            return False
        at, mp = w.get("start_at"), self.last_mp
        if at is None or mp is None:
            return True
        yd, used = d3(mp, at), w.get("start_used_s", 0.0)
        if (c["start_yd"] and yd >= c["start_yd"]) or (c["start_s"] and used >= c["start_s"]):
            w["start_done"] = True
            self.log("start_end", walked_yd=round(yd, 1), walked_s=round(used, 1),
                     why="yd" if c["start_yd"] and yd >= c["start_yd"] else "s")
            return False
        return True

    def _start_clock(self, now, fresh):
        """Each walking tick of the segment: the seconds since the last one go into w["start_used_s"], unless a wait,
        pause or plan came between (fresh: they empty w["hist"])."""
        w = self.w
        if not fresh and w.get("start_tick") is not None:
            w["start_used_s"] = w.get("start_used_s", 0.0) + max(0.0, now - w["start_tick"])
        w["start_tick"] = now

    def _start_hold(self, mem, now):
        """D' before a step at the start (_start_on): every companion alive and here (not on another map, flying,
        aboard or more than START_AWAY_YD off) within max(start_group_yd, follow_yd) of the main (at least
        follow_yd: one closer than that is never told to follow, the start would wait for nobody). One farther: no
        step (wait key start, the farthest named; the main is not stopped), straggle_max_s at most, then the
        straggler's stop as for group_yd; but one of them waiting ashore for a swimming main goes to _shore_back
        first (Supervisor msg_f15b3db74045 (1)). -> True when the step must not go now (waiting, walking back to the
        shore or stopped)."""
        c, w, mp = self.cfg, self.w, self.last_mp
        if not c["start_group_yd"] or mp is None or not self._start_on():
            return self._start_resume(now)
        r = max(c["start_group_yd"], c["follow_yd"])
        here = (mem.get(self.main) or {}).get("map")
        loose = []
        for n, m in mem.items():
            p = pt(m.get("pos"))
            if n == self.main or p is None or m.get("life") != ALIVE or m.get("flying") or m.get("transport"):
                continue
            if here is not None and m.get("map") is not None and m["map"] != here:
                continue
            d = d3(p, mp)
            if r < d <= START_AWAY_YD:
                loose.append((n, d, p))
        if not loose:
            return self._start_resume(now)
        # Supervisor msg_f15b3db74045 (1), review-merge-s34-20261210: one of them waiting ashore for a swimming main
        # (the healer's / the mage's guard says so: _shore_back's rule, its start_group_yd here instead of group_yd)
        # goes to _shore_back, not to this wait (it held the main in the water while he waited for it to leave: 40 s,
        # then "掉队", nothing remembered). The time waited here does not count toward _shore_back's straggle_max_s
        # (its own clock from now). A main aboard: never (_shore_back's transport check), this wait as before
        if self._shore_back(mem.get(self.main) or {}, mp, now, loose):
            w["start_wait"] = None
            return True
        self._nudge_still(loose, mem, mp, now)
        n, d, p = max(loose, key=lambda x: x[1])
        if w.get("start_wait") is None:
            w["start_wait"] = now
        if now - w["start_wait"] > c["straggle_max_s"]:
            self._stop(f"{n} 掉队 {d:.0f} 码，等了 {c['straggle_max_s']:.0f} 秒没跟上，停在 {r1(p)}")
            return True
        self._wait("start", f"刚出发，等 {n} 跟上（离主力 {d:.0f} 码，出发这一段要 {r:.0f} 码内）")
        return True

    def _nudge_still(self, loose, mem, mp, now):
        """The start's wait (wait key start): a companion it waits for who has not moved NUDGE_STILL_YD for
        NUDGE_STILL_S (his guard's follow stuck on a step: 2026-12-12 14:28 Menethil, Owenheal 11 yd off for 40 s
        while every follow answered OK) walks to where the main stands (move_to, every follow_every_s); one short of
        air is left to the water rules (wow commander msg_b3fd5f376696: only him, never the main)."""
        c = self.cfg
        keep = {n for n, _, _ in loose}
        for n in [k for k in self.nudge if k not in keep]:
            del self.nudge[n]
        for n, d, p in loose:
            if self._air(mem.get(n) or {}) == "short" or n in self.surfaced:
                continue
            st = self.nudge.get(n)
            if st is None or d3(st["at"], p) >= NUDGE_STILL_YD:
                self.nudge[n] = {"at": list(p), "t": now, "sent": (st or {}).get("sent")}
                continue
            if now - st["t"] < NUDGE_STILL_S:
                continue
            if st.get("sent") is not None and now - st["sent"] < c["follow_every_s"]:
                continue
            if self._held(n):
                continue
            st["sent"] = now
            try:
                self._call(n, "move_to", x=round(mp[0], 2), y=round(mp[1], 2), z=round(mp[2], 2))
                self.log("nudge", member=n, yd=round(d, 1), still_s=round(now - st["t"], 1), to=r1(mp))
            except Exception:  # noqa: BLE001  logged; next time again
                pass

    def _start_resume(self, now):
        """The start's wait is over (everyone with the main, or the start over): one resume line. -> False."""
        w = self.w
        if w and w.get("start_wait") is not None:
            self.log("resume", key="start", after_s=round(now - w["start_wait"], 1))
            w["start_wait"] = None
            if self.wait and self.wait[0] == "start":
                self.wait = None
        return False

    # --- W6a: swim at the surface (Supervisor msg_dc6439b3ec7c, 2026-12-09; not field-tested yet) ----------------
    # 13:05-13:07 Duskwood the steps followed path_plan's checkpoints along a river bed (z 6-17, the surface about z
    # 20): the main swam the bottom and all five ran short of air. While the main swims, the z of its steps is raised to
    # a floor below the water's surface; x, y stay as path_plan gives them.
    def _swim_floor(self, mem, mp):
        """Each walk tick -> w["swim_floor"]: the lowest z the main's steps may have, or None (it does not swim, or
        the surface is not known). The surface (w["surf"]: z, floor, at, how, who): the highest z of a member swimming
        within surface_near_yd of the main whose breath bar does not drain (none, or recovering: it breathes, so it is
        at the surface), the main itself included, as _surface_sample takes it (a status at most SURFACE_FRESH_S older
        than the position; while the main swims and breathes, none more than SURFACE_ABOVE_YD above it: review-breath-
        w6a-20261209 item 2); the floor is that less surface_margin_yd. Before any is seen ("entry", in the tick the
        main's swimming turned true; item 1 a), Supervisor msg_73b10123f57e decision 1): the main's z where its status
        last said it was not swimming (self.main_dry, on this map, within surface_near_yd: src "dry"), less
        surface_margin_yd; without that point its z now as the floor itself (src "here"). A sample lower than an entry
        floor takes its place only when seen lower on two records in a row (item 8: one diver read with a status a tick
        old; review-breath-w6a-followup-20261209 low 2: two records by the view's ts, not two ticks: longmove reads
        data/snapshot.json every tick and the collector writes it about once a second, so the same record is often read
        on two ticks, which is one reading); a higher one at once. Forgotten (a swim_surface "end" line) once the main
        no longer swims; a seen surface also once the main is farther than surface_forget_yd from where it was seen
        (someone breathing at the floor less SURFACE_CONFIRM_YD or higher sees it again there: the distance counts from
        there; approved, decision 3). An entry floor is not forgotten by distance (follow-up low 1): it is taken only in
        the tick the main's swimming turns true, so once forgotten while the main still swam nothing took its place
        until a fresh sample did; with every status 2 s old (none counts, _surface_sample) the steps went back to the
        river bed 150 yd on and the walk stopped as "这段路线在水下" on a river it could swim. The floor gone while the
        main still swims (a seen one far off): w["sent"] is cleared, so the next step goes out at once (the step point
        is kept at the path's depth, the main floating at the old floor stands a water's depth above it: not reached,
        not sent again, stuck after stuck_s). A surface found or raised by SURFACE_LOG_YD or more: a swim_surface "set"
        line. The tick the main's swimming turns true marks w["swim_start"]: the step it walks is sent again at the
        floor (_walk; item 1 b))."""
        c, w = self.cfg, self.w
        mm = mem.get(self.main) or {}
        ts = num((self.view_now or {}).get("ts"), self.deps.clock())   # the record this tick read (low 2)
        floor_was = w.get("swim_floor")
        swim = bool(mm.get("swimming"))
        was, w["swim_was"] = w.get("swim_was"), swim
        s = w.get("surf")
        if s is not None and (not swim or (s["how"] == "seen" and d3(mp, s["at"]) > c["surface_forget_yd"])):
            self.log("swim_surface", state="end", why="ashore" if not swim else "far", z=round(s["z"], 1),
                     how=s["how"], at=r1(mp))
            s = None
        low = None
        if swim:
            if was is False:
                w["swim_start"] = True
                if s is None:
                    d = self.main_dry
                    if d and d.get("map") == mm.get("map") and d2(d["pos"], mp) <= c["surface_near_yd"]:
                        z = float(d["pos"][2])
                        s = {"z": z, "floor": z - c["surface_margin_yd"], "src": "dry"}
                    else:
                        s = {"z": mp[2], "floor": mp[2], "src": "here"}
                    s.update(at=list(mp), how="entry", who=self.main)
                    self._surface_log(s, mp)
            best = self._surface_sample(mem, mp)
            if best is not None:
                n, p = best
                seen = {"z": p[2], "floor": p[2] - c["surface_margin_yd"], "at": list(p), "how": "seen", "who": n}
                new = None
                if s is None or (s["how"] == "seen" and p[2] > s["z"]):
                    new = seen
                elif s["how"] == "entry":
                    if seen["floor"] >= s["floor"]:
                        new = seen
                    else:
                        last, low = w.get("seen_low"), (n, p[2], ts)
                        if last and last[0] == n and abs(last[1] - p[2]) <= SURFACE_CONFIRM_YD and ts > last[2]:
                            new = seen      # the same one at the same height in a later record: it floats there
                elif p[2] >= s["floor"] - SURFACE_CONFIRM_YD:
                    s["at"] = list(p)   # someone breathes at about that surface here: the 150 yd count starts again
                if new is not None:
                    if s is None or s["how"] != new["how"] or new["z"] - s["z"] >= SURFACE_LOG_YD:
                        self._surface_log(new, mp)
                    s = new
        w["seen_low"] = low
        w["surf"] = s
        w["swim_floor"] = None if s is None else s["floor"]
        if swim and floor_was is not None and w["swim_floor"] is None:
            w["sent"] = None    # follow-up low 1: the next step at once, not a stand at a step point it cannot reach
        return w["swim_floor"]

    def _surface_log(self, s, mp):
        self.log("swim_surface", state="set", how=s["how"], who=s["who"], z=round(s["z"], 1),
                 floor_z=round(s["floor"], 1), at=r1(mp), **({"src": s["src"]} if s.get("src") else {}))

    def _surface_sample(self, mem, mp):
        """W6a: the highest member (name, position) that shows the water's surface this tick, or None: swimming,
        within surface_near_yd of the main, its breath bar not draining, its status at most SURFACE_FRESH_S older than
        its position (status_age_s: the collector reads the position every round, swimming and the bar with the
        status); while the main itself is such a sample, none more than SURFACE_ABOVE_YD above it (review-breath-w6a-
        20261209 item 2, Supervisor msg_73b10123f57e decision 2)."""
        def fresh(m):
            age = num(m.get("status_age_s"), None)
            return bool(m.get("swimming")) and not short_of_air(m) and age is not None and age <= SURFACE_FRESH_S
        cap = mp[2] + SURFACE_ABOVE_YD if fresh(mem.get(self.main) or {}) else None
        best = None
        for n, m in mem.items():
            p = pt(m.get("pos"))
            if p is None or not fresh(m) or d3(p, mp) > self.cfg["surface_near_yd"] or (cap is not None and p[2] > cap):
                continue
            if best is None or p[2] > best[1][2]:
                best = (n, p)
        return best

    def _at_floor(self, mp, w, swimming=None):
        """W5's halt point (Supervisor msg_27792d83f292): under a W6a swim floor the main stops at its x, y on that
        floor (just under the water's surface), not where it is under water; else mp itself (also when the main's
        status says it does not swim: swimming False, it left the water in a pause)."""
        floor = (w or {}).get("swim_floor")
        if mp is None or floor is None or mp[2] >= floor or swimming is False:
            return mp
        return [mp[0], mp[1], floor]

    def _real(self, mp):
        """W6a item 7: the main's real position for the log and the stop texts, where the walk's own geometry has
        mp at the path's depth under a swim floor (_walk_pos)."""
        w = self.w or {}
        return list(self.last_mp) if w.get("swim_floor") is not None and self.last_mp is not None else mp

    def _deep_end(self, mp, w):
        """W6a item 6: the stop text when the main (its real position) is within min(tol, 5) yd across of the walk's
        end, the last point of a final path, and that end lies more than arrive_dz under the swim floor; else None."""
        floor, t, path = w.get("swim_floor"), w.get("target"), w.get("path")
        if floor is None or t is None or not path or not w.get("final") or w.get("i", 0) < len(path) - 1:
            return None
        if d2(mp, t) > min(w["tol"], 5.0) or t[2] >= floor - self.cfg["arrive_dz"]:
            return None
        return (f"终点 {r1(t)} 在水面下 {floor - t[2]:.0f} 码（按水面 z {floor:.1f} 游，到点要求高低差不超过 "
                f"{self.cfg['arrive_dz']:.0f} 码），长途移动按水面走到不了：停在它上方 {r1(self._at_floor(mp, w))}，交回执行者")

    def _walk_pos(self, mp):
        """W6a: the main's position for the walk's own geometry. Under a swim floor: its x, y at the z of the path's
        checkpoint nearest to it around the path index (never higher than it is), where the walk without the floor
        would have it; else mp itself."""
        w = self.w
        path = w.get("path")
        if w.get("swim_floor") is None or not path:
            return mp
        i = min(int(w.get("i") or 0), len(path) - 1)
        near = min(path[max(0, i - 1):i + 2], key=lambda q: d2(q, mp))
        return [mp[0], mp[1], min(mp[2], near[2])]

    def _swim_text(self):
        """W6a, for the state and the brief: "按水面 z X 游 (...)" while a swim floor holds and the walk runs, else
        None (not in a fight, retreat, rest, loot, transport or sheep pause: the walk does not run there and the floor is
        the one from before it; review-breath-w6a-20261209 item 10, review-sheep-only-20261211 nit 3)."""
        w = self.w or {}
        s, floor = w.get("surf"), w.get("swim_floor")
        if floor is None or not s or self.phase != "moving":
            return None
        if (self.wait and self.wait[0] in SWIM_QUIET) or self.lt is not None or self.lp is not None:
            return None
        if s["how"] == "seen":
            how = f"{s['who']} 在 z {s['z']:.1f} 能呼吸"
        elif s.get("src") == "dry":
            how = f"{s['who']} 下水前在 z {s['z']:.1f}"
        else:
            how = f"{s['who']} 开始游泳时的 z"
        return f"按水面 z {floor:.1f} 游（{how}）"

    def _strike(self, mem, mp, seg, how, text):
        """The main is stuck (how: still / no_progress): plan again from here, stop on the max_strikes-th.
        Strikes count only while the route does not get shorter: one with stuck_progress_yd less to walk along
        the route than the least seen at any earlier strike of this walk starts the count again (2026-12-07 21:11,
        Wetlands: on a steep slope each re-plan took the main 11-13 yd further up before it stood again; three
        such strikes stopped a move that was getting there). The least, not the last: a re-plan that first goes
        sideways and then into the same wall must not count its sideways yards as gained (review 2026-12-07:
        between two blocked points the count stayed at 1 for ever). The re-plan after a fight starts the least
        again (_resumed: the fight may have carried the main back)."""
        w, c = self.w, self.cfg
        left = self._route_left(mp)
        prev = w.get("strike_left")
        if w["strikes"] and prev is not None and left is not None and prev - left >= c["stuck_progress_yd"]:
            w["strikes"] = 0
        w["strikes"], w["strike_at"] = w["strikes"] + 1, mp
        self.log("stuck", at=r1(self._real(mp)), strike=w["strikes"], sent=r1(w["sent"]), how=how,   # W6a item 7
                 route_left_yd=round(left) if left is not None else None,
                 gained_yd=round(prev - left, 1) if prev is not None and left is not None else None)
        if w["strikes"] >= c["max_strikes"]:
            return self._stop(f"{self.main} 卡住了：{text}，已经重新规划 {w['strikes'] - 1} 次，"
                              f"停在 {r1(self._at_floor(self._real(mp), w))}")
        w["path"], w["hist"], w["prog"] = None, [], None
        out = self._plan_walk(mem, mp, seg)
        lows = [x for x in (prev, left, self._route_left(mp)) if x is not None]
        w["strike_left"] = min(lows) if lows else None   # the least route left at a strike of this walk
        return out

    def _gained(self, mp, w):
        """The main got on since its strikes (the strike count's reset): stuck_reset_yd from the last strike's point
        AND, once a strike measured the route (w["strike_left"]), stuck_progress_yd less of it left than the least
        then. With 100 yd steps (2026-12-13) a main pushed along an unknown wall slid 57 yd between two strikes and
        the distance alone started the count again for ever (test_engine.Stops)."""
        low = w.get("strike_left")
        if low is None:
            return True
        left = self._route_left(mp)
        return left is not None and left <= low - self.cfg["stuck_progress_yd"]

    def _route_left(self, mp):
        """Yards still to walk along the current path from mp: to its next point, then point to point; a path
        that does not reach the target (truncated / partial) adds the straight line from its end to the target, so
        the pieces of one long walk compare (follow-up review 2026-12-07). None without a path."""
        w = self.w or {}
        path = w.get("path")
        if not path:
            return None
        i = min(int(w.get("i") or 0), len(path) - 1)
        rest = 0.0 if w.get("final") or w.get("target") is None else d3(path[-1], w["target"])
        return d3(mp, path[i]) + sum(d3(path[k], path[k + 1]) for k in range(i, len(path) - 1)) + rest

    def _send_step(self, mp, carrot, again=False, lift=False):
        """move_to the step point. Under a swim floor (W6a) its z is raised to the floor, x, y as they are; the walk
        keeps the point as computed (w["sent"]: its reached / resend checks stay in the frame of the path), the log
        line says what was sent (to) and why (swim_z, path_z, at: where the main really is; lift: the step the main
        walked as it started to swim, sent again at the floor, item 1 b))."""
        w = self.w
        floor = w.get("swim_floor")
        if floor is not None:
            w.pop("swim_start", None)               # a step sent at the floor: nothing to send again for item 1 b)
        out = carrot if floor is None or carrot[2] >= floor else [carrot[0], carrot[1], floor]
        try:
            self._call(self.main, "move_to", patient=True, x=round(out[0], 2), y=round(out[1], 2),
                       z=round(out[2], 2))
        except Exception as e:  # noqa: BLE001
            return self._stop(self.stop_req or f"move_to 失败：{str(e)[:160]}")   # a stop asked for in a pause
        w["sent"], w["sent_t"], w["sent_pos"] = carrot, self.deps.clock(), mp
        raised = {} if out is carrot else {"swim_z": round(floor, 1), "path_z": round(carrot[2], 1)}
        at = mp if floor is None else (self.last_mp or mp)
        self.log("step", to=r1(out), at=r1(at), again=again, left_yd=round(d3(mp, w["target"])), **raised,
                 **({"lift": True} if lift else {}))

    def _plan_walk(self, mem, mp, seg):
        w, t = self.w, self.w["target"]
        if w.get("jump_t") is not None and self.deps.clock() - w["jump_t"] < JUMP_SETTLE_S:
            return self._wait("jump", "起点可能在高处：跳下去以后再规划")
        try:
            r = self._call(self.main, "path_plan", patient=True, x=t[0], y=t[1], z=t[2])
        except Exception as e:  # noqa: BLE001
            return self._stop(self.stop_req or f"path_plan 失败：{str(e)[:160]}")
        if not isinstance(r, dict):
            return self._stop(f"path_plan 回答看不懂：{str(r)[:160]}")
        st = r.get("status")
        pts = [p for p in (pt(c) for c in r.get("checkpoints") or []) if p]
        end = pt(r.get("actual_end"))
        if st == "complete" and self._end_ground(seg, t, end):
            t = w["target"]                         # msg_c978cdb08615: a detour point of ours, on the ground there
        near = end is not None and d2(end, t) <= max(w["tol"], 5.0) and abs(end[2] - t[2]) <= self.cfg["arrive_dz"]
        jumped = ""
        stuck_here = st in ("partial", "no_path") and not near and \
            (end is None or d2(end, mp) <= self.cfg["start_jump_yd"])
        if w.get("jump_t") is not None and not w.get("jump_judged"):
            # the plan after the jumps (wow commander msg_8621aacae4fd: 2 yd is loose, every jump's why and result
            # logged for a review of the false ones; python3 -m longmove.jumps)
            w["jump_judged"] = True
            self.log("start_jump_result", ok=not stuck_here, status=st, end=r1(end) if end else None, at=r1(mp),
                     total_yd=r.get("total_yd"), jumped=w.get("jumped"))
        if stuck_here:
            if self._jump_off(mem, mp, st, end):
                return                              # off the ledge first, then this plan again (msg_cc656844fa69)
            if w.get("jumped"):
                jumped = f"；起点可能在高处或卡位，已尝试 jump（{w['jumped']}）"
        self.log("path", status=st, checkpoints=len(pts), total_yd=r.get("total_yd"), actual_end=r1(end),
                 at=r1(self._real(mp)))                # W6a item 7: where the main is, not the path's depth
        self._end_level(seg, mp, t, end)            # log only (msg_81c854748ec7)
        if r.get("portal") and st != "complete":
            if self._via_portal(seg, mp, r["portal"]):
                return                              # the walk goes to the portal now (_via_portal)
            return self._stop(f"路上要穿过传送门 {r.get('portal')}：传送门信息不全或这趟已经穿过 "
                              f"{PORTAL_HOPS_MAX} 次，交回给执行者")
        to_ = seg.get("to") if isinstance(seg.get("to"), dict) else {}
        if st == "partial" and not near and end is not None and to_.get("key") == "Z" \
                and d3(end, t) <= self.cfg["detour_partial_yd"] \
                and not any(zones_mod.inside(end, z) for z in self._zones_on(
                    (((self.view_now or {}).get("members") or {}).get(self.main) or {}).get("map"), None,
                    danger=False)) \
                and not (isinstance(to_.get("detour_zone"), list) and len(to_["detour_zone"]) == 3
                         and d2(end, to_["detour_zone"]) < to_["detour_zone"][2]):
            # review-detour-bc item 8 / bc2 item 6: never an end inside a no-go zone, nor inside the place this point
            # goes round (a danger place: 绕开高等级怪)
            # msg_c5a6f7c701cc c): a detour point of ours that path_plan gets within detour_partial_yd of: its
            # partial end is the point (the ground there); the move goes on to the next walk
            self.log("detour_partial", segment=seg.get("n"), name=to_.get("name"), was=r1(t), to=r1(end),
                     short_yd=round(d3(end, t), 1))
            w["target"] = t = list(end)
            near = True
            nxt = self.segments[self.seg_i + 1] if self.seg_i + 1 < len(self.segments) else None
            if nxt is not None and nxt.get("kind") == "walk":   # review-detour-bc item 9: it starts there now
                nxt["from"] = dict(nxt.get("from") or {}, pos=[round(float(x), 1) for x in end])
        if st == "complete" or (st == "partial" and near):
            path, final, partial = pts or [t], True, None
            if d3(path[-1], t) > 1.0 and st == "complete":
                path = path + [t]
        elif st == "truncated":
            path, final, partial = pts or ([end] if end else []), False, None
        elif st == "partial":
            path, final = pts or ([end] if end else []), False
            partial = (f"path_plan 只能走到 {r1(end)}，离第 {seg.get('n')} 段终点还有 "
                       f"{d3(end, t) if end else 0:.0f} 码（地形走不通）：走到这里停下，交回给执行者{jumped}")
        else:
            # wow commander msg_666d77ec56aa: a walk to a detour point of ours that path_plan refuses (any of ours,
            # e.g. one left unchecked at plan time, far from the main then): from here, round the same zone again (_detour_now,
            # same_stop -> _detour_same: wider points to the walk after it, each path_plan'd), else the stop
            dz = to_.get("detour_zone")
            nxt = self.segments[self.seg_i + 1] if self.seg_i + 1 < len(self.segments) else None
            if st in ("no_path", "shortcut") and to_.get("key") == "Z" and isinstance(dz, list) and len(dz) == 3 \
                    and nxt is not None and nxt.get("kind") == "walk":
                zone = {"map": (((self.view_now or {}).get("members") or {}).get(self.main) or {}).get("map"),
                        "x": dz[0], "y": dz[1], "r": dz[2], "name": to_.get("name")}
                if self._detour_now(mp, seg, force=zone, why=to_.get("name") or "绕路点", same_stop=True, cause=st):
                    return
            return self._stop(f"path_plan 回答 {st}：第 {seg.get('n')} 段走不了，交回给执行者{jumped}")
        if not path:
            return self._stop(f"path_plan 回答 {st} 但没有路点")
        w.update(path=path, i=0, final=final, partial=partial, sent=None, sent_t=None, sent_pos=None, hist=[],
                 last_path=path,                       # kept when a pause clears the path (a boat's wait point)
                 plan_n=w.get("plan_n", 0) + 1)        # the heading check: a new route
        # the heading check's end height: the ground a complete plan found at the end (else the asked z)
        w["ground_end"] = list(end) if st == "complete" and end is not None else None
        if final and self.seg_i == len(self.segments) - 1 and not w.get("end_high_seen"):
            w["end_high_seen"] = True
            self._end_high(w)                       # the move's end on another level: a warning (msg_8a9fe2021053)
        self._restart_progress()
        self._ship_wait_cut(seg, mp)                # small-3 item 1: a ship's pier: the walk ends at the wait point
        zs = self._zones_on((((self.view_now or {}).get("members") or {}).get(self.main) or {}).get("map"), None,
                            danger=False)
        crossed = zones_mod.path_hits([list(mp)] + [list(q) for q in w["path"]], zs)
        if crossed:   # no-go zones: go round (zones.py), else stop
            z = crossed[0]
            if self._detour_now(mp, seg, force=z, why=f"禁行区 {zones_mod.label(z)}", same_stop=True):
                return
            return self._stop(f"规划的路线穿过禁行区 {zones_mod.label(z)}（{z['x']:.0f}, {z['y']:.0f}，半径 "
                              f"{z['r']:.0f} 码），找不到绕开的路：禁行区挡住了主路，需要指挥官决定（换路线 / 目标，或改这个"
                              f"禁行区）；交回给执行者")
        dbad = self._danger_path(mp, w["path"], seg)
        if dbad and self.cfg["zone_detour_danger"] and (self.danger_hit or {}).get("where") == "path":
            first = (self.danger_hit.get("hits") or [None])[0]
            if first and first.get("at"):
                z = {"map": (((self.view_now or {}).get("members") or {}).get(self.main) or {}).get("map"),
                     "x": float(first["at"][0]), "y": float(first["at"][1]), "r": float(self.cfg["danger_path_yd"]),
                     "name": first["name"], "danger": True}
                # wow commander msg_7731a455687b (2026-12-14 01:13:51-56 STV: the point round Kurzen Commando, up the
                # slope, got a route through the same place again; the same point was inserted 5 times, all six
                # detours used, the main never moved): same_stop as for a no-go zone (_detour_same: the same point
                # again -> wider margins, this point skipped, else the stop with its reason)
                if self._detour_now(mp, seg, force=z, why=f"高等级怪 {first['name']}", same_stop=True):
                    self.danger_hit = None
                    return
        if dbad:
            return self._stop(dbad)
        wbad = self._water_path(mp, w["path"])        # small-4 C: water on it
        if wbad:
            if self.cfg["water_detour"]:
                if self._water_detour_memory(mp, seg, w["path"]):
                    return                              # round it (wow commander msg_c9d39565e617)
                wbad += self._routes_hint(mp)
            return self._stop(wbad)
        mp = self._walk_pos(mp)                     # W6a: under a swim floor, the new path's depth below the main
        carrot, _ = self._carrot(mp, w, self._step(mem))   # the first step goes out in the same tick
        if self._start_hold(mem, self.deps.clock()):
            return                                  # ... unless a companion is not with it yet (D')
        if self._held(self.main):
            return                                  # ... or, while the collector backs off, once the spacing allows
        return self._send_step(mp, carrot)

    # --- start jump (wow commander 2026-12-13 msg_cc656844fa69) ------------------------------------------------------
    def _trail_note(self, map_, mp):
        """The main's walked points (one every 2 yd), across moves: where the ground was before it got onto a ledge."""
        if map_ is None or mp is None:
            return
        tr = self.main_trail
        if not tr or tr[-1][0] != map_ or d3(tr[-1][1], mp) >= 2.0:
            tr.append((map_, [round(x, 1) for x in mp]))
            del tr[:-JUMP_TRAIL_N]

    def _jump_off(self, mem, mp, st, end):
        """The walk's plan cannot leave the start (st partial / no_path, its end within start_jump_yd of the main):
        the main and the members within JUMP_NEAR_YD that stand start_jump_dz or more above the lowest point known
        near (a member within JUMP_NEAR_YD, the main's walked points within JUMP_TRAIL_YD) each jump forward once
        toward that point; the plan goes again JUMP_SETTLE_S later -> True. Once a walk (w["jumped"]: what came of
        it, for the stop's text); start_jump 0, nothing higher than the rest, or tried already -> False."""
        c, w = self.cfg, self.w
        if not c["start_jump"] or w.get("jumped"):
            return False
        mm = mem.get(self.main) or {}
        m = mm.get("map")
        here = {}
        for n, x in mem.items():
            p = pt(x.get("pos"))
            if p is None or x.get("map") != m or x.get("flying") or x.get("transport") or \
                    x.get("life", "alive") != "alive" or d2(p, mp) > JUMP_NEAR_YD:
                continue
            here[n] = p
        here[self.main] = list(mp)
        ground = list(here.values()) + [q for mm_, q in self.main_trail if mm_ == m and d2(q, mp) <= JUMP_TRAIL_YD]
        low = min(ground, key=lambda q: q[2])
        high = {n: p for n, p in here.items() if p[2] - low[2] >= c["start_jump_dz"] and d2(p, low) >= 1.0}
        if not high:
            return False
        sent = {}
        for n, p in high.items():
            f = math.atan2(low[1] - p[1], low[0] - p[0]) % (2 * math.pi)
            try:
                r = self._call(n, "jump", mode="forward", facing=round(f, 2))
                sent[n] = "ok" if not isinstance(r, dict) or r.get("ok", True) else str(r.get("error") or r)[:80]
            except Exception as e:  # noqa: BLE001  one that cannot jump: the others still do
                sent[n] = str(e)[:80]
        ok = [n for n, v in sent.items() if v == "ok"]
        w["jumped"] = (f"{'、'.join(ok)} 已跳" if ok else "没人跳成") + \
            "".join(f"；{n}：{v}" for n, v in sent.items() if v != "ok")
        w["jump_t"] = self.deps.clock()
        w["path"] = None
        self.log("start_jump", status=st, end=r1(end) if end else None, at=r1(mp), low=r1(low),
                 high={n: round(p[2] - low[2], 1) for n, p in high.items()}, sent=sent)
        if not ok:
            return False                              # nobody moved: the stop now, with what came of it
        self._wait("jump", "起点可能在高处：跳下去以后再规划")
        return True

    def _carrot(self, mp, w, step):
        """The point `step` yd ahead of the main along the path (checkpoints it already reached skipped).
        -> (point, whether it is the path's last point)."""
        path, reach = w["path"], self.cfg["reach_yd"]
        i = self._caught_up(mp, path, w["i"], reach, max(CARROT_AHEAD_YD, self.cfg["step_yd"]))
        while i < len(path) - 1 and (d3(mp, path[i]) <= reach or d3(mp, path[i + 1]) < d3(path[i], path[i + 1])):
            i += 1
        w["i"] = i
        pos, left = mp, step
        for j in range(i, len(path)):
            d = d3(pos, path[j])
            if d >= left:
                return lerp(pos, path[j], left / d), False
            left -= d
            pos = path[j]
        return path[-1], True

    @staticmethod
    def _caught_up(mp, path, i, reach, ahead=CARROT_AHEAD_YD):
        """small-11 A (2026-12-10 22:11-22:14 Silverpine, Supervisor msg_93d1da71e80d; the analyst's osc22 report): the
        main ran past path[i] and the short leg after it between two readings (4 reads of one old record, then 3 s of
        stale views): it never came within reach_yd of path[i] nor nearer to path[i + 1] than path[i] is, so the index
        stayed behind it, every step went back through path[i] and landed 3 yd from the main, the next one 3 yd the
        other way: 62 steps between two points 3.1 yd apart for 218 s. Here the main stands within reach_yd of neither
        the leg to path[i] nor the leg after it: the index goes on to the first leg further along that it stands
        within reach_yd of, its nearest point at most `ahead` yd along the path from path[i] (a leg further on that
        only passes near it, a hairpin's way back, is not taken; _carrot passes CARROT_AHEAD_YD or step_yd when that is
        longer, review-small11-20261210 low 4: in a gap the main can walk a whole step, up to step_yd, past path[i]).
        Forward only; on either of those two legs it stays where it is, as before. Without a data gap that is every
        walk but one with tight turns (a zigzag slope, a small spiral, a detour of small radius; review-small11-20261210
        low 2): the step point lies across the turn, the main walking straight to it leaves both legs by more than
        reach_yd, and where the walker before sent it back through path[i], swung and struck once (still /
        no_progress) before planning again from where it stood, the index now goes on to the leg it stands by
        (test_gaps: the zigzag slope). -> the index to go on from."""
        if i >= len(path) - 1:
            return i
        for k in (i - 1, i):
            if k >= 0 and seg_near(mp, path[k], path[k + 1])[0] <= reach:
                return i
        along = d3(path[i], path[i + 1])
        for j in range(i + 1, len(path) - 1):
            if along > ahead:
                break
            off, into = seg_near(mp, path[j], path[j + 1])
            if off <= reach and along + into <= ahead:
                return j
            along += d3(path[j], path[j + 1])
        return i

    def _fly(self, v, mem, mp, seg, now):
        c, f = self.cfg, self.f
        node = (seg.get("info") or {}).get("node")
        dest = (seg.get("to") or {}).get("name")
        if not isinstance(node, int):
            return self._stop(f"第 {seg.get('n')} 段飞行没有目的地航点编号")
        alive = [n for n, m in mem.items() if m.get("life") == ALIVE]
        if f["stage"] == "find":
            try:
                fms = self.deps.flight_masters(self.main) or []
            except Exception as e:  # noqa: BLE001
                return self._stop(f"查不到飞行管理员：{str(e)[:160]}")
            fms = [x for x in fms if pt(x.get("pos")) and x.get("id") and d3(pt(x["pos"]), mp) <= c["fm_near_yd"]]
            if not fms:
                return self._stop(f"{self.main} 附近 {c['fm_near_yd']:.0f} 码内没看到飞行管理员（采集的视野里没有）")
            fm = min(fms, key=lambda x: d3(pt(x["pos"]), mp))
            f.update(stage="gather", fm={"id": str(fm["id"]), "pos": pt(fm["pos"]), "name": fm.get("name")}, t0=now)
            self.log("fly_master", id=f["fm"]["id"], name=f["fm"]["name"], pos=r1(f["fm"]["pos"]))
        fm = f["fm"]
        if f["stage"] == "gather":
            out = []
            for n in alive:
                p = pt(mem[n].get("pos"))
                if p is None or d3(p, fm["pos"]) > c["fm_gather_yd"] + 0.5:
                    out.append(n)
                    if now - f["sent"].get(n, -1e9) >= c["resend_s"] + 1 and not self._held(n):
                        f["sent"][n] = now
                        try:
                            self._call(n, "move_to", x=fm["pos"][0], y=fm["pos"][1], z=fm["pos"][2])
                        except Exception:  # noqa: BLE001  logged; again later
                            pass
            if out:
                if now - f["t0"] > c["gather_max_s"]:
                    return self._stop(f"{'、'.join(out)} {c['gather_max_s']:.0f} 秒没走到飞行管理员旁边")
                return self._wait("gather", "走到飞行管理员旁边：" + "、".join(out))
            if self.wait and self.wait[0] == "gather":
                self.wait = None
            if any(self._held(n) for n in alive):
                return                     # the collector backs off: each round (flight_map, fly) goes to all five in
            #                                one tick, once every member's spacing allows it, on that tick's view
            missing = []
            fk = str((seg.get("from") or {}).get("key") or "")
            here = int(fk[2:]) if fk.startswith("f:") and fk[2:].isdigit() else None
            busy0 = self.busy_retries
            for n in (alive if not f.get("mapped") else []):
                try:
                    r = self._call(n, "flight_map", patient=True, target=fm["id"])
                except Exception as e:  # noqa: BLE001
                    return self._stop(self.stop_req or f"{n} 的 flight_map 失败：{str(e)[:160]}")
                ids = node_ids(r) | ({here} if here is not None else set())   # flight_map discovers this one
                self._learn(n, ids, None if node in ids else node)
                if node not in ids:
                    missing.append(n)
            if not f.get("mapped"):
                self._save_nodes()
            if missing:
                why = (f"{'、'.join(missing)} 不能从这里飞到 {dest}（flight_map 里没有航点 {node}：没开过，"
                       f"或者没有直飞航线）")
                if self.replans >= c["max_replans"]:
                    return self._stop(why + f"；已经重新规划 {self.replans} 次")
                self.busy = "重新规划路线"
                try:
                    plan = self.make_plan(self.req["to"], avoid=self.req.get("avoid"), allow=self.req.get("allow"),
                                          ignore_danger=self.req.get("ignore_danger"),
                                          avoid_zones=self.req.get("avoid_zones"))
                finally:
                    self.busy = None
                if not plan.get("ok"):
                    return self._stop(why + f"；避开没开过的航点重新规划也不行：{plan.get('error')}")
                self.replans += 1
                self.log("replan", why=why, lacking=self.lacking(), total_s=plan.get("total_s"),
                         segments=[seg_brief(x, i) for i, x in enumerate(plan.get("segments") or [])])
                self.plan, self.segments, self.seg_i = plan, list(plan.get("segments") or []), 0
                self._eta()
                return self._begin_segment()
            if self.busy_retries != busy0:
                # a flight_map waited out the server (review busy-retry follow-up: the fly loop ran on a view seconds
                # old: a stop asked for, a member hit meanwhile): every member can fly there; fly on the next tick,
                # after its fresh view passed the stop / fight / gathering checks
                f["mapped"] = True
                self.log("fly_recheck", why="flight_map 等过服务器忙：下一轮按新的读数再起飞")
                return
            if any(self._held(n) for n in alive):
                f["mapped"] = True         # the backoff: the flies on a later tick, all five together (see above)
                return
            flown = []
            for n in alive:
                try:
                    self._call(n, "fly", target=fm["id"], destination=node)
                except Exception as e:  # noqa: BLE001
                    f["stage"] = "air" if flown else f["stage"]   # a halt now would not reach the ones in the air
                    return self._stop(f"{n} 起飞失败：{str(e)[:160]}"
                                      + (f"（{'、'.join(flown)} 已经起飞了，队伍分开了）" if flown else ""),
                                      split=bool(flown))
                flown.append(n)
            f.update(stage="air", flew_t=now, members=flown)
            self.log("fly", to=dest, node=node, members=flown)
            return
        if f["stage"] == "air":
            up = {n for n in alive if mem[n].get("flying")}
            f["air"] |= up
            takeoff = max(c["takeoff_max_s"], 2 * float(v.get("status_s") or 1) + 2)
            if now - f["flew_t"] > takeoff and set(alive) - f["air"]:
                down, gone = sorted(set(alive) - f["air"]), sorted(f["air"])
                return self._stop(f"{'、'.join(down)} 没有起飞" + (f"，{'、'.join(gone)} 已经在天上，队伍分开了" if gone else ""),
                                  split=bool(gone))
            if set(alive) <= f["air"] and not up:
                self.log("landed", at=r1(mp), after_s=round(now - f["flew_t"], 1))
                return self._next()
            if now - f["flew_t"] > max(c["flight_max_s"], 1.5 * float(seg.get("seconds") or 0) + 60):
                return self._stop("飞了很久还没落地")
            self.wait = ("air", f"飞往 {dest}")

    # --- rides: the Deeprun Tram, boats ----------------------------------------------------------------------------
    def _cars(self, mem, kinds):
        """Every transport of these types the members' looks list, by id (the first sighting)."""
        out = {}
        for m in mem.values():
            for t in m.get("transports") or []:
                p = pt(t.get("pos"))
                if p is not None and t.get("id") is not None and t.get("type") in kinds:
                    out.setdefault(str(t["id"]), dict(t, pos=p))
        return out

    def _resend(self, n, to, now):
        """move_to `to` again once resend_s + 1 passed since the last one (r["sent"]) and he is not held -> True when
        it went out (extra fix round item 2: the last resort's line says who got it)."""
        r = self.r
        if now - r["sent"].get(n, -1e9) >= self.cfg["resend_s"] + 1 and not self._held(n):
            r["sent"][n] = now
            try:
                self._call(n, "move_to", x=round(to[0], 2), y=round(to[1], 2), z=round(to[2], 2))
                return True
            except Exception:  # noqa: BLE001  logged; again later
                pass
        return False

    def _board(self, alive, car, now, **extra):
        """All not yet aboard board this car in one tick. -> the ones that failed. extra: more fields of the board
        line (carried: those the ship docked around, small-3 item 1)."""
        r, failed = self.r, []
        for n in alive:
            if n in r["boarded"] or self._wet(n):        # (the guards' one: follow-up 2 item 3)
                continue
            try:
                self._call(n, "board_transport", id=str(car["id"]))
                r["boarded"].add(n)
                r.setdefault("on_t", {})[n] = now          # small-3 item 2: judged on deck settle s from here
            except Exception:  # noqa: BLE001  logged
                failed.append(n)
        if r["boarded"] and r["car"] is None:
            r["car"], r["origin"], r["t_board"] = str(car["id"]), car["pos"], now
        self.log("board", car=str(car["id"]), name=car.get("name"), at=r1(car["pos"]), members=sorted(r["boarded"]),
                 failed=failed or None, departs_in_sec=car.get("departs_in_sec"),
                 **{k: x for k, x in extra.items() if x is not None})
        return failed

    def _wait_point(self, seg, prev_w):
        """Boat: where on land the party waits when someone went on deck too early: ship_wait_yd (2-D) back from the
        pier point along the walk that led there (its path_plan route), else towards that walk's start. None when
        neither is known. (The pier point is on the water under a docked ship: 2026-12-08 Menethil, a deck step
        32 yd from it.) The walk that leads to a ship's pier ends there now (_ship_wait_cut): its point is taken
        as it is (_begin_segment)."""
        yd = self.cfg["ship_wait_yd"]
        pier = pt((seg.get("from") or {}).get("pos"))
        if pier is None:
            return None
        back = list(reversed((prev_w or {}).get("path") or (prev_w or {}).get("last_path") or []))
        prev = self.segments[self.seg_i - 1] if self.seg_i > 0 else {}
        frm = pt((prev.get("from") or {}).get("pos"))
        hit = self._ring(pier, [pier] + back + ([frm] if frm is not None else []), yd)
        return hit[0] if hit else None

    @staticmethod
    def _ring(pier, pts, yd):
        """The first point yd (2-D) from the pier going along pts (from the pier backwards) -> (point, k): it lies on
        pts[k]-pts[k+1], halved towards the ring; None when pts never get that far."""
        for k, (a, b) in enumerate(zip(pts, pts[1:])):
            if danger_mod.d2(b, pier) >= yd:                # crosses the ring on a-b: halve towards it
                lo, hi = 0.0, 1.0
                for _ in range(30):
                    mid = (lo + hi) / 2
                    if danger_mod.d2(lerp(a, b, mid), pier) >= yd:
                        hi = mid
                    else:
                        lo = mid
                return lerp(a, b, hi), k
        return None

    @staticmethod
    def _ship_seg(seg):
        """A boat segment by ship. A zeppelin's (route's transport name says 飞艇 / zeppelin: Horde only, its pier
        point is beside a tower top in the air, no water) keeps the ways from before small-3 item 1."""
        if not seg or seg.get("kind") != "boat":
            return False
        name = str((seg.get("info") or {}).get("transport") or "")
        return "飞艇" not in name and "zeppelin" not in name.lower()

    def _ship_wait_cut(self, seg, mp):
        """small-3 item 1 (Supervisor msg_e1fbdb931e51 / msg_62793c5505ad): the walk that leads to a ship's pier ends
        at the land wait point, ship_wait_yd (2-D) back from the pier point along its path_plan route (_wait_point's
        point), never at the pier point (2026-12-10 02:08 Auberdine: on the water where the ship docks; it docked
        around the waiting party at 02:09:36 and two of them rode under its deck, their breath draining). Once a walk,
        on its first final path: the path ends there (a crossing on the path's last leg, beyond its end towards the
        pier: at the path's end, a route point), the walk's target and tolerance (SHIP_WAIT_TOL_YD) with it, so its
        steps never go past it; a re-plan (a fight, a strike) walks to it. A route from here that never gets
        ship_wait_yd from the pier (the main within it already): as before (the pier, tolerance 40, the wait point
        _wait_point finds towards the walk's start), logged ("inside")."""
        w = self.w
        nxt = self.segments[self.seg_i + 1] if self.seg_i + 1 < len(self.segments) else None
        if w.get("ship_wait") is not None or not w["final"] or not self._ship_seg(nxt):
            return
        pier = pt((nxt.get("from") or {}).get("pos"))
        if pier is None:
            return
        if self._dock_wet_cut(nxt, pier, mp):
            return
        path, yd = w["path"], self.cfg["ship_wait_yd"]
        hit = self._ring(pier, [pier] + list(reversed(path)), yd)
        if hit is None:
            w["ship_wait"] = {"at": None, "how": "inside"}
            self.log("ship_wait", how="inside", pier=r1(pier), main=r1(self._real(mp)), yd=yd)
            return
        wp, k = hit
        keep = len(path) - 1 - k                       # path[keep]: the crossing leg's end away from the pier
        cut = list(path) if k == 0 else path[:keep + 1] + [wp]
        wp = list(cut[-1])
        # the route's rest from the wait point to the pier point (fix round item 2: the walk back from a dry point)
        rest = [wp] + [list(q) for q in path[keep + 1:]] if k else [wp]
        rest_yd = sum(d3(a, b) for a, b in zip(rest, rest[1:])) + d3(path[-1], pier)
        w.update(path=cut, target=wp, tol=SHIP_WAIT_TOL_YD, last_path=cut, i=min(int(w.get("i") or 0), len(cut) - 1))
        w["ship_wait"] = {"at": wp, "how": "route", "rest_yd": round(rest_yd, 1)}
        self.log("ship_wait", how="route", at=r1(wp), pier=r1(pier), pier_yd=round(d2(wp, pier), 1), yd=yd,
                 main=r1(self._real(mp)), rest_yd=round(rest_yd, 1))

    def _dock_wet_cut(self, nxt, pier, mp):
        """Walking into the sea at a pier nobody measured (wow commander 2026-12-13 msg_321817d0bb96 / msg_daeb828f71f6:
        13:20 to Refuge Pointe the walk's end was route's d:292:21 Theramore dock, the ship's own stop at
        (-4016.4, -4740.6, 0.0) on the water; path_plan's route left the bank for the shore water instead of the
        jetty, all five went in, Coral Shark stopped them there). The pier point is a ship's stop (within
        DOCK_STOP_YD, 2-D, of a ship_dock_s stop: route has no dock_points entry for it, a measured point lies
        on the planks, Auberdine's 13.7 yd away) and the route gets down to the sea before ship_wait_yd from it (a
        checkpoint, not within DOCK_START_YD of the main, more than DOCK_WET_DZ below the stop's z: the stop lies on
        the surface, a route point under it is on the sea floor; a beach at the surface's height is walked): the walk ends at the checkpoint before (the last dry one; the main where it stands when the
        first is wet), and there the move stops, handed back to the executor (board_transport reaches no deck
        from beyond ship_board_yd, every way on from there leads through the water). ignore_water: as before.
        -> True when it cut (w["ship_wait"] how "dry_cut", w["dock_stop"] the stop text), else False."""
        w, c = self.w, self.cfg
        if (self.req or {}).get("ignore_water"):
            return False
        if not any(d2(e["at"], pier) <= DOCK_STOP_YD for e in c.get("ship_dock_s") or []):
            return False                                # a measured pier point (route dock_points): as before
        path, level = list(w["path"]), pier[2] - DOCK_WET_DZ
        k = next((i for i, q in enumerate(path) if q[2] < level and d2(q, mp) > DOCK_START_YD), None)
        if k is None:
            return False                                # dry all the way: the wait point as before
        if d2(path[k], pier) <= c["ship_wait_yd"]:
            return False                                # wet only within the wait ring: the wait point is before it
        dry = list(path[k - 1]) if k else [float(x) for x in mp]
        cut = [list(q) for q in path[:k]] or [dry]
        w.update(path=cut, target=dry, tol=SHIP_WAIT_TOL_YD, last_path=cut, final=True,
                 i=min(int(w.get("i") or 0), len(cut) - 1))
        w["ship_wait"] = {"at": dry, "how": "dry_cut"}
        name = (nxt.get("from") or {}).get("name") or "码头"
        wet, pier_yd = path[k], round(d2(dry, pier))
        w["dock_stop"] = (f"停下：{name} 的码头点是船在水上的停靠点 {r1(pier)}（route 没有实测的栈桥点），规划的路线在 "
                          f"{r1(wet)} 下到水里（z {wet[2]:.1f}，水面约是停船点的 z {pier[2]:.1f}）；队伍停在最后一个干燥的路点 "
                          f"{r1(dry)}，离停船点 {pier_yd} 码，从这里上不了船（board_transport 最远 {c['ship_board_yd']:g} 码）。"
                          f"请手动走栈桥上船，或在 route/config.json 的 dock_points 配上实测的栈桥点；"
                          f"确实要走这条路就带 ignore_water: true 重新出发")
        self.log("dock_wet", at=r1(dry), wet=r1(wet), pier=r1(pier), pier_yd=pier_yd, level_z=round(level, 1),
                 main=r1(self._real(mp)), name=name)
        self.log("ship_wait", how="dry_cut", at=r1(dry), pier=r1(pier), pier_yd=pier_yd, yd=c["ship_wait_yd"],
                 main=r1(self._real(mp)))
        return True

    def _track_dry(self, mm):
        """small-3 item 1: on the walk to a ship's pier, the last checkpoint of its path_plan route where the main was
        not swimming (w["dry_pt"] {"at", "t"}): of the checkpoints up to the one it walks to, the last one within
        reach_yd across and DRY_DZ_YD up or down of where it stood when its status last said not swimming
        (self.main_dry, W6a item 1 a); an earlier one is kept while no newer one qualifies."""
        w, d = self.w, self.main_dry
        nxt = self.segments[self.seg_i + 1] if self.seg_i + 1 < len(self.segments) else None
        path = w.get("path")
        if not path or not d or d.get("map") is None or d.get("map") != mm.get("map") or not self._ship_seg(nxt):
            return
        if (w.get("dry_pt") or {}).get("t") == d["t"]:
            return
        i = min(int(w.get("i") or 0), len(path) - 1)
        near = [k for k in range(i + 1) if d2(path[k], d["pos"]) <= self.cfg["reach_yd"]
                and abs(path[k][2] - d["pos"][2]) <= DRY_DZ_YD]
        if near:
            w["dry_pt"] = {"at": list(path[near[-1]]), "t": d["t"]}

    def _land_check(self, v, mem, mp, now):
        """small-3 item 1, once a dock stage of a ship while nobody is on deck: the main standing at the wait point in
        the water (a fresh status, read since the dock stage began, says swimming: a route along the shore water, as
        2026-12-10 02:07:30-02:08:08 Auberdine, where the wait point lay too), or no wait point known (_wait_point
        None) -> the last dry route point of the walk there (r["dry"], _track_dry) becomes the wait point when it is
        within DRY_MAX_YD (2-D) of the pier and the walk from it back to the pier point takes less than half the time
        the ship waits docked there (_dry_walk, _dock_s; Supervisor msg_09bdbef6c2cc: farther or slower, the party
        would miss every ship from there): the main walks there, the others gather on the main as before
        (_stay_on_land). No such point: as before (the wait point in the water, or where the walk ended), the deck
        check (_deck_check) is what fixes a ship that docks around them. One ship_wait line says which, with the
        walk's yards and seconds and the docked time used (dock_s, dock_from)."""
        r = self.r
        if r.get("land_checked"):
            return
        mm = mem.get(self.main) or {}
        land = r.get("land")
        if land is not None:
            if d3(mp, land) > 12.0 or self._air(mm) is None:
                return                                   # not there, or no fresh status: a later tick
            if num(v.get("ts"), now) - num(mm.get("status_age_s"), 0.0) < r["t0"]:
                return                                   # read before the dock stage began (status is a tick late)
            r["land_checked"] = True
            if not mm.get("swimming"):
                return                                   # on land, as planned
            why = "wet"
        else:
            r["land_checked"] = True
            why = "unknown"
        seg = self.segments[self.seg_i]
        pier = pt((seg.get("from") or {}).get("pos"))
        dry = (r.get("dry") or {}).get("at")
        dry_yd = round(d2(dry, pier)) if dry is not None and pier is not None else None
        dock_s, dock_from = self._dock_s(seg)
        walk = self._dry_walk(dry, pier, mm) if dry_yd is not None else {}
        no = ("none" if dry_yd is None else "far" if dry_yd > DRY_MAX_YD
              else "slow" if walk["walk_s"] >= dock_s / 2.0 else None)
        info = dict(pier=r1(pier), dry_yd=dry_yd, cap_yd=DRY_MAX_YD, dock_s=dock_s, dock_from=dock_from, **walk)
        if no is None:
            self._to_dry(list(dry), "dry", land if land is not None else list(mp), why=why, main=r1(mp), **info)
        else:
            self.log("ship_wait", how="wet" if why == "wet" else "none", why=why, no=no, at=r1(land), dry=r1(dry),
                     main=r1(mp), **info)

    def _to_dry(self, at, how, was, **log):
        """The wait point moves to `at`, a dry route point of the walk (how "dry": _land_check; "all_off": after the
        last resort): the main walks there (_stay_on_land), the others gather on it. was: where the party waited
        (the wait point, or where the main stood): the next wait after one ship missed from there (_dry_miss)."""
        r = self.r
        r.update(land=list(at), land_how="dry", land_was=list(was), dock_prev=None, dry_ship=None)
        self.log("ship_wait", how=how, at=r1(at), was=r1(was), **log)

    def _dry_walk(self, dry, pier, mm):
        """The walk from a dry route point back to the pier point (Supervisor msg_09bdbef6c2cc): from it to its nearest
        point on the walk's route there (r["walk_path"]), along that route to its end, then the route's rest from the
        wait point to the pier point (r["pier_rest"], _ship_wait_cut; else the straight line from the route's end);
        the straight line when no route is known (route false). On land at RUN_YD_S up to where the main last stood
        not swimming (self.main_dry on its map, within reach_yd of the route), the rest at SWIM_YD_S (the water, or
        not known: past the wait point nobody walked) -> {walk_yd, land_yd, walk_s, route}."""
        r = self.r
        path = r.get("walk_path") or []
        land = 0.0
        if not path:
            walk = d3(dry, pier)
        else:
            rest, off = route_rest(path, dry)
            tail = r.get("pier_rest")
            walk = off + rest + (d3(path[-1], pier) if tail is None else float(tail))
            d = self.main_dry
            if d and d.get("map") is not None and d.get("map") == mm.get("map"):
                rest_d, off_d = route_rest(path, d["pos"])
                if off_d <= self.cfg["reach_yd"] and rest_d < rest:
                    land = off + rest - rest_d
        return {"walk_yd": round(walk, 1), "land_yd": round(land, 1),
                "walk_s": round(land / RUN_YD_S + (walk - land) / SWIM_YD_S, 1), "route": bool(path)}

    def _dock_s(self, seg):
        """How long a ship waits docked at this boat segment's pier (Supervisor msg_09bdbef6c2cc): the ship_dock_s
        entry for its stop (its at within ship_near_yd, 2-D, of the pier point; one of the segment's path, route's
        info.path, first, then the nearest), else ship_dock_default_s (the shortest known) -> (seconds, from:
        "<path> <name>" or "default")."""
        pier = pt((seg.get("from") or {}).get("pos"))
        path = (seg.get("info") or {}).get("path")
        near = [e for e in self.cfg.get("ship_dock_s") or []
                if pier is not None and d2(e["at"], pier) <= self.cfg["ship_near_yd"]]
        if near:
            e = min(near, key=lambda e: (e.get("path") != path, d2(e["at"], pier)))
            return float(e["s"]), f"{e.get('path')} {e.get('name') or ''}".strip()
        return float(self.cfg["ship_dock_default_s"]), "default"

    def _ship_miss(self, car, docked, alive, mem, age):
        """A ship of ours docking (seen not docked, then docked: one ship_docked line with how long it stays and
        who stands how far from its deck, also wet ones) and then sailing (or out of sight) with nobody boarded while
        someone stands beyond ship_board_yd of where it docked is one missed (a ship_missed line; all within reach:
        the deck rules' own wait, on deck too early and the like, not a miss). ship_miss_max of them -> the stop, its why saying why (wow commander 2026-12-13
        msg_d1db4d622828: Rut'theran, the ship came and went, the five 60 yd off and the wait went on). -> the stop's
        result or None."""
        r, c = self.r, self.cfg
        seen = r.get("dock_seen")
        if docked and (seen is None or seen["car"] != str(car["id"])):
            left = car.get("departs_in_sec")
            left = round(left - age, 1) if isinstance(left, (int, float)) else None
            who = {n: {"yd": round(d3(pt(mem[n]["pos"]), car["pos"])) if pt(mem[n].get("pos")) else None,
                       **({"wet": True} if (mem[n] or {}).get("swimming") else {})} for n in alive}
            r["dock_seen"] = {"car": str(car["id"]), "name": car.get("name"), "left": left, "who": who,
                              "at": r1(car["pos"])}
            self.log("ship_docked", car=str(car["id"]), name=car.get("name"), at=r1(car["pos"]), departs_in_sec=left,
                     members=who)
            return None
        if seen is None or docked or r["boarded"] or r.get("stage") != "dock":
            return None
        r["dock_seen"] = None
        deck = pt(seen["at"])
        far = {}
        for n in alive:                               # where they stand as it sails (and how far at its docking)
            p = pt((mem.get(n) or {}).get("pos"))
            yd = round(d3(p, deck)) if p is not None and deck is not None else None
            if yd is None or yd > c["ship_board_yd"]:
                far[n] = {"yd": yd, "docked_yd": (seen["who"].get(n) or {}).get("yd"),
                          **({"wet": True} if (mem.get(n) or {}).get("swimming") else {})}
        if not far:
            return None   # all within reach of its deck: a wait of the deck rules (on deck too early ...), not a miss
        if r.get("handoff") or r.get("all_off") or r.get("all_off_check") or r.get("deck") or r["early_left"] \
                or r["carried"]:
            return None   # the deck rules are at work (a handoff, an all-off, someone on deck early, carried): theirs
        r["misses"] = r.get("misses", 0) + 1
        self.log("ship_missed", car=seen["car"], name=seen["name"], n=r["misses"], docked_left_s=seen["left"], far=far)
        if c["ship_miss_max"] and r["misses"] >= c["ship_miss_max"]:
            who = "、".join(f"{n} {x['yd']} 码{'（在水里）' if x.get('wet') else ''}" for n, x in far.items()) or "无"
            return self._stop(f"{seen['name'] or '船'} 靠岸 {seen['left'] if seen['left'] is not None else '?'} 秒又开走了，"
                              f"没人上去：离甲板超过 {c['ship_board_yd']:g} 码的有 {who}"
                              f"（等船点 {r1(r.get('land'))}）；交回执行者：走到码头上、船旁边等下一班，或改走别的路")
        return None

    def _dry_miss(self, car, docked):
        """Waiting at a dry route point (land_how "dry"): a ship of ours that docked since the party moved there (seen
        docking: not docked the tick before) and left (not docked, or out of sight) without them is one missed from
        there: the next wait is where the party waited before (r["land_was"]; Supervisor msg_09bdbef6c2cc / the fix
        round's item 2: not a second miss from the far point), the main walks back there (land_how "back")."""
        r = self.r
        if r.get("land_how") != "dry":
            return
        before, r["dock_prev"] = r.get("dock_prev"), docked
        if docked and before is False:
            r["dry_ship"] = str(car["id"])
        elif not docked and r.get("dry_ship") and not r["boarded"]:
            dry, back = r.get("land"), r.get("land_was")
            r.update(land=back, land_how="back", dry_ship=None)
            self.log("ship_wait", how="back", why="missed", at=r1(back), dry=r1(dry),
                     car=str(car["id"]) if car else None)

    def _carried(self, car, docked, flagged, flags, settle, now):
        """small-3 item 1: whom a ship docked around (2026-12-10 02:09:31-36 Auberdine: it came in over the party
        waiting where it docks; all five flagged on deck while it still moved in, Owenlight and Owenblade under its
        deck at z -2.2, their breath draining). A flag seen coming on while this ship (type ship) does not show
        docked and has not shown docked for settle s (a flag a tick or two late after a walk on deck just before it
        sailed is still a walk on deck, as before), or, once it took some of them while it came in, within settle s of
        its first docked reading at this stop (fix round, review-small3-20261210 item 6: the status is a tick or two
        late, so the last ones its hull took may show only once it shows docked; without one taken while it came in,
        such a flag is a walk on deck as before) -> r["carried"]. -> those of them the ship has not shown docked
        since: it is still coming in (_dock_ship waits for it to dock, then everyone boards with board_transport)."""
        r = self.r
        carried = r.setdefault("carried", {})
        for n in list(carried):
            if n not in flagged:
                carried.pop(n)
        if car is None or car.get("type") != "ship":
            return []
        seen, first = r.setdefault("docked_t", {}), r.setdefault("dock_from", {})
        cid = str(car["id"])
        last = seen.get(cid, -math.inf)
        if docked and now - last > settle:
            first[cid] = now                           # it docked (again): its first docked reading here
        came_in = docked and any(t < first[cid] for t in carried.values())   # some it took while it came in
        for n in flagged:
            if n not in carried and flags[n][1] == now and (
                    (not docked and now - last > settle) or (came_in and now - first[cid] <= settle)):
                carried[n] = now
        if docked:
            seen[cid] = now
            return []
        return sorted(n for n, t in carried.items() if seen.get(cid, -math.inf) < t)

    @staticmethod
    def _on_this(m, car, r):
        """His status says a transport carries him (the record's transport, status.transport.on) and, when the record
        gives its guid (transport_id), it is this ship's (car, else the one boarded: r["car"])."""
        if not m.get("transport"):
            return False
        tid = m.get("transport_id")
        want = str((car or {}).get("id") or r.get("car") or "")
        return tid is None or not want or str(tid) == want

    def _deck_check(self, v, mem, car, now, aboard, at_origin, sails_in=None):
        """small-3 item 2 (Supervisor msg_e1fbdb931e51 / msg_62793c5505ad): those counted aboard a ship (aboard), each
        once settle s after he came aboard (an accepted board_transport, r["on_t"], or his flag's change): wrong when a
        fresh status (water_status_max_s) says he swims or his breath drains, or he stands more than DECK_LOW_YD below
        the reference (the main's position on deck; while the main itself is wrong, the highest one who is right);
        under a fix, also when his flag shows him off it (a move that took him off the deck). at_origin (docked where
        they boarded, before it sails): board_transport again, DECK_FIX_S later still wrong move_to the reference (a
        real point on deck: where the main stands), the two in turn every DECK_FIX_S (deck_fix lines; deck_ok once he
        shows right); sails_in (its departs_in_sec less the reading's age) unknown or under DECK_FIX_S + settle +
        DECK_MOVE_MARGIN_S: board_transport only (review-small3-20261210 item 1: a move_to on a docked deck may step
        him off it, and his way back, the flag a tick or two late, settle s, then board_transport, must end before it
        sails). Else (it sails: move_to is refused aboard and moving, 12-10 02:09-02:12) nothing is sent; one
        whose breath drains gets one deck_breath line a ride, "船上 X 在水下掉气（剩 N 秒）" (the console shows it: main.js).
        A zeppelin (look type zeppelin): nothing, as before. Not docked yet where they boarded and still within
        ship_near_yd of it (on deck as it came in, the walk's old way): no line, the fix comes once it docked. One in
        the water beside the docked ship whose fixes' board_transport fail twice while his breath drains is handed to
        the guards (_handoff, follow-up 2 item 3): no fix to him any more on this ship, not under a fix. -> the names
        under a fix now."""
        r = self.r
        if car is not None:
            r["car_type"] = car.get("type")
        if r.get("car_type") != "ship":
            return []
        settle = 2.0 + 2.0 * float(v.get("status_s") or 1)
        flags, on_t, deck = r.get("flags") or {}, r.setdefault("on_t", {}), r.setdefault("deck", {})

        def since(n):
            return max(on_t.get(n, -math.inf), (flags.get(n) or (None, -math.inf))[1])
        judged = [n for n in aboard if now - since(n) >= settle and pt((mem.get(n) or {}).get("pos")) is not None]
        why = {}
        for n in judged:
            m, w = mem[n], []
            if self._air(m) is not None:
                # swimming never overrules "on this transport" (wow commander 2026-12-13 msg_fd89cb7e1b81: 08:06-08:07
                # Auberdine, all five boarded Serenity's Shore, their transport flag on, their status said swimming the
                # whole time; 15 fixes each, then everyone was sent off the deck and the ship sailed): with the flag on
                # (and its guid, when the record has one, this ship's) only a draining breath bar says he is under it
                if m.get("swimming") and not self._on_this(m, car, r):
                    w.append("swimming")
                b = m.get("breath")
                if isinstance(b, dict) and b.get("state") == "draining":
                    w.append("breath")
            if n in deck and not m.get("transport"):
                w.append("off")
            why[n] = w
        main_p = pt((mem.get(self.main) or {}).get("pos"))
        if self.main in aboard and main_p is not None and not why.get(self.main):
            ref_n, ref = self.main, main_p
        else:
            fine = [n for n in judged if not why[n]]
            ref_n = max(fine, key=lambda n: pt(mem[n]["pos"])[2], default=None)
            ref = pt(mem[ref_n]["pos"]) if ref_n else None
        fixing = []
        if at_origin:
            r["docked_seen"] = True
        # fix round item 4: the last resort's time (ALL_OFF_S, or less than a fix needs) once a trip: those wrong under
        # the deck get no fix now, all five leave this tick (_last_resort)
        leaving = (at_origin and r.get("all_off") is None and sails_in is not None
                   and (sails_in <= ALL_OFF_S or sails_in < DECK_FIX_S + settle + DECK_MOVE_MARGIN_S))
        for n in judged:
            p = pt(mem[n]["pos"])
            w = why[n] + (["low"] if ref is not None and n != ref_n and p[2] < ref[2] - DECK_LOW_YD else [])
            st = deck.get(n)
            if not w:
                if st is not None:
                    deck.pop(n)
                    (r.get("handoff") or {}).pop(n, None)   # back on deck by himself: no longer the guards'
                    self.log("deck_ok", member=n, after_s=round(now - st["since"], 1), tries=st["tries"], at=r1(p))
                continue
            if not at_origin:
                coming = (not r.get("docked_seen") and car is not None and r.get("origin") is not None
                          and d3(car["pos"], r["origin"]) <= self.cfg["ship_near_yd"])
                if coming:
                    continue                             # still coming in (on deck as it docks): the fix comes then
                cid = str((car or {}).get("id") or r.get("car"))
                if "breath" in w and n not in r.setdefault("deck_breath", set()) \
                        and not self._handed_here(n, cid, mem[n]):
                    r["deck_breath"].add(n)                  # (not one handed off at this stop and not aboard)
                    b = mem[n].get("breath") or {}
                    left = num(b.get("remaining_sec"), None)
                    age = num(mem[n].get("status_age_s"), 0.0) + self.view_age_s
                    self.log("deck_breath", member=n, left_s=round(max(0.0, left - age)) if left is not None else None,
                             why=w, at=r1(p), main_z=round(ref[2], 1) if ref is not None else None,
                             car=cid, state=(car or {}).get("state"))
                continue
            if st is None:
                st = deck[n] = {"since": now, "t": -math.inf, "tries": 0}
            st["why"], st["seen"] = w, now               # fix round item 4: what is wrong this tick (_last_resort)
            age = num(mem[n].get("status_age_s"), None)   # extra fix round item 1: this tick's status, when it was read
            st["aboard"] = bool(mem[n].get("transport"))
            st["age"] = age + self.view_age_s if age is not None else None
            st["read_t"] = num(v.get("ts"), now) - age if age is not None else None
            if self._handoff(n, st, w, v, mem, car, now, sails_in, p):
                continue                                 # follow-up 2 item 3: the guards' now, nothing from here
            # only low (no swimming, no breath draining, no off) with his flag on this ship: a lower level of the deck,
            # breathing; DECK_LOW_FIX_MAX fixes and no more (wow commander 2026-12-13 msg_081f0a7b4bc3: 14:01 Menethil,
            # Owenheal / Owenfrost / Owenblade at z 6.1, the main 7.7, 17 fixes each until it sailed, all fine aboard)
            # ... only less than DECK_LOW_CAP_YD low (wow commander 2026-12-13 msg_5fc309f1d59c: 17:05 Theramore Owenheal
            # 2.6 yd low, capped, came off the ship at Menethil 11 yd under water): lower than that, fixed as before
            if w == ["low"] and mem[n].get("transport") and st["tries"] >= DECK_LOW_FIX_MAX \
                    and ref is not None and ref[2] - p[2] < DECK_LOW_CAP_YD:
                if not st.get("low_capped"):
                    st["low_capped"] = True
                    self.log("deck_low_capped", member=n, tries=st["tries"], at=r1(p), ref=ref_n,
                             ref_z=round(ref[2], 1) if ref else None, low_yd=round(ref[2] - p[2], 1) if ref else None)
                continue
            fixing.append(n)
            # in the last resort's time no fix for one under the deck (aboard, swimming or his breath draining): the
            # leave waits for a status read after his last fix (_last_resort); one only low or off the deck still gets
            # board_transport (off the deck in the water beside it: back on it, not all five off)
            under = st["aboard"] and set(w) & {"swimming", "breath"}
            if now - st["t"] < DECK_FIX_S or self._held(n) or (leaving and under):
                continue
            late = sails_in is None or sails_in < DECK_FIX_S + settle + DECK_MOVE_MARGIN_S   # no time to come back
            how = "move" if st["tries"] % 2 and ref is not None and ref_n != n and not late else "board"
            st["t"], st["tries"] = now, st["tries"] + 1
            try:
                if how == "board":
                    self._call(n, "board_transport", id=str(car["id"]))
                else:
                    self._call(n, "move_to", x=round(ref[0], 2), y=round(ref[1], 2), z=round(ref[2], 2))
                err = None
            except Exception as e:  # noqa: BLE001  logged; the other one next time
                err = str(e)[:160]
            if how == "board":                           # follow-up 2 item 3: its effect judged by a status after it
                st["board_t"], st["board_seen"] = now, False
            self.log("deck_fix", member=n, how=how, why=w, n=st["tries"], at=r1(p),
                     to=r1(ref) if how == "move" else None, ref=ref_n, ref_z=round(ref[2], 1) if ref else None,
                     ok=err is None, error=err, sails_in=round(sails_in, 1) if sails_in is not None else None)
        return fixing

    def _handoff(self, n, st, w, v, mem, car, now, sails_in, p):
        """Follow-up 2 item 3 (review-small3-followup2-20261210 item 3, Supervisor msg_e1df68322981): the deck check's
        fallback for one in the water beside the docked ship whose board_transport does not take him back (the probe
        S: 8 of 8 runs sailed without him). Each board fix's effect is judged once, by the first status of a tick that
        is fresh (as in _under_deck: at most status_s + 1 s old with the view's age) and read after that
        board_transport (st["board_t"]: a late status shows how he stood before it, the probe B2): not aboard, one
        failed board more (st["miss"]); aboard, none (0). A move fix is no board: it neither counts nor clears. Two
        failed boards and this tick's fresh status says he is not aboard and his breath drains (why "breath") -> he is
        handed to the guards (they surface him: decide/trees/breath.py): r["handoff"][n] {"t", "car", "stop", "wet",
        "to", "moved"}, kept outside r["deck"] (the last resort empties that): one move_to to the walk's last dry
        checkpoint (r["dry"]; else the wait point r["land"], else _land_of) in this tick (again on a later one while
        the backoff holds it, until it went once: _handoff_move, also from the dock stage), one deck_handoff line (the
        console's key event 水下呼吸), and from
        then on this ship no board_transport, move_to, leave_transport or follow from the deck check; in the dock
        stage _stay_on_land, _approach, _board, _off_deck and the last resort's moves skip him while "wet" (until a
        fresh status read after the handoff says he does not swim: _handoff_dry). The last resort counts him as its
        trigger (why ["handoff"]: the other four leave in its time, once a trip, he gets nothing); used already, or no
        departs_in_sec: the ride stage's split rule stops the move once it sailed. Back on deck by himself (the
        deck check finds nothing wrong): deck_ok, the mark goes; aboard again by a fresh status read after the
        handoff, also under the deck: the mark goes too (_handoff_back, fix round 4 item 1). The mark is for this
        stop of this ship only ("stop": _stop_of; "car" cleared once it left: _ship_stops, fix round 4 item 3).
        -> True: he is the guards' (nothing more here)."""
        r = self.r
        hand = r.setdefault("handoff", {})
        cid = str(car["id"])
        mark = hand.get(n)
        if mark is not None and mark.get("car") == cid:
            # fix round 4 item 1 (review-small3-followup3-20261210 item 1): a fresh status read after the handoff says
            # he is aboard again (the hull took him back, on deck or under it): the handoff ends, the deck check (its
            # fixes, _under_deck, the last resort's leave) and deck_breath treat him as anyone aboard
            if self._handoff_back(n, st["aboard"], st["age"], st["read_t"], v, now, p, w):
                st["miss"] = 0
                return False
            self._handoff_move(n, mark, now)
            return True
        status_s = float(v.get("status_s") or 1)
        fresh = st["age"] is not None and st["age"] <= status_s + 1.0 and st["read_t"] is not None
        bt = st.get("board_t")
        if bt is not None and not st.get("board_seen") and fresh and st["read_t"] > bt:
            st["board_seen"] = True
            st["miss"] = 0 if st["aboard"] else st.get("miss", 0) + 1
        if st.get("miss", 0) < 2 or st["aboard"] or not fresh or "breath" not in w:
            return False
        to = (r.get("dry") or {}).get("at") or r.get("land") or self._land_of(car)
        to = list(to) if to is not None else None
        moved = False
        if to is not None:
            r["sent"].pop(n, None)
            moved = self._resend(n, to, now)
        hand[n] = {"t": now, "car": cid, "stop": self._stop_of(cid), "wet": True, "to": to, "moved": moved}
        b = mem[n].get("breath") or {}
        left = num(b.get("remaining_sec"), None)
        self.log("deck_handoff", member=n, boards=st["miss"], tries=st["tries"], why=w, at=r1(p), to=r1(to),
                 moved=moved, car=cid, left_s=round(max(0.0, left - st["age"])) if left is not None else None,
                 sails_in=round(sails_in, 1) if sails_in is not None else None,
                 then="all_off" if r.get("all_off") is None and sails_in is not None else "split")
        return True

    def _handoff_move(self, n, mark, now):
        """The handoff's one move_to to the shore (_handoff) again on a later tick while the backoff held it, until it
        went once: from the deck check's mark branch and from the dock stage (_dock_ship: fix round 4 item 2,
        review-small3-followup3-20261210 item 2: the last resort in the handoff's tick moves the party there, where the
        deck check no longer runs)."""
        if not mark["moved"] and mark["to"] is not None:
            self.r["sent"].pop(n, None)
            mark["moved"] = self._resend(n, mark["to"], now)

    def _handoff_back(self, n, aboard, age, read_t, v, now, at, why=None):
        """Fix round 4 item 1 (review-small3-followup3-20261210 item 1): the handoff of n ends once a fresh status of
        his (age, with the view's: at most status_s + 1 s) read after it (read_t) says he is aboard (transport on:
        the hull took him back, on deck or under it): the mark goes (one deck_handoff_back line), from then on the
        deck check (its fixes, _under_deck), the last resort's leave, the dock stage (_off_deck) and deck_breath treat
        him as anyone aboard (the guards stop aboard: decide/gate.py transport). -> True when it ended."""
        hand = (self.r or {}).get("handoff") or {}
        mark = hand.get(n)
        if mark is None or not aboard or age is None or age > float(v.get("status_s") or 1) + 1.0 \
                or read_t is None or read_t <= mark["t"]:
            return False
        hand.pop(n)
        self.log("deck_handoff_back", member=n, after_s=round(now - mark["t"], 1), at=r1(at), why=why or None,
                 car=mark.get("car"), wet=mark.get("wet"), stage=self.r.get("stage"))
        return True

    def _stop_of(self, cid):
        """Fix round 4 item 3 (review-small3-followup3-20261210 item 3): this stop of ship cid -> (cid, its number in
        r["stops"], _ship_stops; None before any count)."""
        return cid, (((self.r or {}).get("stops") or {}).get(cid) or {}).get("n")

    def _ship_stops(self, v, cars, now):
        """Fix round 4 item 3 (review-small3-followup3-20261210 item 3: a mark by the ship's id alone outlived the stop,
        the same ship's next stop gave him no fix, no deck_breath, the wait said 交给了守护): every ship's stops are
        counted, each tick of a ride segment (r["stops"][id] {"n", "t"}: a docked reading more than settle s after its
        last one starts the next stop). A handoff's mark is for its stop (mark["stop"], _handoff); once that ship left
        it (a reading of it not docked, none docked for settle s, or a docked one of a later stop) the mark's ship goes
        (mark["car"] None: no longer _handed, the deck check's mark branch or the wait text's; one deck_handoff_end
        line); "wet" stays (the dock stage skips him until he is out of the water: _handoff_dry), "stop" too (no
        deck_breath on the ride from that stop while he is not aboard: _handed_here)."""
        r = self.r
        settle = 2.0 + 2.0 * float(v.get("status_s") or 1)
        stops = r.setdefault("stops", {})
        for cid, car in cars.items():
            if car.get("state") == "docked":
                s = stops.setdefault(cid, {"n": 0, "t": -math.inf})
                if now - s["t"] > settle:
                    s["n"] += 1
                s["t"] = now
        for n, mark in (r.get("handoff") or {}).items():
            cid = mark.get("car")
            if cid is None:
                continue
            car, s = cars.get(cid), stops.get(cid) or {}
            if (car is not None and car.get("state") != "docked") or now - s.get("t", -math.inf) > settle \
                    or mark.get("stop") != (cid, s.get("n")):
                mark["car"] = None
                self.log("deck_handoff_end", member=n, car=cid, after_s=round(now - mark["t"], 1), wet=mark.get("wet"))

    def _handed_here(self, n, cid, m):
        """Deviation b (kept: Supervisor msg_314d55adc34e), fix round 4 items 1 and 3
        (review-small3-followup3-20261210): no deck_breath line for one handed to the guards at this stop of ship cid
        (mark["stop"]) whose status m says he is not aboard; one aboard again, or handed off at another stop, gets it
        as anyone."""
        mark = ((self.r or {}).get("handoff") or {}).get(n)
        return mark is not None and mark.get("stop") == self._stop_of(cid) and not m.get("transport")

    def _handed(self, car):
        """Those handed to the guards on this ship (_handoff), while it is docked: the last resort's trigger too. Only
        at the stop of the handoff: _ship_stops clears the mark's ship once it left (fix round 4 item 3)."""
        if car is None or car.get("state") != "docked":
            return []
        marks = ((self.r or {}).get("handoff") or {}).items()
        return sorted(n for n, mark in marks if mark.get("car") == str(car["id"]))

    def _wet(self, n):
        """Handed to the guards (_handoff) and no fresh status since says he is out of the water: nothing is sent to
        him in the dock stage (_handoff_dry)."""
        return bool((((self.r or {}).get("handoff") or {}).get(n) or {}).get("wet"))

    def _handoff_dry(self, v, alive, mem, now):
        """Follow-up 2 item 3: one handed to the guards is out of the water once a fresh status of his (at most
        status_s + 1 s old with the view's age) read after the handoff says he does not swim: from then on he gathers
        with the others as usual (one deck_handoff_dry line). Fix round 4 item 1 (review-small3-followup3-20261210
        item 1): such a status saying he is aboard (the hull took him back, also under the deck) ends the handoff
        (_handoff_back): the dock stage's leave goes to him as to anyone aboard (_off_deck)."""
        ts, fresh_s = num(v.get("ts"), now), float(v.get("status_s") or 1) + 1.0
        for n, mark in list(((self.r or {}).get("handoff") or {}).items()):
            m = mem.get(n) or {}
            age = num(m.get("status_age_s"), None)
            if n in alive and age is not None and self._handoff_back(n, bool(m.get("transport")), age + self.view_age_s,
                                                                     ts - age, v, now, pt(m.get("pos"))):
                continue
            if not mark.get("wet") or n not in alive or age is None or age + self.view_age_s > fresh_s \
                    or ts - age <= mark["t"] or m.get("swimming") is not False:
                continue
            mark["wet"] = False
            self.log("deck_handoff_dry", member=n, after_s=round(now - mark["t"], 1), at=r1(pt(m.get("pos"))))

    @staticmethod
    def _sails_in(car, age):
        """A docked car's departs_in_sec less the reading's age (`age` s old), None when the look gives none."""
        x = (car or {}).get("departs_in_sec")
        return x - age if isinstance(x, (int, float)) and not isinstance(x, bool) else None

    @staticmethod
    def _under_deck(st, on_t, now, status_s):
        """Extra fix round items 1 and 3 (review-small3-followup-20261210 items 1 and 3, Supervisor msg_2269fa712ca3):
        one member's deck check of this tick (st, _deck_check) says he is under the deck, the last resort's trigger:
        judged this tick; the status read this tick fresh (its age, with the view's, at most status_s + 1 s: the
        newest the collector's schedule gives) and read after his last fix (st["t"]) and after his accepted
        board_transport (on_t: a status read before it shows how he stood before it; the reviewer's probe B2, a
        status 6-8 s late after a fix that worked: 7 of 18 runs left the ship before); that status says he is aboard
        and swims or his breath bar drains (breath.state "draining": the direction of the bar as the game server gives
        it, the collector passes it on as it is, collector/record.py _breath; no two readings are compared:
        review-small3-followup2-20261210 item 4). His last fix at
        least 1 + status_s s ago (its effect shows in the status a tick late). DECK_LOW_YD below the main alone (a
        lower deck level, breathing: the probe LowDeck, 23 of 23 runs left before) or swimming beside it off the
        deck (the fix's board_transport takes him back; two that do not and his breath draining: _handoff) never."""
        age, read_t = num(st.get("age"), None), num(st.get("read_t"), None)
        return bool(st.get("seen") == now and st.get("aboard") and set(st.get("why") or ()) & {"swimming", "breath"}
                    and age is not None and age <= status_s + 1.0 and read_t is not None
                    and read_t > max(st["t"], num(on_t, -math.inf)) and now - st["t"] >= 1.0 + status_s)

    def _last_resort(self, v, alive, car, now, sails_in):
        """Fix round item 4 (Supervisor msg_cd24e1ad16cd, decision a): docked where they boarded, ALL_OFF_S s or less
        before it sails (or less than another fix needs: DECK_FIX_S + settle + DECK_MOVE_MARGIN_S), and someone the
        deck check judged wrong this tick is under the deck (_under_deck: extra fix round item 1, Supervisor
        msg_2269fa712ca3; DECK_LOW_YD below the main alone or only off the deck never) ->
        once a trip (r["all_off"]): all five leave_transport at once (also in the backoff, as every leave:
        msg_52ca00475b5e), this ship is not boarded again (skip_dock, its docking here), the next one is waited for at
        the walk's last dry checkpoint however far it is (r["dry"]: not bound by DRY_MAX_YD or the half docked time this
        once), all five get the move_to there in this tick, also one whose leave failed (extra fix round item 2); no
        dry checkpoint known: they still leave and wait on the pier (land_how "pier", item 4) ship_wait_yd off the ship
        towards the walk's start (off_to, _land_of: follow-up 2 item 1, Supervisor msg_0c11013bce27), all five get the
        move_to there and gather there (_stay_on_land); then the usual wait and board. One handed to the guards on this
        ship (_handoff, follow-up 2 item 3, Supervisor msg_e1df68322981) is a trigger too (why ["handoff"]): the others
        leave, he gets no leave and no move. One deck_leave line; the console's
        key event 水下呼吸 once the statuses show them off the ship settle s after it sailed (deck_all_off, _all_off_watch:
        extra fix round item 3, follow-up 2 item 2), the wait "船上 X 在甲板下掉气，开船前全员下船，等下一班" (_leave_text).
        Without departs_in_sec: nothing (when it sails is not known). -> the wrong ones' names when it went, else []."""
        r = self.r
        if r.get("all_off") is not None or sails_in is None or car is None or r.get("car_type") != "ship":
            return []
        status_s = float(v.get("status_s") or 1)
        settle = 2.0 + 2.0 * status_s
        if sails_in > ALL_OFF_S and sails_in >= DECK_FIX_S + settle + DECK_MOVE_MARGIN_S:
            return []
        on_t = r.get("on_t") or {}
        wrong = {n: list(st["why"]) for n, st in (r.get("deck") or {}).items()
                 if self._under_deck(st, on_t.get(n), now, status_s)}
        hand = [n for n in self._handed(car) if n in alive]   # follow-up 2 item 3: one the guards have counts too
        wrong.update({n: ["handoff"] for n in hand})
        if not wrong:
            return []
        r["all_off"] = now
        sent, failed = [], []
        for n in alive:
            r["early_left"][n] = now                       # their flags count again settle s after it (_dock_ship)
            if n in hand:
                continue                                   # not aboard, the guards': no leave, no move
            try:
                self._call(n, "leave_transport", now=True)
                sent.append(n)
            except Exception:  # noqa: BLE001  logged; the dock stage asks again while his flag shows (_off_deck)
                failed.append(n)
        cid, land0 = str(car["id"]), r.get("land")
        pier = pt((self.segments[self.seg_i].get("from") or {}).get("pos"))
        dry = (r.get("dry") or {}).get("at")
        dry_yd = round(d2(dry, pier)) if dry is not None and pier is not None else None
        off_to = None if dry is not None else self._land_of(car)
        off_yd = round(d2(off_to, car["pos"])) if off_to is not None else None
        r.update(stage="dock", t0=now, car=None, origin=None, t_board=None, off_since=None, boarded=set(), deck={},
                 on_t={}, carried={}, around=None, docked_seen=False, deck_breath=set(), approached=set(),
                 skip_dock=cid, land_checked=True)
        # extra fix round item 2 (review-small3-followup-20261210 item 2): the move_to off the ship to the next wait
        # goes to all five in this tick, also to one whose leave_transport failed (a move_to to a point off a docked
        # ship takes him off it: the server's words); no dry checkpoint known (item 4, Supervisor msg_2269fa712ca3 point
        # 4: they still leave, life first) the wait on the pier is ship_wait_yd off the ship towards the walk's start
        # (follow-up 2 item 1, review-small3-followup2-20261210 item 1, Supervisor msg_0c11013bce27: all five go there
        # and wait there, nobody is called back to the ship's side, where its hull takes them again)
        to = list(dry) if dry is not None else off_to
        moved = []
        for n in alive:
            if to is not None and n not in hand:
                r["sent"].pop(n, None)
                if self._resend(n, to, now):
                    moved.append(n)
        how = "dry" if dry is not None else "pier"
        self.log("deck_leave", members=sorted(wrong), why=wrong, sails_in=round(sails_in, 1), car=cid, sent=sent,
                 failed=failed or None, how=how, to=r1(to), dry_yd=dry_yd, moved=moved, off_to=r1(off_to),
                 off_yd=off_yd, handoff=hand or None)
        if dry is not None:
            self._to_dry(list(dry), "all_off", land0 if land0 is not None else list(dry), why="all_off",
                         pier=r1(pier), dry_yd=dry_yd)
        else:
            r.update(land=list(off_to) if off_to is not None else None, land_how="pier", land_was=None, dock_prev=None,
                     dry_ship=None)
            self.log("ship_wait", how="pier", why="all_off", at=r1(off_to), was=r1(land0), off_to=r1(off_to),
                     off_yd=off_yd, pier=r1(pier))
        # extra fix round item 3 (Supervisor msg_2269fa712ca3 point 3): the key event once the statuses show them off
        # the ship and nobody back on it settle s after it sailed (_all_off_watch, follow-up 2 item 2)
        r["all_off_check"] = {"t": now, "car": cid, "seen": {}, "off": set(), "still": None, "sail_t": None,
                              "line": dict(members=sorted(wrong), why=wrong, sails_in=round(sails_in, 1), car=cid,
                                           how=how, to=r1(to), dry_yd=dry_yd, off_yd=off_yd, failed=failed or None,
                                           handoff=hand or None)}
        return sorted(wrong)

    def _all_off_watch(self, v, alive, mem, car, now, final=False, aboard=()):
        """Extra fix round item 3 (review-small3-followup-20261210 item 3, Supervisor msg_2269fa712ca3 point 3), every
        dock-stage tick after the last resort's leave: each member's newest status read after the leave (fresh as in
        _under_deck: at most status_s + 1 s old) says whether he is off the ship (w["seen"]: aboard, when it was read).
        Follow-up 2 item 2 (review-small3-followup2-20261210 item 2, Supervisor msg_0c11013bce27): the watch goes on
        until the ship they left is gone from here (not docked here: it sailed) for settle s: then every one's newest
        status, read after it sailed, off the ship: one deck_all_off line ok true (the console's key event 水下呼吸, "开船前全员
        下船了", sail_s: how long after it sailed); else ok false, who still showed aboard (aboard) and whose status since
        it sailed never came (unseen). One a status read after the leave shows aboard (still, or again after he showed
        off: the hull took him back, retaken): the dock stage keeps sending him leave_transport and the move_to
        (_off_deck: also after a failed leave while this watch is on), a deck_leave_still line each time the set of
        those changes. The move stopping as it sails with some aboard, or all five riding the ship they left (final):
        ok false at once, aboard also those the dock stage counts aboard (aboard)."""
        r = self.r
        w = r.get("all_off_check")
        if not w:
            return
        ts, fresh_s = num(v.get("ts"), now), float(v.get("status_s") or 1) + 1.0
        w.setdefault("off", set())
        for n in alive:
            age = num((mem.get(n) or {}).get("status_age_s"), None)
            if age is not None and age + self.view_age_s <= fresh_s and ts - age > w["t"]:
                w["seen"][n] = (bool(mem[n].get("transport")), ts - age)
                if not w["seen"][n][0]:
                    w["off"].add(n)
        on = sorted(n for n in alive if (w["seen"].get(n) or (False,))[0])
        unseen = sorted(n for n in alive if n not in w["seen"])
        here = car is not None and str(car["id"]) == w["car"] and car.get("state") == "docked"
        if w["sail_t"] is None and not here:
            w["sail_t"] = now
        after = round(now - w["t"], 1)
        if on != w["still"]:
            w["still"] = on
            if on:
                self.log("deck_leave_still", members=on, unseen=unseen or None, after_s=after, car=w["car"],
                         sailed=w["sail_t"] is not None, retaken=sorted(set(on) & w["off"]) or None)
        settle = 2.0 + 2.0 * float(v.get("status_s") or 1)
        if not final and (w["sail_t"] is None or now - w["sail_t"] < settle):
            return
        r["all_off_check"] = None
        if not final:
            unseen = sorted(n for n in alive if n not in w["seen"] or w["seen"][n][1] <= w["sail_t"])
            if not on and not unseen:
                self.log("deck_all_off", ok=True, after_s=after, sailed=True, sail_s=round(now - w["sail_t"], 1),
                         **w["line"])
                return
        held = sorted(set(on) | set(aboard))
        self.log("deck_all_off", ok=False, after_s=after, sailed=w["sail_t"] is not None, aboard=held or None,
                 unseen=unseen or None, retaken=sorted(set(held) & w["off"]) or None, **w["line"])

    def _leave_text(self, wrong):
        r = self.r
        hand = set(((r.get("all_off_check") or {}).get("line") or {}).get("handoff") or ())
        under = [n for n in wrong if n not in hand]
        lead = "，".join(([f"船上 {'、'.join(under)} 在甲板下掉气"] if under else [])
                        + ([f"{'、'.join(sorted(hand))} 在船边水下上不了船（交给了守护）"] if hand else []))
        if r.get("land_how") != "pier":
            where = "等下一班"
        elif r.get("land") is not None:
            where = f"不知道岸上的点，在码头离船 {self.cfg['ship_wait_yd']:g} 码的地方等下一班"
        else:
            where = "不知道岸上的点，在码头原地等下一班"
        return f"{lead}，开船前{'其余的人' if hand and not under else '全员'}下船，{where}"

    def _fix_text(self, fixing, car=None):
        hand = self._handed(car)
        return ((f"；{'、'.join(fixing)} 在水下或甲板下：再 board_transport，不行就走到主力站的地方（开船前）"
                 if fixing else "")
                + (f"；{'、'.join(hand)} 在船边水下上不了船，交给了守护" if hand else ""))

    def _dock_ship(self, v, alive, mem, car, cars, mp, now, age, wait_max):
        """The dock stage of a ship. Reads every member's transport flag (status: a tick or two late) and when it last
        changed. Someone may be on deck before the party boards (they walked on it: the healer's and the mage's
        guards follow the main; 2026-12-08 04:15 Menethil, Supervisor: Owentank, Owenheal and Owenfrost rode to
        Auberdine and back, Owenlight and Owenblade stayed on the jetty).
          - docked, all within reach, time left: board; those whose flag has said "on deck" for settle s count as
            boarded, the others get board_transport (the board stage takes a flag that settles on for one whose
            board_transport failed);
          - docked, some beyond reach, time to walk them there (the farthest one's yards at run speed + settle) and
            board: they walk to ship_board_yd - 5;
          - else (no time, not docked, no ship): whoever's flag says on deck now leaves at once (review 2026-12-08:
            waiting settle s first let the main sail alone), those walking up go back to the wait point, all wait on
            land; sailing with some whose flag has said on deck for settle s (and who were not just told to leave)
            and the rest ashore: split stop; all five on board and sailing: ride."""
        r, c = self.r, self.cfg
        settle = self._track_flags(v, alive, mem, now)
        flags = r["flags"]
        flagged = [n for n in alive if flags[n][0]]
        stable = [n for n in flagged if now - flags[n][1] >= settle and now - r["early_left"].get(n, -1e9) >= settle]
        r["early"], r["shaky"] = stable, [n for n in flagged if n not in stable]
        docked = car is not None and car.get("state") == "docked"
        if not docked:
            r["skip_dock"] = None
        skip = docked and r.get("skip_dock") == str(car["id"])   # fix round item 4: the ship all five just left
        self._all_off_watch(v, alive, mem, car, now)   # extra fix round item 3: off it by a status read after it?
        self._handoff_dry(v, alive, mem, now)          # follow-up 2 item 3: one the guards have out of the water?
        for n, mark in list((r.get("handoff") or {}).items()):   # fix round 4 item 2 (review-small3-followup3-20261210
            if mark.get("wet") and n in alive:                 # item 2): the handoff's move_to to the shore the backoff
                self._handoff_move(n, mark, now)               # held in the last resort's tick goes from here, once
        missed = self._ship_miss(car, docked, alive, mem, age)   # 2026-12-13: a ship that sailed without us
        if missed:
            return missed
        self._dry_miss(car, docked)                    # fix round item 2: a ship missed from a dry wait point
        arriving = self._carried(car, docked, flagged, flags, settle, now)
        if arriving:                                   # small-3 item 1: it docks around them: wait until it docked
            if r.get("around") != arriving:
                r["around"] = arriving
                self.log("docked_around", members=arriving, car=str(car["id"]), name=car.get("name"),
                         at=r1(car["pos"]), state=car.get("state"))
            if now - r["t0"] > wait_max:
                return self._stop(f"等了 {wait_max:.0f} 秒没上船")
            self._wait("car", f"船靠岸时把 {'、'.join(arriving)} 带上了船：等它停稳，全员 board_transport 上船")
            return
        carried = set(r["carried"])                     # docked around them: they board like the rest (item 1)
        left = car.get("departs_in_sec") if car is not None else None
        left = left - age if isinstance(left, (int, float)) else None   # the reading is `age` s old
        need = c["min_board_ship_s"] + 0.2 * len(alive)    # the boards go out one after the other
        margin = min(c["ship_board_yd"] + 2.0, 40.0)
        far = [n for n in alive if car is not None and n not in flagged
               and (pt(mem[n].get("pos")) is None or d3(pt(mem[n]["pos"]), car["pos"]) > margin)]
        if docked and not skip and (left is None or left >= need):
            if not far:                                        # board: all of us on this one
                held = self._held_of([n for n in alive if n not in r["boarded"] and (n not in stable or n in carried)])
                if held:                                       # all board in one tick: once nobody is held
                    self._wait("car", self._held_text("船", held, left))
                    return
                walked = [n for n in stable if n not in carried]
                r["boarded"] |= set(walked)                    # walked on deck: no board_transport for them
                r["approached"] = set()
                self._board(alive, car, now, carried=sorted(carried & set(alive)) or None)
                aboard = carried & set(stable)
                if not r["boarded"] and aboard:                # all refused (already aboard): their flags count
                    r["boarded"] |= aboard
                    r.update(car=str(car["id"]), origin=car["pos"], t_board=now)
                if not r["boarded"]:                           # nobody got on: wait for the next one
                    r.update(car=None, origin=None)
                    self._wait("car", "没上去，等下一班船")
                    return
                r.update(stage="board" if set(alive) - r["boarded"] else "ride", t0=now, off_since=None)
                self._wait("ride", "上船" + (f"（{'、'.join(walked)} 已经在船上）" if walked else "")
                           + (f"（船靠岸时带上去的 {'、'.join(sorted(carried))} 也 board_transport 了一次）"
                              if carried else ""))
                return
            to_yd = max(5.0, c["ship_board_yd"] - 5.0)
            walk = max(max(0.0, d3(pt(mem[n]["pos"]), car["pos"]) - to_yd) for n in far
                       if pt(mem[n].get("pos")) is not None) if any(pt(mem[n].get("pos")) for n in far) else 0.0
            if left is None or left >= need + walk / RUN_YD_S + settle:
                self._approach(far, car, mem, now)             # time to walk them within reach and board
                r.setdefault("approached", set()).update(far)
                self._wait("car", "走近船：" + "、".join(far))
                return
        # this ship cannot take all of us now (or there is none): off the deck, everyone on land
        if car is not None and not docked and stable:
            rest = [n for n in alive if n not in stable]
            if rest:                                           # it sails with only some of the party
                self._all_off_watch(v, alive, mem, car, now, final=True, aboard=stable)
                self._stop(f"{'、'.join(stable)} 走上了船，船开了，{'、'.join(rest)} 还在码头：队伍分开了"
                           f"（船上的人到了对岸要 leave_transport 下船）", split=True)
                return
            self._all_off_watch(v, alive, mem, car, now, final=True, aboard=stable)
            r["boarded"] |= set(alive)                         # all five on board: ride it
            r.update(car=str(car["id"]), origin=car["pos"], t_board=now, stage="ride", t0=now, off_since=None)
            self.log("board", car=r["car"], name=car.get("name"), at=r1(car["pos"]), members=sorted(r["boarded"]),
                     failed=None, departs_in_sec=car.get("departs_in_sec"), walked_on=sorted(stable))
            self._wait("ride", "坐船（都已经在船上）")
            return
        if car is None and stable:                             # gone out of sight with some on board
            ships = sorted(cars.values(), key=lambda t: d3(t["pos"], mp))
            ship = ships[0] if ships and d3(ships[0]["pos"], mp) <= c["ship_near_yd"] else None
            rest = [n for n in alive if n not in stable]
            if rest:
                self._all_off_watch(v, alive, mem, car, now, final=True, aboard=stable)
                self._stop(f"{'、'.join(stable)} 在船上，{'、'.join(rest)} 还在码头：队伍分开了"
                           f"（船上的人到了对岸要 leave_transport 下船）", split=True)
                return
            if ship is not None:
                self._all_off_watch(v, alive, mem, car, now, final=True, aboard=stable)
                r["boarded"] |= set(alive)
                r.update(car=str(ship["id"]), origin=ship["pos"], t_board=now, stage="ride", t0=now, off_since=None)
                self.log("board", car=r["car"], name=ship.get("name"), at=r1(ship["pos"]),
                         members=sorted(r["boarded"]), failed=None, walked_on=sorted(stable))
                self._wait("ride", "坐船（都已经在船上）")
                return
        if docked and flagged and (skip or set(flagged) != set(alive)):   # whoever shows on deck now gets off it
            self._off_deck(flagged, car, now)          # (all five on deck: they stay and ride it once it sails;
            #                                            the ship all five just left: all off, item 4)
        fixing = (self._deck_check(v, mem, car, now, stable, at_origin=True, sails_in=left)   # small-3 item 2
                  if docked and not skip and flagged and set(flagged) == set(alive) else [])
        wrong = self._last_resort(v, alive, car, now, left) if fixing else []   # fix round item 4
        if wrong:
            return self._wait("car", self._leave_text(wrong))
        back = r.get("approached") or set()
        if back:                                               # no time left to walk up: back to the wait point
            land = r.get("land") or self._land_of(car)
            for n in sorted(back):
                if land is not None and not self._wet(n):
                    r["sent"].pop(n, None)
                    self._resend(n, land, now)
            r["approached"] = set()
        if not flagged and not r["boarded"] and not back:
            self._land_check(v, mem, mp, now)                  # small-3 item 1: the wait point in the water?
        self._stay_on_land(alive, mem, car, mp, now)
        if now - r["t0"] > wait_max:
            return self._stop(f"等了 {wait_max:.0f} 秒没上船")
        if car is None:
            self._wait("car", f"在码头等船（{(self.segments[self.seg_i].get('info') or {}).get('transport')}）"
                       + (f"；{'、'.join(flagged)} 显示在船上，等状态稳定" if flagged else ""))
            return
        self._wait("car", f"等船：{car.get('name') or car['id']} {car.get('state')}"
                   + (f"，{'、'.join(flagged)} 先上了船：先下来，等下一班" if docked and flagged else "")
                   + (f"，{'、'.join(far)} 还没到旁边" if far else "")
                   + (f"，{left:.0f} 秒后开" if left is not None else "") + self._fix_text(fixing, car))

    def _stay_on_land(self, alive, mem, car, mp, now):
        """Ship, waiting (no ship, or not this one): the others stay together where the walk ended (on the jetty;
        the pier point is on the water), never on a deck: once the main was on deck, or when its spot is within
        ship_wait_yd of a docked ship (its flag may not show yet), at the wait point on land. A wait point moved to
        the walk's last dry checkpoint (_land_check, small-3 item 1), or back from there after a ship missed from it
        (_dry_miss, fix round item 2): the main walks there first (again resend_s + 1 after its move while it is more
        than 3 yd off). After the last resort with no dry point known (land_how "pier", extra fix round item 4): the
        wait point is ship_wait_yd off the ship towards the walk's start (_last_resort's off_to, follow-up 2 item 1,
        review-small3-followup2-20261210 item 1, Supervisor msg_0c11013bce27): the main walks there as to a dry one, the
        others gather there, nobody is called back to the ship's side; that point not known either: the others stay
        with the main where it got off (none while its flag still shows it aboard). One the guards have (_wet,
        follow-up 2 item 3) gets nothing, the main neither."""
        r = self.r
        flags = r.get("flags") or {}
        main_deck = (flags.get(self.main) or (False, 0))[0] or self.main in r["early_left"]
        if r.get("land_how") in ("dry", "back", "pier") and not (flags.get(self.main) or (False, 0))[0] \
                and r.get("land") is not None and d3(mp, r["land"]) > 3.0 and not self._wet(self.main):
            self._resend(self.main, r["land"], now)    # (its flag: off a deck it left, too)
        if r.get("land_how") == "pier" and r.get("land") is None:   # no dry point, no off_to either (item 4)
            if (flags.get(self.main) or (False, 0))[0]:
                return                                 # the main still shows aboard: not on it
            land = mp                                  # the others stay with the main where it got off (on the pier)
        else:
            land = (r.get("land") or self._land_of(car)) if main_deck else mp
            if land is not None and car is not None and d3(land, car["pos"]) < self.cfg["ship_wait_yd"]:
                land = r.get("land") or self._land_of(car)
        if land is None:
            return
        for n in alive:
            p = pt(mem[n].get("pos"))
            if n != self.main and p is not None and not (flags.get(n) or (False, 0))[0] \
                    and n not in r.get("shaky", ()) and d3(p, land) > 12.0 and not self._wet(n):
                self._resend(n, land, now)

    def _track_flags(self, v, alive, mem, now):
        """Each member's transport flag and when it last changed (r["flags"]). -> settle s: how long a flag must stay
        the same to count (status shows it a tick or two late)."""
        flags = self.r.setdefault("flags", {})
        for n in alive:
            f = bool(mem[n].get("transport"))
            if n not in flags or flags[n][0] != f:
                flags[n] = (f, now)
        return 2.0 + 2.0 * float(v.get("status_s") or 1)

    def _land_of(self, car):
        """Without a wait point: ship_wait_yd from the ship towards the last walk's start."""
        cp = pt((car or {}).get("pos"))
        prev = self.segments[self.seg_i - 1] if self.seg_i > 0 else {}
        frm = pt((prev.get("from") or {}).get("pos"))
        if cp is None or frm is None or d3(frm, cp) <= 1.0:
            return None
        return lerp(cp, frm, min(1.0, self.cfg["ship_wait_yd"] / d3(frm, cp)))

    def _approach(self, far, car, mem, now):
        """A docked ship with time left: the far ones walk to ship_board_yd - 5 from it (a walk on deck is
        counted after it settles, then the rest board)."""
        cp, to_yd = car["pos"], max(5.0, self.cfg["ship_board_yd"] - 5.0)
        for n in far:
            p = pt(mem[n].get("pos"))
            if p is not None and d3(p, cp) > to_yd and not self._wet(n):   # (the guards' one: follow-up 2 item 3)
                self._resend(n, lerp(cp, p, to_yd / d3(p, cp)), now)

    def _off_deck(self, early, car, now):
        """Those on deck too early leave it while it is docked, then walk back to the wait point on land. After the
        last resort, while its watch is on (_all_off_watch, extra fix round item 3): the move_to also after a failed
        leave (a move_to off a docked ship takes him off it), and a line for that too."""
        r = self.r
        land = r.get("land") or self._land_of(car)
        watch = bool(r.get("all_off_check"))
        sent, failed, moved = [], [], []
        for n in early:
            gap = self.cfg["resend_s"] + 1
            if self.bo is not None:                        # in the backoff at least pace_s apart (review-lows1 5)
                gap = max(gap, num(self.bo.get("pace_s"), 3.0))
            if now - r["early_left"].get(n, -1e9) < gap or self._wet(n):   # (the guards' one: follow-up 2 item 3)
                continue                                   # a leave goes at once, also in the backoff (msg_52ca00475b5e)
            r["early_left"][n] = now
            try:
                self._call(n, "leave_transport", now=True)
                sent.append(n)
            except Exception:  # noqa: BLE001  logged: again later
                failed.append(n)
                if not watch:
                    continue
            if land is not None:
                r["sent"].pop(n, None)
                if self._resend(n, land, now):
                    moved.append(n)
        if sent or (watch and failed):
            self.log("off_deck", members=sent, car=str(car["id"]), to=r1(land) if land is not None else None,
                     **({"failed": failed or None, "moved": moved, "all_off": True} if watch else {}))

    def _astray(self, mem, alive, tram, mp):
        """_ride's station / dock / board stages: the alive ones flying, or not on the ride's map (the tram's
        tram_map; a ship's: the main's map) -> {name: why ("在飞行" / "在 map N")}."""
        want = self.cfg["tram_map"] if tram else (mem.get(self.main) or {}).get("map")
        out = {}
        for n in alive:
            m = mem[n]
            if m.get("flying"):
                out[n] = "在飞行"
            elif want is not None and m.get("map") is not None and m.get("map") != want:
                out[n] = f"在 map {m.get('map')}"
        return out

    def _split_maps(self, mem, alive):
        maps = {mem[n].get("map") for n in alive}
        return len(maps) > 1

    def _via_portal(self, seg, mp, portal):
        """path_plan's answer names a portal on the way (wow commander 2026-12-13 msg_e0b7776dcb3c: the server knows
        the triggers, {"area_trigger", "x", "y", "z", "radius", "lands_at": {x, y, z}}): this walk becomes a walk to
        the portal, a teleport link (_teleport) to where it lands, and a walk from there to this walk's end (planned
        there afresh). At most PORTAL_HOPS_MAX a move. -> True when spliced in, False (the stop as before) when the
        answer lacks a point or a landing, or the hops are used up."""
        try:
            at = [float(portal["x"]), float(portal["y"]), float(portal["z"])]
            la = portal["lands_at"]
            land = [float(la["x"]), float(la["y"]), float(la["z"])]
        except (KeyError, TypeError, ValueError):
            return False
        if self.portal_hops >= PORTAL_HOPS_MAX:
            return False
        self.portal_hops += 1
        frm, to = dict(seg.get("from") or {}), dict(seg.get("to") or {})
        m = to.get("map", frm.get("map"))
        name = f"传送门（area trigger {portal.get('area_trigger')}）"
        here = dict(frm, name=self.main, pos=[round(x, 2) for x in mp])
        door = {"key": "P", "kind": "link", "name": name, "map": m, "pos": at}
        landing = {"key": "L", "kind": "point", "name": f"{name}落点", "map": la.get("map", m), "pos": land}
        walk_to = {"n": 0, "kind": "walk", "from": here, "to": door, "yd": round(d3(mp, at)),
                   "seconds": round(d3(mp, at) / RUN_YD_S), "copper": 0, "basis": "portal",
                   "check": {"state": "verified", "detail": "path_plan 给出的传送门"}}
        ride = {"n": 0, "kind": "link", "from": dict(door), "to": landing, "seconds": 10, "copper": 0,
                "info": {"link": name, "type": "portal", "how": "path_plan 的 portal：走进去，传送到 lands_at"}}
        rest = dict(seg, **{"n": 0, "from": dict(landing), "check": {"state": "unknown",
                                                                      "detail": "传送落地后再 path_plan"}})
        rest["yd"] = round(d3(land, pt(to.get("pos")) or land))
        rest["seconds"] = round(rest["yd"] / RUN_YD_S)
        self.log("portal_route", n=self.seg_i + 1, area_trigger=portal.get("area_trigger"), at=r1(at),
                 lands_at=r1(land), hops=self.portal_hops)
        self.segments[self.seg_i:self.seg_i + 1] = [walk_to, ride, rest]
        for i, x in enumerate(self.segments):
            x["n"] = i + 1
        self._eta()
        self._begin_segment()
        return True

    @staticmethod
    def _left_behind(m, car):
        """His flag says aboard, but the ship (in view) is more than LEFT_BEHIND_YD from him: he did not move with it,
        the flag is stale (after a leave)."""
        p = pt((m or {}).get("pos"))
        return car is not None and p is not None and d3(p, car["pos"]) > LEFT_BEHIND_YD

    def _shore_of(self, at):
        """The ship_shore entry for a stop (its at within ship_near_yd, 2-D, of where the ship docked) -> its way off,
        the via points then the dry point, [[x, y, z], ...], or None (msg_4b37bf5b641e a, msg_fb7d28056e44)."""
        p = pt(at)
        if p is None:
            return None
        near = [e for e in self.cfg.get("ship_shore") or [] if d2(e["at"], p) <= self.cfg["ship_near_yd"]]
        if not near:
            return None
        e = min(near, key=lambda x: d2(x["at"], p))      # review-shore 8: the nearest entry, not the first
        return [[float(x) for x in q] for q in list(e.get("via") or []) + [e["dry"]]]

    @staticmethod
    def _skip_down(m, way, i):
        """review-shore 2 / 3: way point i lies under water below him (SHORE_ARRIVE_DZ or more lower) and is not the
        last: skipped when he breathes within SHORE_SKIP_YD (2-D) of it (a guard surfaced him: not back down), or when
        his bar drains with less than SHORE_AIR_S left (up instead: the next point)."""
        p, q = pt((m or {}).get("pos")), way[i]
        if p is None or i >= len(way) - 1 or q[2] > p[2] - SHORE_ARRIVE_DZ:
            return False
        b = (m or {}).get("breath")
        drains = isinstance(b, dict) and b.get("state") == "draining"
        if drains:
            left = b.get("remaining_sec")
            return isinstance(left, (int, float)) and left < SHORE_AIR_S
        return d2(p, q) <= SHORE_SKIP_YD

    @staticmethod
    def _dry_landed(m, dry):
        """Out of the water off the ship: his status says not swimming, no transport flag, and he stands at least as high
        as the dry point less SHORE_ARRIVE_DZ (a pier deck, not a stale reading under the hull; review-penalty 1)."""
        p = pt((m or {}).get("pos"))
        return (p is not None and (m or {}).get("swimming") is False and not (m or {}).get("transport")
                and p[2] >= dry[2] - SHORE_ARRIVE_DZ)

    @staticmethod
    def _reached(m, q, prev):
        """At way point q: within SHORE_ARRIVE_YD (2-D) and SHORE_ARRIVE_DZ in height, or, for a point straight up
        from the one before (a rise: the surface stops him below it), there and breathing."""
        p = pt((m or {}).get("pos"))
        if p is None or d2(p, q) > SHORE_ARRIVE_YD:
            return False
        if abs(p[2] - q[2]) <= SHORE_ARRIVE_DZ:
            return True
        rise = prev is not None and d2(prev, q) <= 1.0 and q[2] > prev[2]
        b = (m or {}).get("breath")
        return rise and p[2] > prev[2] + SHORE_ARRIVE_DZ and not (isinstance(b, dict) and b.get("state") == "draining")

    @staticmethod
    def _off_berth(p, berth):
        """No dry point known at this stop: OFF_BERTH_YD further from where the ship docked, straight away from it, at
        the water's surface (z of the berth + 1: a swimmer's move_to goes straight; msg_4b37bf5b641e c)."""
        dx, dy = p[0] - berth[0], p[1] - berth[1]
        d = math.hypot(dx, dy) or 1.0
        if d < 0.5:
            dx, dy, d = 1.0, 0.0, 1.0
        # (only swimmers get it, review-shore 4/5: the surface, not below a pier deck: max of his z and the berth's)
        return [p[0] + dx / d * OFF_BERTH_YD, p[1] + dy / d * OFF_BERTH_YD,
                max(p[2], berth[2]) + 1.0 if len(berth) > 2 else p[2]]

    def _ashore(self, alive, mem, now, shore=None):
        """After a ship's leave (wow commander 2026-12-13 msg_617efcead327: Owenfrost left the ship at Menethil into the
        water at z -12 and drowned): each one whose fresh status says he swims gets one move_to the nearest member who
        stands on dry ground (his own status: not swimming, not aboard), a real point; none known: nothing (his
        guard's A_breath surfaces him). One leave_ashore line."""
        dry = [(n, pt(mem[n]["pos"])) for n in alive if mem[n].get("swimming") is False and not mem[n].get("transport")
               and pt(mem[n].get("pos")) is not None]
        sent = {}
        for n in alive:
            m = mem[n]
            p = pt(m.get("pos"))
            if m.get("swimming") is not True or p is None or not (dry or shore):
                continue
            # msg_4b37bf5b641e b: nobody on dry ground -> the stop's dry point (ship_shore)
            k, q = min(dry, key=lambda x: d3(x[1], p)) if dry else ("ship_shore", shore)
            try:
                self._call(n, "move_to", x=round(q[0], 2), y=round(q[1], 2), z=round(q[2], 2))
                sent[n] = {"to": r1(q), "ref": k, "from": r1(p)}
            except Exception:  # noqa: BLE001  logged in _call; his guard surfaces him
                pass
        if sent or any(mem[n].get("swimming") is True for n in alive):
            self.log("leave_ashore", sent=sent or None, **({"shore": r1(shore)} if shore else {}),
                     wet=[n for n in alive if mem[n].get("swimming") is True] or None,
                     dry_known=[n for n, _ in dry] or None)

    def _landed(self, m, seg):
        """A member at a teleport link's b end: on its map, within TELEPORT_LAND_YD of it."""
        to = seg.get("to") or {}
        b, p = pt(to.get("pos")), pt((m or {}).get("pos"))
        return b is not None and p is not None and (to.get("map") is None or m.get("map") == to.get("map")) \
            and d3(p, b) <= TELEPORT_LAND_YD

    def _teleport(self, v, mem, mp, seg, now):
        """A teleport link (TELEPORT_TYPES; longmove/links.json or route/links.json, data, never code): everyone alive
        walks into its a end (move_to its point, again every resend_s + 1 s) until he stands at its b end
        (_landed); all through -> the next segment (one teleported line); not all within enter_max_s -> the stop."""
        c, r = self.cfg, self.r
        alive = [n for n, m in mem.items() if m.get("life") == ALIVE]
        entrance = pt((seg.get("from") or {}).get("pos"))
        if entrance is None or pt((seg.get("to") or {}).get("pos")) is None:
            return self._stop(f"第 {seg.get('n')} 段传送没有入口或落点坐标")
        out = [n for n in alive if not self._landed(mem[n], seg)]
        if not out:
            self.log("teleported", link=(seg.get("info") or {}).get("link"), after_s=round(now - r["t0"], 1),
                     at=r1(mp))
            return self._next()
        if now - r["t0"] > c["enter_max_s"]:
            return self._stop(f"{'、'.join(out)} {c['enter_max_s']:.0f} 秒没穿过传送"
                              f"（{(seg.get('info') or {}).get('link')}，入口 {r1(entrance)}）",
                              split=self._split_maps(mem, alive))
        for n in out:
            self._resend(n, entrance, now)
        return self._wait("enter", f"走进传送入口 {(seg.get('info') or {}).get('link')}：" + "、".join(out))

    def _ride(self, v, mem, mp, seg, now):
        c, r = self.cfg, self.r
        if r["kind"] == "teleport":
            return self._teleport(v, mem, mp, seg, now)
        alive = [n for n, m in mem.items() if m.get("life") == ALIVE]
        tram = r["kind"] == "tram"
        what = "车" if tram else "船"
        cars = self._cars(mem, ("tram",) if tram else ("ship", "zeppelin"))
        age = max(0.0, now - float(v.get("ts") or now))       # how old these readings are
        if not tram:
            self._ship_stops(v, cars, now)                     # fix round 4 item 3: the stop a handoff's mark is for
        if r["stage"] in ("station", "dock", "board"):
            # wow commander 2026-12-13 msg_f81c2d4d0d70 (2): 17:13 Deeprun Tram, Owenheal / Owenfrost flipped back to
            # map 0 after the station stage began, Owenfrost then flew: 24 move_to to the platform (map 369 points)
            # went to him, all refused (on a flight path). One flying or not on the ride's map gets nothing; the ride
            # waits for him, ASTRAY_MAX_S (enter_max_s) on: stop, split
            astray = self._astray(mem, alive, tram, mp)
            if astray:
                r.setdefault("astray_t", now)
                txt = "、".join(f"{n}（{w}）" for n, w in sorted(astray.items()))
                if r.get("astray_log") != astray:
                    r["astray_log"] = dict(astray)
                    self.log("ride_astray", kind=r["kind"], stage=r["stage"], members=astray, ride_map=c["tram_map"] if tram else
                             (mem.get(self.main) or {}).get("map"))
                if now - r["astray_t"] > c["enter_max_s"]:
                    return self._stop(f"{txt} 不在{'地铁站' if tram else '码头'} {c['enter_max_s']:.0f} 秒，队伍分开了",
                                      split=True)
                return self._wait("astray", f"等{txt}回来：不在{'地铁站' if tram else '码头'}，不给他发 move_to")
            r.pop("astray_t", None)
            r.pop("astray_log", None)
        if r["stage"] == "enter":                              # tram: everyone into the entrance trigger
            entrance = pt((seg.get("from") or {}).get("pos"))
            if entrance is None:
                return self._stop(f"第 {seg.get('n')} 段地铁没有入口坐标")
            out = [n for n in alive if mem[n].get("map") != c["tram_map"]]
            if not out:
                r.update(stage="station", t0=now, sent={})
                self.log("ride_stage", stage="station")
                return self._wait("car", "进了地铁站，等车")
            if now - r["t0"] > c["enter_max_s"]:
                return self._stop(f"{'、'.join(out)} {c['enter_max_s']:.0f} 秒没走进地铁入口",
                                  split=self._split_maps(mem, alive))
            for n in out:
                self._resend(n, entrance, now)
            return self._wait("enter", "走进地铁入口：" + "、".join(out))
        if r["stage"] in ("station", "dock"):                 # wait for a car / ship, everyone next to it, board
            if tram:
                near = [t for t in cars.values() if d3(t["pos"], mp) <= c["car_near_yd"]]
                anchor, reach, cap, min_left = mp, c["board_yd"], 15.0, c["min_board_s"]
            else:
                pier = pt((seg.get("from") or {}).get("pos"))
                if pier is None or pt((seg.get("to") or {}).get("pos")) is None:
                    return self._stop(f"第 {seg.get('n')} 段坐船没有码头坐标")
                near = [t for t in cars.values() if d3(t["pos"], pier) <= c["ship_near_yd"]]
                anchor, reach, cap, min_left = pier, c["ship_board_yd"], 40.0, c["min_board_ship_s"]
            wait_max = c["station_max_s"] if tram else c["boat_wait_max_s"]
            car = min(near, key=lambda t: (t.get("state") != "docked", d3(t["pos"], anchor))) if near else None
            if not tram:
                return self._dock_ship(v, alive, mem, car, cars, mp, now, age, wait_max)
            if tram:
                plat = min((pt(q) for q in c["tram_platforms"]), key=lambda q: d3(q, mp))
                to = car["pos"] if car is not None and car.get("state") == "docked" else plat
                for n in alive:                                # the platform; the car once it waits there
                    p = pt(mem[n].get("pos"))
                    if p is not None and d3(p, to) > (reach if to is not plat else 6.0):
                        self._resend(n, to, now)
            if car is None:
                if now - r["t0"] > wait_max:
                    return self._stop(f"等了 {wait_max:.0f} 秒没有{'地铁车' if tram else '船'}靠站")
                return self._wait("car", "等地铁车" if tram else f"在码头等船（{(seg.get('info') or {}).get('transport')}）")
            margin = min(reach + 2.0, cap)
            far = [n for n in alive if pt(mem[n].get("pos")) is None or d3(pt(mem[n]["pos"]), car["pos"]) > margin]
            left = car.get("departs_in_sec")
            left = left - age if isinstance(left, (int, float)) else None   # the reading is `age` s old
            need = min_left + 0.2 * len(alive)                 # the boards go out one after the other
            if car.get("state") != "docked" or far or (left is not None and left < need):
                if now - r["t0"] > wait_max:
                    return self._stop(f"等了 {wait_max:.0f} 秒没上{what}")
                return self._wait("car", f"等{what}：{car.get('name') or car['id']} {car.get('state')}"
                                         + (f"，{'、'.join(far)} 还没到旁边" if far else "")
                                         + (f"，{left:.0f} 秒后开" if left is not None else ""))
            held = self._held_of(alive)
            if held:                                           # all board in one tick: once nobody is held
                return self._wait("car", self._held_text(what, held, left))
            self._board(alive, car, now)
            if not r["boarded"]:                               # nobody got on: wait for the next one
                r.update(car=None, origin=None)
                return self._wait("car", f"没上去，等下一班{what}")
            r.update(stage="board" if set(alive) - r["boarded"] else "ride", t0=now, off_since=None)
            return self._wait("ride", f"上{what}")
        car = cars.get(r["car"]) if r["car"] else None
        if car is None and r["car"] and not tram:              # a ship's id after a continent change: the nearest
            ships = sorted(cars.values(), key=lambda t: d3(t["pos"], mp))
            car = ships[0] if ships and d3(ships[0]["pos"], mp) <= c["ship_near_yd"] else None
        if r["stage"] == "board":                              # some got on, the others try again while it waits
            fixing = []
            if not tram:                                       # on deck already (its board_transport failed on that)
                settle = self._track_flags(v, alive, mem, now)
                fl = r["flags"]
                r["boarded"] |= {n for n in alive if fl[n][0] and now - fl[n][1] >= settle}
                fixing = self._deck_check(v, mem, car, now, sorted(r["boarded"]),   # small-3 item 2
                                          at_origin=car is not None and car.get("state") == "docked",
                                          sails_in=self._sails_in(car, age))
                wrong = (self._last_resort(v, alive, car, now, self._sails_in(car, age))   # (or a handoff)
                         if fixing or self._handed(car) else [])
                if wrong:                                      # fix round item 4
                    return self._wait("car", self._leave_text(wrong))
            down = [n for n in alive if n not in r["boarded"]]
            if not down:
                r.update(stage="ride", t0=now, off_since=None)
                return self._wait("ride", f"坐{what}" + self._fix_text(fixing, car))
            if car is None or car.get("state") != "docked":
                return self._stop(f"{'、'.join(down)} 没上去，{'、'.join(sorted(r['boarded']))} 已经在{what}上走了，"
                                  f"队伍分开了" + ("" if tram else "（船上的人到了对岸要 leave_transport 下船）"),
                                  split=True)
            for n in down:                                     # closer, then again
                p = pt(mem[n].get("pos"))
                if p is not None and d3(p, car["pos"]) > min(c["board_yd"] if tram else c["ship_board_yd"], 15.0 if tram else 40.0):
                    if not self._wet(n):                       # (the guards' one: follow-up 2 item 3)
                        self._resend(n, car["pos"], now)
            ready = [n for n in down if not self._held(n)]   # the backoff: a held one tries on a later tick
            if ready:
                self._board(ready, car, now)
            return self._wait("ride", f"上{what}：" + "、".join(down) + self._fix_text(fixing, car))
        if r["stage"] == "ride":
            ride_max = c["ride_max_s"] if tram else max(c["ride_max_s"], 2.0 * float(seg.get("seconds") or 0) + 300)
            if now - r["t0"] > ride_max:
                return self._stop(f"坐了 {ride_max:.0f} 秒还没到站")
            # small-3 item 2: before it sails (docked where they boarded) the deck check fixes, while it sails it logs
            docked_here = (not tram and car is not None and car.get("state") == "docked" and r.get("origin") is not None
                           and d3(car["pos"], r["origin"]) <= c["ship_near_yd"])
            fixing = []
            if not tram:
                self._track_flags(v, alive, mem, now)
                fixing = self._deck_check(v, mem, car, now, sorted(r["boarded"]), at_origin=docked_here,
                                          sails_in=self._sails_in(car, age))
                wrong = (self._last_resort(v, alive, car, now, self._sails_in(car, age))   # (or a handoff)
                         if (fixing or self._handed(car)) and docked_here else [])
                if wrong:                                      # fix round item 4
                    return self._wait("car", self._leave_text(wrong))
            # a member counted aboard whose status says otherwise (after the status had time to show it): split (not one
            # under the deck fix while it is docked here: a move on deck may take him off it for a moment)
            settle = 2.0 + 2.0 * float(v.get("status_s") or 1)
            off = [n for n in alive if n in r["boarded"] and not mem[n].get("transport")
                   and not (docked_here and n in (r.get("deck") or {}))]
            if off and now - r["t_board"] > settle:
                if r["off_since"] is None:
                    r["off_since"] = now
                if now - r["off_since"] > 3.0:
                    return self._stop(f"{'、'.join(off)} 不在{what}上，队伍分开了"
                                      + ("" if tram else "（船上的人到了对岸要 leave_transport 下船）"), split=True)
            else:
                r["off_since"] = None
            if car is None:
                return self._wait("ride", f"坐{what}（看不到它）")
            if tram:
                there = car.get("state") == "docked" and d3(car["pos"], r["origin"]) > c["tram_far_yd"]
            else:
                dest = pt((seg.get("to") or {}).get("pos"))
                there = car.get("state") == "docked" and dest is not None and d3(car["pos"], dest) <= c["ship_far_yd"]
            if not there:
                return self._wait("ride", f"坐{what}：{car.get('name') or car['id']} {car.get('state')}"
                                  + self._fix_text(fixing, car))
            r.update(stage="leave", t0=now, arrived_at=car["pos"], left=set(), off_ticks=0)
            self.log("ride_stage", stage="leave", at=r1(car["pos"]))
        if r["stage"] == "leave":                              # all off while it waits at this stop
            # a flag on while the ship is far from him (it sailed, he did not move with it) is a stale flag: he is off
            # (wow commander 2026-12-13 msg_617efcead327: the flag may lag after a leave; position wins then)
            on = [n for n in alive if mem[n].get("transport") and not self._left_behind(mem[n], car)]
            r["off_ticks"] = 0 if on else r["off_ticks"] + 1
            off = not on and r["off_ticks"] >= 2 + float(v.get("status_s") or 1)
            done = off or (tram and set(alive) <= r["left"])   # a ship: every flag off (a leave's OK is not enough)
            if done:
                if not tram:
                    way = self._shore_of(r.get("arrived_at"))
                    if way is None:
                        self._ashore(alive, mem, now)        # off the ship into the water: onto dry ground first
                    # msg_4b37bf5b641e c: everyone off the berth (its way off when known) before the walk
                    r.update(stage="clear", t0=now, clear_sent={}, clear_i={})
                    self.log("ride_stage", stage="clear", way=[r1(q) for q in way] if way else None)
                    return self._wait("ride", f"下{what}了，先离开船边")
                r.update(stage="exit", t0=now, sent={})
                self.log("ride_stage", stage="exit")
                return self._wait("exit", "下车了，走进出口")
            # those still "on" all had their leave answered OK: their flag may be stale (msg_617efcead327); wait for
            # the ship to sail away from them (_left_behind), STALE_FLAG_S at most, before calling it a split
            stale_wait = bool(on) and not tram and set(on) <= r["left"]
            if car is not None and car.get("state") != "docked":
                if stale_wait:
                    r.setdefault("sail_t", now)
                    if now - r["sail_t"] <= STALE_FLAG_S:
                        return self._wait("ride", f"{'、'.join(on)} 已下船（leave 回了 OK），等船开远确认标志")
                if r["left"] and not on:
                    return self._wait("ride", f"下{what}：都下来了，等状态稳定")   # (off_ticks: done in a tick or two)
                if r["left"]:
                    return self._stop(f"{'、'.join(on) or '有人'} 没下来，{what}又开了，队伍分开了", split=True)
                r.update(stage="ride", t0=now)                 # nobody got off: ride on to the next stop here
                return self._wait("ride", f"没下去，坐{what}等下一次到站")
            settle = 2.0 + 2.0 * float(v.get("status_s") or 1)
            failed = r.setdefault("leave_fail_t", {})
            for n in alive:
                if n in r["left"] and (tram or n not in on or now - r["left_t"].get(n, now) < max(settle,
                                                                                                   c["resend_s"] + 1)):
                    continue                                   # a ship: one still on after its OK is asked again
                if n in failed and self.bo is not None and now - failed[n] < num(self.bo.get("pace_s"), 3.0):
                    continue          # a failed one again in the backoff: pace_s after it (review-lows1-20261209 5)
                try:                                           # at once, also in the backoff (msg_52ca00475b5e)
                    way = None if tram else self._shore_of(r.get("arrived_at"))
                    tries = r.setdefault("shore_tries", {})
                    if way is not None and tries.get(n, 0) < SHORE_TRIES:
                        # msg_4b37bf5b641e a: a move_to the stop's first way point steps off towards it (the pier,
                        # or under water away from the hull, msg_fb7d28056e44); after SHORE_TRIES still aboard:
                        # leave_transport
                        tries[n] = tries.get(n, 0) + 1
                        q = way[0]
                        self._call(n, "move_to", now=True, x=q[0], y=q[1], z=q[2])
                    else:
                        self._call(n, "leave_transport", now=True)
                    r["left"].add(n)
                    r.setdefault("left_t", {})[n] = now
                    failed.pop(n, None)
                except Exception:  # noqa: BLE001  logged: again next tick while it waits
                    failed[n] = now
            if now - r["t0"] > c["leave_max_s"] and on and not stale_wait:   # (all off: done in a tick or two)
                return self._stop(f"{'、'.join(on) or '有人'} {c['leave_max_s']:.0f} 秒没下来", split=bool(r["left"]))
            return self._wait("ride", f"下{what}")
        if r["stage"] == "clear":                              # a ship: everyone off its berth before the walk
            berth = pt(r.get("arrived_at"))
            docked = car is not None and car.get("state") == "docked"
            way, idx, sent = self._shore_of(berth), r.setdefault("clear_i", {}), r.setdefault("clear_sent", {})
            # review-shore 1: one back aboard (a surfacing under the hull): off again while it lies docked; it sailed
            # with him: the party is split
            aboard = [n for n in alive if mem[n].get("transport") and not self._left_behind(mem[n], car)]
            if aboard and not docked and car is not None:
                return self._stop(f"{'、'.join(aboard)} 下{what}后又被带上船，{what}开了，队伍分开了", split=True)
            dry_mates = [n for n in alive if mem[n].get("swimming") is False and not mem[n].get("transport")]
            if way is not None:
                # msg_fb7d28056e44: each one walks the way off in turn (under water from the hull, up, the shallows)
                for n in alive:
                    i = idx.get(n, 0)
                    while i < len(way) and (self._reached(mem[n], way[i], way[i - 1] if i else None)
                                            or self._skip_down(mem[n], way, i)):
                        i += 1
                    if i != idx.get(n, 0):
                        idx[n] = i
                        sent.pop(n, None)
                    # landed dry (the navigator 08:23: on the pier boards, z 6): the dry point, judged afresh each tick
                    # (review-penalty 1: a stale dry reading under the hull falls back to the way's points next tick)
                    dry_now = self._dry_landed(mem[n], way[-1]) and i < len(way) - 1
                    if dry_now and self._reached(mem[n], way[-1], None):
                        idx[n], dry_now = len(way), False      # review-roadcheck 4: there: done (not a 90 s timeout)
                    if dry_now != r.setdefault("dry_j", {}).get(n, False):
                        r["dry_j"][n] = dry_now
                        sent.pop(n, None)
                todo = [n for n in alive if idx.get(n, 0) < len(way)]
            else:
                # review-shore 4: only those in the water near the berth (dry ones on the pier stay where they are);
                # with a teammate on dry ground _ashore's move to him stands
                todo = [n for n in alive if docked and berth is not None and pt(mem[n].get("pos")) is not None
                        and mem[n].get("swimming") is True and d2(pt(mem[n]["pos"]), berth) < c["ship_clear_yd"]
                        and not dry_mates] + [n for n in aboard if docked]
            if not todo or now - r["t0"] > c["ship_clear_max_s"]:
                self.log("ride_stage", stage="done", **({"clear": "timeout", "left": todo} if todo else {}))
                if todo and way is not None:
                    self._ashore(alive, mem, now, way[-1])    # still wet ones: the dry point
                return self._next()
            settle = 2.0 + float(v.get("status_s") or 1)
            for n in todo:
                if now - sent.get(n, -1e9) < c["resend_s"] + 1:
                    continue
                if n in aboard and now - r["t0"] < settle:
                    continue     # his flag may lag the leave by a tick or two: no dive order to one on the pier yet
                if way is not None and not (r.get("dry_j") or {}).get(n) and mem[n].get("swimming") is not True:
                    q, p = way[idx.get(n, 0)], pt(mem[n].get("pos"))
                    if p is not None and q[2] < p[2] - SHORE_ARRIVE_DZ:
                        continue   # a dive point only to one his status says swims (unknown / dry: no dive order)
                try:
                    if n in aboard and way is None:
                        self._call(n, "leave_transport", now=True)
                    else:
                        to = (way[-1] if (r.get("dry_j") or {}).get(n) else way[idx.get(n, 0)]) if way is not None \
                            else self._off_berth(pt(mem[n]["pos"]), berth)
                        self._call(n, "move_to", now=n in aboard, x=round(to[0], 2), y=round(to[1], 2),
                                   z=round(to[2], 2))
                except Exception:  # noqa: BLE001  logged in _call; again after resend_s
                    pass
                sent[n] = now
            return self._wait("ride", f"下{what}了，先离开船边：{'、'.join(todo)} 还没走完"
                                      + ("下船的路" if way is not None else f"（离停靠点不到 {c['ship_clear_yd']:.0f} 码）"))
        if r["stage"] == "exit":                               # tram: into the exit at this station
            out = [n for n in alive if mem[n].get("map") == c["tram_map"]]
            if not out:
                self.log("ride_stage", stage="done")
                return self._next()
            if now - r["t0"] > c["exit_max_s"]:
                return self._stop(f"{'、'.join(out)} {c['exit_max_s']:.0f} 秒没走出地铁出口",
                                  split=self._split_maps(mem, alive))
            exit_p = min((pt(e) for e in c["tram_exits"]), key=lambda e: d3(e, r["arrived_at"]))
            for n in out:
                self._resend(n, exit_p, now)
            return self._wait("exit", "走进地铁出口：" + "、".join(out))

KIND_ZH = {"walk": "步行", "fly": "飞行", "boat": "坐船", "link": "连接（电梯 / 地铁 / 传送门）", "hearth": "炉石"}


def seg_brief(s, i):
    if not s:
        return None
    return {"n": s.get("n", i + 1), "kind": s.get("kind"), "kind_zh": KIND_ZH.get(s.get("kind"), s.get("kind")),
            "from": (s.get("from") or {}).get("name"), "to": (s.get("to") or {}).get("name"),
            "to_pos": (s.get("to") or {}).get("pos"), "yd": s.get("yd"), "seconds": s.get("seconds"),
            "check": (s.get("check") or {}).get("state")}


def wakes(e, until="event"):
    """Does this event end a GET /api/longmove/wait? until "event": the move ended / stopped / planned again, a
    segment is done, or a fight / retreat pause began; until "end": only the move's end or stop."""
    ev = (e or {}).get("event")
    if until == "end":
        return ev in END_EVENTS
    return ev in WAIT_EVENTS or (ev == "pause" and (e or {}).get("key") in ("fight", "retreat", "transport"))


def loot_pick_cfg(pick):
    """loot_pick's settings: pick's min_free, escort_yd, bags_max_age_s (loot+'s config), loot+'s defaults for the
    ones it lacks."""
    return dict({k: lp_config.DEFAULTS[k] for k in ("min_free", "escort_yd", "bags_max_age_s")}, **(pick or {}))


def loot_free(mem, pick):
    """Each member's free slots by the view's bag read (lootplus.bags.free_slots, bags_max_age_s old at most; None:
    not known): the loot stage's read at its scan (Walker._loot_room counts this stage's loots against it)."""
    age = loot_pick_cfg(pick)["bags_max_age_s"]
    return {n: lp_bags.free_slots((m or {}).get("bags"), age) for n, m in (mem or {}).items()}


def loot_pick(mem, p, mp, main, bag_full=(), pick=None, free=None, held=None):
    """Supervisor msg_32f5906e5ee8 B (msg_499b7a04d9e2): who loots a corpse that is nobody's (free for all) in the
    walker's own loot stage (loot+ declined, or is not delegated to): loot+'s first-looter rule (lootplus.plan.
    first_looter's near_free and its rule of before) on the walker's view. Of the living members with a position, not
    eating / drinking, not bag_full this move (the walker's own rules), none known to be short of room (free slots
    from the record's bags read, bags_max_age_s old at most: lootplus.bags.free_slots; short: below min_free): the
    most usable free slots (the main's free - 4: lootplus.plan.usable_free; too few: not him, "Owentank 空格 5，可用 1 <
    2，主力不拾") within lootplus.plan.NEAR_YD of the corpse, Owenheal / Owenfrost only when the corpse is within
    escort_yd of the main (no walk along), equal free: Owentank / Owenlight / Owenblade first, then the nearest; else
    the nearest (the walker's rule of before); known room before not known all through. pick: {"min_free",
    "escort_yd", "bags_max_age_s"} (loot+'s config; None: its defaults). free: {member: free slots now} over the bag
    read (review-small5-small6-followup-20261210 low 2, as loot+'s first_looter free: loot_corpses' running count of
    the corpses it gave him in this scan, Walker._loot_room's of what this stage's loots gave him; None in it: not
    known); held: {member: words saying where that count comes from, put with his slots in the why ("选 Owenblade：
    空格 3 最多（15 码内；读到 5 格，这次扫描已派他 1 具，每具按 2 格算）")}. -> (who, why): why "选 X：…"
    with the main's free and usable slots as loot+'s; nobody: (None, why)."""
    pc = loot_pick_cfg(pick)
    need, ent = pc["min_free"], []
    short, kept, note = False, None, None
    held = held or {}
    order = lambda n: lp_plan.MEMBERS.index(n) if n in lp_plan.MEMBERS else len(lp_plan.MEMBERS)  # noqa: E731
    for n, m in mem.items():
        q = pt(m.get("pos"))
        if m.get("life") != ALIVE or q is None or m.get("drinking") or n in bag_full:
            continue
        f = free[n] if free is not None and n in free else lp_bags.free_slots(m.get("bags"), pc["bags_max_age_s"])
        if f is not None and f < need:
            short = True
            continue
        u = lp_plan.usable_free(n, main, f)
        if n == main and f is not None:
            note = lp_plan.main_free_text(n, f, need) + (f"（{held[n]}）" if held.get(n) else "")
            if u < need:
                kept = note
                continue
        d, tier = d3(q, p), 1 if f is None else 0
        esc = n != main and n in lp_plan.FOLLOWERS and mp is not None and d3(mp, p) > pc["escort_yd"]
        if d <= lp_plan.NEAR_YD and not esc:
            ent.append((tier, 1, -u if u is not None else 0, 0 if n in lp_plan.STILL else 1, d, order(n), n,
                        f"选 {n}：空格 {f}" + (f"，可用 {u}" if n == main else "") + f" 最多（{lp_plan.NEAR_YD:.0f} 码内"
                        + (f"；{held[n]}" if held.get(n) else "") + "）"
                        if u is not None else f"选 {n}：空格读不到（{lp_plan.NEAR_YD:.0f} 码内）"))
        ent.append((tier, 2, d, order(n), n, None))
    if not ent:
        if kept:
            return None, kept + (f"；{lp_plan.FULL_WHY}" if short else "")
        return None, lp_plan.FULL_WHY if short else "没有能拾取的人"
    best = min(ent)
    who, why = best[-2], best[-1]
    if why is None:
        why = (f"选 {who}：" + (f"{lp_plan.NEAR_YD:.0f} 码内不用陪走的人空格都读不到，选空格读得到的里最近的"
                               if any(x[1] == 1 for x in ent) else f"{lp_plan.NEAR_YD:.0f} 码内没有不用陪走的人能拾，选最近的")
               + f"（{best[2]:.0f} 码" + (f"；{held[who]}" if held.get(who) else "") + "）")
    if note and not (who == main and best[1] == 1):
        why += f"；{note}"
    return who, why


def loot_corpses(look, mem, mp, cfg, bag_full=(), enemy_yd=None, done_ids=(), main=None, pick=None):
    """The main's look -> ([{id, name, pos, who, yd, why, level}] to loot, nearest the main first; [{name, why}]
    skipped). A corpse to loot: a dead creature not looted yet (by the server's looted flag, or done_ids: looted this
    move) that the party may loot (loot_owner, or can loot without an owner: free for all), within loot_yd of the
    main, with no living hostile within enemy_yd (default loot_enemy_yd; after a retreat loot_enemy_retreat_yd) of it
    and no living elite / rare elite / boss within twice that. Who loots (wow:rule:loot): its loot_owner (group loot:
    quest items go to the owner too); without one the nearest living member who is not eating / drinking and whose
    bags are not full. pick (Supervisor msg_32f5906e5ee8 B, the walker's own looting when loot+ declined a handed
    loot step: loot+'s config, "method" where the main is, "min_free", "escort_yd", "bags_max_age_s"; None: exactly
    as before): a corpse without an owner goes by loot_pick (loot+'s first-looter rule), and on a free for all a
    loot_owner in the party is no owner (as loot+'s plan.corpse_owner: the record's loot_owner is the first to hit),
    so loot_pick picks there too; one outside the party stays a skip. With pick the scan counts what it gave each
    member (review-small5-small6-followup-20261210 low 2, as loot+'s running count): the corpses are taken nearest
    the main first (the order they are looted in) and each one given to a member counts min_free of his slots for
    the next ones (loot_pick's free; its why says it: "读到 6 格，这次扫描已派他 1 具，每具按 2 格算"), so the main's
    4 kept slots are not given away by a run of corpses (main 6, everyone else 1, 3 corpses: the main 1, the other
    two skipped "Owentank 空格 4，可用 0 < 2，主力不拾（…）；包满：没有空格够的人能捡"); what the loots really took is
    looked at before each one (Walker._loot_room). Skipped: the owner outside the party, dead, drinking or with
    full bags; nobody to pick (its why)."""
    enemy_yd = cfg["loot_enemy_yd"] if enemy_yd is None else enemy_yd
    ffa = pick is not None and pick.get("method") == lp_plan.FFA
    ents = [e for e in ((look or {}).get("entities") or []) if isinstance(e, dict)]
    if pick is not None:                               # nearest the main first: the room goes to the first looted
        ents.sort(key=lambda e: d3(pt(e.get("pos")), mp) if pt(e.get("pos")) and mp is not None else math.inf)
        pc, reads, given = loot_pick_cfg(pick), loot_free(mem, pick), {}
    living = [(p, e.get("rank") in BIG_RANKS) for e in ents
              if e.get("kind") == "creature" and e.get("alive") is not False and e.get("reaction") == "hostile"
              for p in [pt(e.get("pos"))] if p]
    out, skipped = [], []
    for e in ents:
        if e.get("kind") != "creature" or e.get("alive") is not False or e.get("looted") is True:
            continue
        owner, name, p = e.get("loot_owner"), e.get("name"), pt(e.get("pos"))
        if (not owner and "loot" not in (e.get("can") or [])) or p is None or mp is None or e.get("id") is None:
            continue                                   # not the party's kill (nobody of us may loot it)
        if str(e["id"]) in done_ids:
            continue                                   # looted this move already (what is left did not fit)
        if ffa and owner in mem:
            owner = None                               # a free for all: nobody's (loot+'s corpse_owner)
        d = d3(p, mp)
        why, pick_why = None, None
        if d > cfg["loot_yd"]:
            why = f"离主力 {d:.0f} 码"
        elif any(d3(h, p) <= enemy_yd * (2 if big else 1) for h, big in living):
            why = f"{enemy_yd:.0f} 码内有活着的敌人（精英 {2 * enemy_yd:.0f} 码）"
        who = owner
        if why is None and not owner and pick is None:
            ok = [n for n, m in mem.items() if m.get("life") == ALIVE and pt(m.get("pos")) and not m.get("drinking")
                  and n not in bag_full]
            who = min(ok, key=lambda n: d3(pt(mem[n]["pos"]), p)) if ok else None
            why = None if ok else "没有能拾取的人"
        elif why is None and not owner:
            free = {n: reads[n] - pc["min_free"] * k for n, k in given.items() if reads.get(n) is not None}
            held = {n: f"读到 {reads[n]} 格，这次扫描已派他 {given[n]} 具，每具按 {pc['min_free']} 格算" for n in free}
            who, pick_why = loot_pick(mem, p, mp, main, bag_full, pick, free=free, held=held)
            why = None if who else pick_why
        if why is None:
            m = mem.get(who)
            why = (f"拾取者 {who} 不在队伍里" if m is None else f"{who} {m.get('life')}" if m.get("life") != ALIVE
                   else "bag_full" if who in bag_full else f"{who} 在吃喝" if m.get("drinking") else None)
        if why:
            skipped.append({"name": name, "why": why, **({"who": who} if who else {})})
        else:
            out.append({"id": str(e["id"]), "name": name, "pos": p, "who": who, "yd": round(d, 1),
                        **({"why": pick_why} if pick_why else {}),
                        **({"level": loot_level(e.get("level"))} if loot_level(e.get("level")) else {})})
            if pick is not None:
                given[who] = given.get(who, 0) + 1     # an owner's corpse takes his slots too
    out.sort(key=lambda t: t["yd"])
    return out, skipped


def loot_level(v):
    """A corpse's level for the loot line (lootplus.plan.level_of: a positive int); None when loot+'s rules did not
    import (LP_RULES_ERROR)."""
    return lp_plan.level_of(v) if lp_plan is not None else None


def loot_took(ans):
    """The free slots a loot answer took, counted high: one per distinct item (id, else name) it gave (a stack it
    added to may have taken none); the walker knows no inventory (loot+ counts new ids against the member's)."""
    xs = ans.get("items") if isinstance(ans, dict) else None
    return len({x.get("id") if x.get("id") is not None else x.get("name") for x in xs or [] if isinstance(x, dict)}
               - {None})


def loot_quality(ans, items=None):
    """Supervisor msg_32f5906e5ee8 B (as loot+'s corpse line, msg_beb3531da368): the looted items whose quality is
    known -> [{"id", "name", "quality", "class"?}]: the answer's own quality, else the item cache's (items: the hosted
    loot+'s, lootplus.plan.item_marks; no game call); an item whose quality is not known is left out; [] when loot+'s
    rules did not import (LP_RULES_ERROR)."""
    out = []
    if lp_plan is None:
        return out
    for x in (ans.get("items") if isinstance(ans, dict) else None) or []:
        if not isinstance(x, dict):
            continue
        mk = lp_plan.item_marks(x, items)
        if "quality" in mk:
            out.append(dict({"id": x.get("id"), "name": x.get("name")}, **mk))
    return out


def loot_result(ans):
    """A loot answer -> {gold, items ["name xN"], remaining ["name (reason)"], bag_full, note} (empty fields left out)."""
    if not isinstance(ans, dict):
        return {"note": str(ans)[:160]} if ans else {}

    def names(xs, reason=False):
        out = []
        for x in xs or []:
            if isinstance(x, dict):
                n = str(x.get("name") or x.get("id") or "?")
                cnt = x.get("count")
                if isinstance(cnt, int) and not isinstance(cnt, bool) and cnt > 1:
                    n += f" x{cnt}"
                if reason and x.get("reason"):
                    n += f" ({x['reason']})"
                out.append(n)
            else:
                out.append(str(x))
        return out
    rem = ans.get("remaining") or []
    bag = any(isinstance(x, dict) and x.get("reason") == "bags_full" for x in rem) or \
        "bag full" in str(ans.get("note") or "").lower()
    out = {"gold": ans.get("gold"), "items": names(ans.get("items")), "remaining": names(rem, reason=True),
           "bag_full": bag or None, "note": str(ans["note"])[:160] if ans.get("note") else None,
           "master_loot": names(ans.get("master_loot")) or None}
    return {k: v for k, v in out.items() if v not in (None, [], "")}


def _has(v):
    return v is not None and v is not False and v != "" and v != [] and v != {}


def brief_of(st):
    """The short state (brief=1, Supervisor 2026-12-07: the full state is ~5.8 KB a poll, an agent between checks
    needs ~400 bytes): phase / done, why, to, seq, now, the current segment (n of m, kind, to, left_s,
    expected_done_at), what it waits for, the times left, strikes / stopping / split / near_target / retreated /
    error, and after a move its after_s. Fields without a value are left out."""
    st = st or {}
    out = {"phase": st.get("phase"), "done": st.get("phase") != "moving"}
    for k in ("why", "to", "seq", "now"):
        if _has(st.get(k)):
            out[k] = st[k]
    seg = st.get("segment")
    if seg:
        s = {k: seg[k] for k in ("n", "kind", "to", "left_s", "expected_done_at") if _has(seg.get(k))}
        s["of"] = len(st.get("segments") or [])
        out["segment"] = s
    for k in BRIEF_KEYS:
        if _has(st.get(k)):
            out[k] = st[k]
    if st.get("heading_ok") is False:
        out["heading_ok"] = False               # the heading check stopped the walk: false is the news here
    if out.get("looted") == 0:
        del out["looted"]                       # nothing looted (or loot off): not every poll
    if out.get("busy_retries") == 0:
        del out["busy_retries"]                 # no pause for a busy server this move
    if out["done"]:
        last = next((e for e in reversed(st.get("events") or []) if e.get("event") in END_EVENTS), None)
        if last and last.get("after_s") is not None:
            out["after_s"] = last["after_s"]
    return out


def brief_event(e):
    """The waking event without its lists (a replan / start event carries whole plans)."""
    return {k: e[k] for k in BRIEF_EVENT_KEYS if _has(e.get(k))} if e else None


def brief_start(ans):
    """A start's short answer: the segments as n / kind / to / eta_s, the times, seq and the plan's warnings
    (read once: they say what the plan could not check)."""
    if not (ans or {}).get("ok"):
        return ans
    plan, etas = ans.get("plan") or {}, ans.get("segment_eta_s") or []
    segs = [{"n": s.get("n", i + 1), "kind": s.get("kind"), "to": (s.get("to") or {}).get("name"),
             "eta_s": etas[i] if i < len(etas) else s.get("seconds")}
            for i, s in enumerate(plan.get("segments") or [])]
    out = {"ok": True, "eta_s": ans.get("eta_s"), "segments": segs}
    for k in ("remaining_eta_s", "expected_arrival_at", "next_check_in_s", "seq"):
        if ans.get(k) is not None:
            out[k] = ans[k]
    if plan.get("warnings"):
        out["warnings"] = plan["warnings"]
    return out
