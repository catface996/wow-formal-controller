"""longmove/config.json: every key optional, defaults below. A bad value (wrong type or out of its range) falls back
to its default and is reported."""
import json
import math
from pathlib import Path

from longmove.danger import CAPITALS

ROOT = Path(__file__).resolve().parent.parent
CONFIG = Path(__file__).resolve().parent / "config.json"

# key: (default, min, max); a list default: a list of non-empty strings
DEFAULTS_RANGED = {
    "port": (8772, 1024, 65535),       # 127.0.0.1 only
    "tick_s": (1.0, 0.5, 5.0),         # one decision a second (the collector reads every second)
    "step_yd": (100.0, 5.0, 140.0),    # a move_to goes this far ahead along the path (bounds the run-on after a fight;
                                       # 40 until 2026-12-13, wow commander msg_f84fd153e78b: 100)
    # no stand between steps (msg_f84fd153e78b): the next step goes when the main is this close to the one it walks
    # (at most a quarter of the step, at least reach_yd: the start's 15 yd and the swim's 8 yd steps as before); a
    # walk segment followed by another walk hands over this far from its end, and a truncated plan plans its next
    # piece this far from its end, while the main still walks. 0: as before (reach_yd)
    "step_lead_yd": (20.0, 0.0, 60.0),
    # the end's level (wow commander 2026-12-13 msg_8a9fe2021053: 02:46 Ironforge, the walk's last 25 yd climbed from
    # the street, z 501.3, to the asked end at z 513.7, and the next walk from there got no_path): a final route whose
    # last end_check_yd rise / fall more than end_rise_yd -> a warning line (end_high) and the state's warnings; at
    # the move's end a path_plan back to the route's point end_check_yd before the end: not complete -> the end
    # line says so (end_probe, state end_trap). 0: off
    "end_check_yd": (25.0, 0.0, 100.0),
    "end_rise_yd": (8.0, 2.0, 60.0),
    "swim_step_yd": (8.0, 3.0, 40.0),  # shorter steps while the main swims (navmesh holes at the shore)
    "reach_yd": (6.0, 2.0, 20.0),      # the main this close to its step point: the next one is sent
    "resend_s": (2.0, 1.0, 10.0),      # the main stopped this long short of its step point: the step is sent again
    "stuck_yd": (2.0, 0.5, 10.0),      # the main moved less than this ...
    "stuck_s": (6.0, 3.0, 30.0),       # ... over this long while walking: a strike (plan again)
    "max_strikes": (3, 1, 10),         # this many strikes without stuck_reset_yd of progress between: stop
    "stuck_reset_yd": (20.0, 5.0, 200.0),
    "stuck_progress_yd": (10.0, 3.0, 100.0),  # a strike with this much less route to walk than the least at an earlier one
                                              # starts the count again (a slow climb, 2026-12-07)
    "noprog_s": (15.0, 5.0, 120.0),    # no checkpoint passed, not stuck_yd closer to the next one this long: a strike
    # the heading check (wow commander 2026-12-13 msg_2980f8a1cbf3, user's order "长途移动时务必检查方向是否正确"; 01:45
    # the main climbed the hill above Witherbark Village to z 140 for a walk to (-2030, -3260, 60)): while walking,
    # dir_check_s of walking without dir_gain_yd closer to the segment's end (a complete plan: along its route; a
    # truncated / partial one: the straight line) -> stop and hand back;
    # the main's height gap to the end above dir_dz_yd and dir_dz_grow_yd larger than dir_dz_s ago -> the same.
    # 0 s: that check off
    "dir_check_s": (25.0, 0.0, 300.0),
    "dir_gain_yd": (3.0, 0.0, 50.0),
    "dir_dz_s": (8.0, 0.0, 120.0),     # the 01:45 climb: 42 -> 59 yd above the end in 6 s
    "dir_dz_yd": (40.0, 10.0, 300.0),
    "dir_dz_grow_yd": (15.0, 3.0, 200.0),
    "follow_yd": (8.0, 3.0, 30.0),     # a member farther than this from the main is told to follow it
    "follow_every_s": (5.0, 1.0, 30.0),
    "group_yd": (30.0, 10.0, 80.0),    # a member farther than this: the main stops and waits for him
    "straggle_max_s": (40.0, 5.0, 300.0),
    # gathering (wow commander 2026-12-12, msg_28ab035621b4 / msg_7ad71289abb8, 11:22 Stormwind: Owenlight 222 yd and
    # Owenblade 153 yd off after a tram ride, out of sight for a follow): a member farther than group_yd walks to the
    # main (move_to where it stands, every follow_every_s, also the healer / the mage), the main waits; regroup_max_s
    # at most, then the stop names everyone still off (stragglers). (gather_max_s below is the flight master's gather.)
    "regroup_max_s": (60.0, 5.0, 300.0),
    # ... the healer / the mage (follow_skip) only beyond this (wow commander 2026-12-13 msg_919519359d8a): between
    # group_yd and here their guards' follow (and its walk once that stalls) brings them; the main waits as before
    "gather_guarded_yd": (60.0, 10.0, 300.0),
    # D' (Supervisor msg_9399531c52e9, 2026-12-10 00:39:40 Thunder Axe Fortress: the five stood on one point, the
    # first step went 31 yd off, Owenheal's server follow had silently ended and it stood): the start of the move's
    # first walk segment and of the walk after a ride (engine.START_AFTER; not a walk after a walk), until the main
    # is start_yd (straight line) from where the segment began or has walked start_s
    # (waits and pauses left out), whichever comes first: steps of at most start_step_yd, and no step (the first one
    # too) while a companion here is farther than start_group_yd from the main (at least follow_yd: closer than that
    # nobody is told to follow); straggle_max_s at most, then the straggler's stop. 8 yd, not 15: a member who never
    # moves is at most start_step_yd from the main when the second step is due (it is within reach_yd 6 of the first
    # step point, 9-15 yd out), so only a radius under 9 yd holds the second step for him. Each 0: that part off
    # (start_yd and start_s both 0: no start at all), as before
    "start_step_yd": (15.0, 0.0, 140.0),
    "start_group_yd": (8.0, 0.0, 80.0),
    "start_yd": (60.0, 0.0, 1000.0),
    "start_s": (20.0, 0.0, 300.0),
    # W5 (Supervisor msg_9405d7109706 / msg_f6a3591e5bf6): someone short of air under water, the main included: the
    # main stops and waits, at most water_max_s, then the move stops. 75 s: a full bar (60 s) and the guard's surfacing
    # after it; by then he breathes, died (the move stops for that) or something nobody here can fix holds him
    "water_max_s": (75.0, 10.0, 600.0),
    # ... the main itself short of air goes back to its last point with air when that is this close (else it stops
    # where it stands; review-breath-w1-w5-20261209 item 3); a status older than this says nothing about anyone's air
    # (the guard's breath.STALE_S; item 7)
    "water_air_yd": (40.0, 0.0, 200.0),
    "water_status_max_s": (10.0, 1.0, 60.0),
    # ... and the main short of air for the water_dives_max-th time within stuck_reset_yd of where it was the time
    # before (the route goes under water: back up and on again dives again): the move stops there and hands back
    "water_dives_max": (2, 1, 10),
    # wow commander 2026-12-13 msg_7aad48169489 (2): shallow water (the main short of air at most shallow_dz_yd under
    # the swim floor, or its last air point; the route's next shallow_ahead_yd not more than shallow_deep_yd under it):
    # no halt, no dive count, the walk swims on at the floor in its swim steps while every one short of air has at
    # least shallow_min_air_s left and the main made shallow_progress_yd in each shallow_check_s; else as before
    # (17:46 / 17:58 / 18:01 Westfall: halted 1-2 yd under the surface, all sank, the 2nd dive stopped the move)
    "shallow_swim": (1, 0, 1),
    "shallow_dz_yd": (2.0, 0.0, 10.0),
    "shallow_deep_yd": (3.0, 0.0, 20.0),
    "shallow_ahead_yd": (60.0, 10.0, 400.0),
    "shallow_min_air_s": (40.0, 0.0, 60.0),
    "shallow_progress_yd": (2.0, 0.0, 20.0),
    "shallow_check_s": (3.0, 1.0, 30.0),
    # small-4 C (Supervisor msg_5486c43a8f97, 2026-12-10 Duskwood: after W5's stop "这段路线在水下" the same route was
    # started again twice into the same river): such a stop is remembered (data/longmove/water.json, longmove/water.py);
    # a later start whose walks (their straight lines, the walk from the main from where it stands) pass within this many
    # yards of a remembered place is refused, a planned path_plan route that does stops (ignore_water: true on the
    # start goes anyway). 40 yd: the Duskwood restarts set off 0 and 38 yd from the stop; the guards' and longmove's
    # other water distances (water_air_yd, the guard's SHORE_MAX_YD) are 40 too. 0: off
    "water_memory_yd": (40.0, 0.0, 300.0),
    # ... review-small4-20261210 low 5 (Supervisor msg_ce1b1a40d89b): water_memory_yd counts only where the main sets
    # off (the walk from the main, from where it stands to its first point); the plan's straight lines otherwise and
    # path_plan's routes after the start count within this many yards (the reviewer's probe: a bridge 26 yd and a road
    # along the river 35 yd from the dive points were refused or stopped at 40). 0: only where the main sets off
    "water_route_yd": (15.0, 0.0, 300.0),
    # W6a (Supervisor msg_dc6439b3ec7c; not field-tested yet): while the main swims its steps are not lower than the
    # water's surface less surface_margin_yd (the surface: the highest z of a member swimming within surface_near_yd
    # of the main who breathes); forgotten surface_forget_yd from where that was seen. 40 yd: a party member in the
    # same water, not one in another pond; 150 yd: the Supervisor's example (a river's surface changes along it)
    "surface_margin_yd": (1.0, 0.0, 5.0),
    "surface_near_yd": (40.0, 5.0, 100.0),
    "surface_forget_yd": (150.0, 20.0, 1000.0),
    "calm_s": (3.0, 1.0, 30.0),        # a fight is over after this long without a sign of one
    "hold_grace_s": (2.0, 0.0, 10.0),  # hit while module 2 still says travelling: no orders this long (its verdict)
    "rest_hp_pct": (70, 0, 100),       # after a fight: wait while a living member is below this hp (the healer guard
    "rest_mana_pct": (60, 0, 100),     # heals out of combat below 70 %) or the healer below this mana (60: report 5) ...
    "rest_max_s": (120.0, 0.0, 900.0),  # ... but not longer than this
    # ... and while the mage drinks or is below this mana out of combat (its guard drinks / conjures from 40 %:
    # decide/trees/mage.py, Supervisor 2026-12-08 msg_91055706efa4 "longmove 出发前和打完架以后，也等法师喝水"), after a
    # fight and before a start, within the same rest_max_s (0 = only while it drinks)
    "rest_mage_mana_pct": (40, 0, 100),
    # ... and once a rest waits for the mage, until it has this much (between two drinks there is a round without the
    # drink aura above 40 %: review-mage-mana-20261208 item 1)
    "rest_mage_full_pct": (95, 0, 100),
    "near_fight_yd": (100.0, 0.0, 400.0),  # a fight this close to the move's end: stop once it is over (0 = off;
                                           # field report 5: the end was a camp's centre)
    # ... unless the way on is clear (wow commander 2026-12-13 msg_c47b10b7ecad: 07:08-07:16 Thunder Axe Fortress, eight
    # moves stopped after a fight 31-90 yd short, each needing the operator): once the fight is over (and the rest),
    # no living hostile in view within near_clear_yd of the end or of the straight way there -> the walk goes on, at
    # most near_resume_max times a move (then the stop as before); 0: always stop (as before)
    "near_resume_max": (2, 0, 10),
    "near_clear_yd": (30.0, 5.0, 100.0),
    "resume_after_retreat": (0, 0, 1),  # 0: a big retreat stops the move once over (field report 6); 1: walk on
    "detour_ratio": (1.5, 1.0, 10.0),   # a route that flies but walks more than this x the straight line: one direct
                                        # path_plan decides (field report 7)
    "direct_partial_left": (0.35, 0.0, 0.9),  # ... a partial one ending within this share of the straight line from
                                              # the end still counts: walk there, plan the rest
    "plan_real_walk": (1, 0, 1),        # 1: route plans walks at their real cost (walk_factor + learnt fight time) so
                                        # flights win where they save time (user 2026-12-07); 0: route's own 7 yd/s
    "known_nodes_only": (1, 0, 1),      # 1: fly only to nodes all five are known to have (field note 8, default-deny);
                                        # 0: every node except the ones someone is known to lack
    "depart_new_yd": (600.0, 0.0, 3000.0),  # ... plus a flight master this close to the start: flight_map there opens it
    # a snapshot record (and /api/party's answer) older than this is no view (small-11 C). At most 5
    # (review-small11-20261210 low 3: it governs the walk since C; one record read unchanged this long must stay
    # short of stuck_s, 6, or it looks like a main standing still: 10 gave a false still strike); the walk also takes
    # a record at most stuck_s - 1 old (Walker.tick: a stuck_s set lower)
    "snapshot_max_age_s": (5.0, 2.0, 5.0),
    "stale_max_s": (25.0, 5.0, 300.0),  # no fresh data this long: stop (the collector / module 2 stopped)
    "unread_max_s": (5.0, 1.0, 60.0),  # a member the collector could not read this long: stop
    "arrive_dz": (15.0, 2.0, 60.0),    # a walk end this far above / below the target (5 yd across) counts as arrived
    "fm_near_yd": (40.0, 5.0, 100.0),  # a flight master must be seen this close to the main
    "fm_gather_yd": (5.0, 2.0, 10.0),  # every member this close to the flight master before flight_map / fly
    "gather_max_s": (30.0, 5.0, 300.0),
    "takeoff_max_s": (15.0, 5.0, 120.0),   # every member seen flying this soon after the fly (at least 2 status reads)
    "flight_max_s": (600.0, 60.0, 3600.0),  # landed by then (or 1.5 x the plan's seconds + 60), else stop
    "walk_factor": (1.2, 1.0, 3.0),     # walk_eta_s: the plan's walks x this (walking alone: 1.08-1.43 x, median 1.21)
    "fight_s_per_100yd": (8.0, 0.0, 120.0),  # fight_eta_s before any is learnt (2026-12-06: 0-15, 9.4 overall)
    "fight_learn_n": (5, 1, 50),        # fight_eta_s from the last this many finished walk segments on the map ...
    "fight_learn_min_yd": (300.0, 0.0, 20000.0),  # ... once they cover this many yards
    "max_replans": (3, 0, 10),          # a hop someone lacks: plan again (avoiding it) at most this often a move
    # rides (the Deeprun Tram, boats)
    "load_max_s": (45.0, 5.0, 300.0),   # during a ride a member may be unread this long (a loading screen)
    "tram_map": (369, 1, 10000),        # the Deeprun Tram's map
    "enter_max_s": (60.0, 10.0, 300.0),  # everyone through the tram entrance by then
    "car_near_yd": (80.0, 10.0, 300.0),  # a tram car this close to the main is the one to take
    "board_yd": (12.0, 5.0, 15.0),      # board_transport reaches a tram car 15 yd away (same level): walk this close
    "min_board_s": (6.0, 0.0, 60.0),    # board a docked car only with this long left before it leaves
    "station_max_s": (240.0, 30.0, 900.0),  # no car boarded by then: stop
    "tram_far_yd": (500.0, 50.0, 3000.0),   # docked this far from where it was boarded: the far station
    "ride_max_s": (300.0, 60.0, 3600.0),    # tram ride limit (a boat: at least 2 x its planned seconds + 300)
    "leave_max_s": (20.0, 5.0, 120.0),
    # wow commander msg_dafe91adf68b / msg_4b37bf5b641e c: after a ship's leave, while it still lies docked, everyone
    # first this far (2-D) from where it docked before the walk (a surfacing under its hull put all five back on deck)
    "ship_clear_yd": (40.0, 10.0, 100.0),
    "ship_clear_max_s": (90.0, 5.0, 300.0),
    "exit_max_s": (60.0, 10.0, 300.0),
    "ship_near_yd": (60.0, 10.0, 200.0),    # a ship / zeppelin docked this close to the planned pier is ours
    "ship_board_yd": (38.0, 5.0, 40.0),     # board_transport reaches a deck 40 yd away
    "min_board_ship_s": (10.0, 0.0, 120.0),
    "boat_wait_max_s": (900.0, 60.0, 3600.0),
    # a ship of ours that docked and sailed without the party (wow commander 2026-12-13 msg_d1db4d622828: 07:55-07:59
    # Rut'theran, Moonspray came and went, the five not beside it, the operator gave up): this many missed -> the stop,
    # its why saying who stood how far from the deck and how long it was docked (ship_missed lines); 0: wait on
    "ship_miss_max": (2, 0, 10),
    "ship_far_yd": (80.0, 10.0, 300.0),     # docked this close to the destination pier: get off
    "ship_wait_yd": (40.0, 10.0, 60.0),     # on deck too early: back to land this far back along the walk from the
    #                                         pier point (2026-12-08 Menethil: a deck step 32 yd from it, the walk's
    #                                         end on the jetty 40 yd)
    # fix round of small-3 (Supervisor msg_09bdbef6c2cc): a ship stop not in ship_dock_s (below) waits docked this long
    # (the shortest known: Feathermoon's 30 s)
    "ship_dock_default_s": (30.0, 5.0, 600.0),
    "events_kept": (60, 10, 1000),
    "notify_timeout_s": (10.0, 2.0, 60.0),   # one orca call (start notify) at most this long
    # the notify is kept in data/longmove/notify_outbox.json until it is sent (user 2026-12-07: "如果longmove过程中
    # 异常，不就丢失了唤醒消息吗，所以异常要处理呀"): a crash / kill is reported by the next start, a failed send is retried
    "notify_retry_s": (60.0, 10.0, 600.0),   # a failed send: again after this long, then 2x, 4x ... (at most 15 min)
    "notify_tries": (6, 1, 20),              # ... this many sends in all
    "notify_outbox_max_s": (7200.0, 300.0, 86400.0),  # an entry older than this is dropped (logged), not sent
    "outbox_beat_s": (15.0, 5.0, 120.0),     # a running move writes its last state into the outbox this often
    "tick_stall_s": (120.0, 30.0, 900.0),    # no tick finished this long during a move: one stall notice
    # loot after every fight (user 2026-12-07 "注意，打完怪，要loot"; a start's "loot": false skips it for that move)
    "loot": (1, 0, 1),                  # 1: after each fight / retreat pause, loot the party's corpses before walking on
    "loot_yd": (30.0, 5.0, 60.0),       # corpses this close to the main
    "loot_enemy_yd": (20.0, 0.0, 60.0),  # ... and no living hostile this close to the corpse (an elite: twice)
    "loot_enemy_retreat_yd": (40.0, 0.0, 100.0),  # ... the same after a big retreat (loot review 2)
    "loot_reach_yd": (4.0, 1.0, 5.0),   # the looter this close to the corpse: loot (the server wants it next to it)
    "loot_corpse_s": (10.0, 3.0, 60.0),  # one corpse: walk there and loot within this long, else the next one
    "loot_max_s": (30.0, 5.0, 300.0),   # all corpses of one fight within this long, then walk on
    # high-level mobs (Supervisor 2026-12-08 for the user: "终点或路线经过的怪比队伍主力高 5 级以上，就拒绝或绕开";
    # danger.py): hostile mobs this many levels or more above the main, remembered in data/longmove/danger.json; by
    # kind since 2026-12-08 16:12 ("精英、稀有、敌对 NPC 比主力高 3 级以上就拒绝或停下；普通怪要高 7 级以上才拦")
    "danger_levels": (7, 0, 30),        # a normal mob this many levels above the main counts (0: normal mobs never)
    "danger_levels_elite": (3, 0, 30),  # an elite / rare / boss or a hostile NPC (0: never)
    # packs (wow commander 2026-12-12, msg_c68c1cb72e3b plan 3; danger.py in_packs): normal mobs this many levels
    # above the main count when danger_pack_n of them (itself included) stand within danger_pack_yd (0: no packs)
    "danger_pack_levels": (3, 0, 30),
    # no-go zones and detours (wow commander 2026-12-12; zones.py): a walk round the kept zones (zones.json), a move's
    # avoid_zones and (zone_detour_danger 1) the danger check's places; zone_detour_margin yd beyond a zone's edge;
    # zone_detour_max detours inserted while walking one move (then it stops as before)
    "zone_detour_danger": (1, 0, 1),
    "zone_detour_margin": (10.0, 2.0, 100.0),
    "zone_detour_max": (6, 0, 50),
    # wow commander msg_c5a6f7c701cc c): a walk to a detour point of ours (never an end the executor gave) whose
    # path_plan answers partial ending this close to it counts the partial end as the point: the walk goes on
    # (2026-12-13 14:09 / 16:40 / 19:03: 15, 12, 11 yd short, each stopped the whole move)
    "detour_partial_yd": (20.0, 10.0, 60.0),
    # water detours (wow commander 2026-12-13 msg_c9d39565e617: Elwynn / Duskwood, land with roads, but the planned
    # routes went through lakes and rivers again and again): a planned route that passes the water memory, or, the tick
    # the main starts to swim, the stretch of the route ahead that lies more than water_wet_depth_yd under the water's
    # surface for at least water_detour_min_yd, is gone round like a no-go zone (one of zone_detour_max); a start is
    # no longer refused for the memory. None found: the stop says which recorded waypoints route to take instead.
    # 0: as before (the start refused, the route stopped)
    "water_detour": (1, 0, 1),
    "water_detour_min_yd": (15.0, 0.0, 300.0),
    "water_wet_depth_yd": (2.0, 0.5, 20.0),
    # a walk's path_plan that cannot leave the start (wow commander 2026-12-13 msg_cc656844fa69: 10:15 Nesingwary camp,
    # the five on a ledge at z 15 over ground at z 11, path_plan partial 5.7-8.9 yd from the main, three stops; jumped
    # down, the same end planned through): its end within start_jump_yd of the main (or no path at all), and the main
    # or a member start_jump_dz or more above the lowest point known near (a member within 30 yd, the main's own
    # walked points within 20 yd) -> each of those jumps forward once toward that point, then one more plan; still
    # not -> the stop as before, saying a jump was tried. 0: off. 10 yd, 2 yd (the commander said 5 and 3): at 10:15
    # the plan's end lay 5.7-8.9 yd from the main, and the main read 14.0-14.4 over its own walked point at 11.7
    # (2.3-2.7 yd: the snapshot's z is the feet a little above the ledge's floor)
    "start_jump": (1, 0, 1),
    "start_jump_yd": (10.0, 1.0, 50.0),
    "start_jump_dz": (2.0, 1.0, 20.0),
    "danger_pack_n": (3, 2, 20),
    "danger_pack_yd": (30.0, 5.0, 100.0),
    # crowds (wow commander 2026-12-12 msg_d65f7a852fe8, the 17:42 Mirefin wipe; danger.py in_crowds): danger_crowd_n
    # normal mobs (itself included) within danger_crowd_yd at danger_crowd_levels or more above the main (below 0:
    # under it) count too; danger_crowd_n 0: off
    "danger_crowd_n": (0, 0, 40),
    "danger_crowd_levels": (-2, -10, 30),
    "danger_crowd_yd": (30.0, 5.0, 100.0),
    # hostile NPC guards (Supervisor 2026-12-08 after the Tarren Mill Deathguards: "敌对阵营城镇的守卫一律算危险，用更大的
    # 范围"; then "危险 NPC 只算守卫类，也就是敌对、而且除了 gossip 没有任何服务角色的 ... 80 码只在主力还在 80 码外时用")
    "danger_guards_all": (1, 0, 1),       # 1: a hostile NPC guard (roles gossip alone or none) counts whatever its
    #                                       level; 0: the elite line above. All three 0: the whole check is off
    "danger_npc_yd": (80.0, 0.0, 300.0),  # a guard this close to the end / a walk / the path ahead counts while the main
    #                                       is farther than this from it (within it: the usual radius)
    "danger_sightings_moving_s": (3.0, 1.0, 60.0),  # while a move runs the sightings cache is read this often (15 s idle)
    "danger_end_yd": (60.0, 0.0, 300.0),   # a remembered one this close to the end: the start is refused
    "danger_path_yd": (40.0, 0.0, 200.0),  # ... this close to a walk (straight line at the start, the path_plan
    #                                        route when planned, the path ahead in view while walking): refused / stop
    "danger_ahead_yd": (100.0, 20.0, 500.0),  # walking: the mobs in view are checked along this much path ahead
    "danger_merge_yd": (25.0, 5.0, 100.0),    # memory: a sighting this close to a kept place of that mob updates it
    "danger_points_max": (20, 1, 100),        # memory: places kept per mob (a patrol's trail), oldest dropped
    # W-D (Supervisor msg_33f9aaf2a8cc; 2026-12-09 STV: Samantha Swifthoof's places 34 hours old shut the road to
    # Nesingwary for 30 minutes after she had walked on)
    "danger_fresh_s": (120.0, 0.0, 86400.0),  # memory: a place refuses a start / stops a planned route only this long
    #                                           after it was seen; older ones go into the brief (warnings, danger_old:
    #                                           "35 小时前在这附近见过 ...，现在不挡路"); the mobs in view while walking
    #                                           are not affected; a guard's and an elite / rare seed mob's places count however old
    #                                           (W-D fix round). 0: every place counts, however old; with
    #                                           danger_seen_yd 0 too: as before W-D
    "danger_seen_yd": (60.0, 0.0, 100.0),     # memory: a member whose look this round is fresh, read and not cut at 40
    #                                           units (look_full false), alive, this close (3-D) to a place of a mob the
    #                                           record's mobs do not name: the place is dropped (an NPC's place seen in
    #                                           the walk's last 30 s is kept). 60: a continent look sees about 100 yd
    #                                           (the record's range_yd 100), line of sight hides more the farther;
    #                                           = danger_end_yd. 0: never, and the gone places are not used either
    # friendly capitals (Supervisor 2026-12-08, msg_1c5743da3e30: Sewer Beast, a level 50 rare in Stormwind's canals,
    # 57 yd from the flight point, refused every move to node:Stormwind; "在友方主城范围内，稀有怪的半径缩小")
    "danger_capital_yd": (15.0, 0.0, 300.0),  # a rare / elite / boss creature seen in one of danger_capitals counts only
    #                                           this close (the end, the walks, the route, the path ahead; the smaller
    #                                           of this and the usual radius); hostile NPCs and guards keep theirs; 0: off
}
DEFAULTS = {k: v[0] for k, v in DEFAULTS_RANGED.items()}
DEFAULTS["healer"] = "Owenheal"
DEFAULTS["mage"] = "Owenfrost"   # the rest waits for its drink too (rest_mage_mana_pct)
# start notify (user 2026-12-07 via the Supervisor: "实现一个支持 orca cli 发消息的能力，原有的能力不变，是做扩展"): the
# Orca CLI, the sender handle, and who notify.cc: true copies (the Supervisor)
DEFAULTS["orca_exe"] = r"C:\Users\Administrator\AppData\Local\Programs\orca\resources\bin\orca.exe"
DEFAULTS["orca_from"] = "term_8bf39824-9bdd-4c8a-8d75-1af899780300"
DEFAULTS["orca_cc"] = "term_0a4d5663-b194-42d0-8963-a2a310fb77c7"
DEFAULTS["follow_skip"] = ["Owenheal", "Owenfrost"]   # their guards follow the main out of combat themselves
# danger_capital_yd's friendly capitals: the status zone names (the sightings cache keeps its nearest viewer's); []: off
DEFAULTS["danger_capitals"] = list(CAPITALS)
# the Deeprun Tram's exits in its map (client AreaTrigger.dbc 2166 Ironforge side, 2171 Stormwind side)
DEFAULTS["tram_exits"] = [[76.03, 10.5, -4.3], [80.16, 2490.88, -1.86]]
# where the cars stop (points of the executor's trail on the platforms, 2026-12-06 18:31 / 18:40 UTC)
DEFAULTS["tram_platforms"] = [[-12.6, 9.7, -3.6], [-5.1, 2502.9, -3.7]]
# how long each ship waits docked at its stops (fix round of small-3, Supervisor msg_09bdbef6c2cc: a dry wait point is
# used only when the walk from it to the pier point takes less than half of this): the client's TaxiPathNode delay of
# the transport paths' stops (data/coords-1.12.1/coords/out/coords.json flight_paths[].waypoints[].delay; the 1.12
# ships; path: route's info.path, at: the stop's x, y). A stop is the entry within ship_near_yd (2-D) of the pier point,
# one of the segment's path first; none: ship_dock_default_s
DEFAULTS["ship_dock_s"] = [
    {"path": 295, "at": [-3709.5, -575.1], "s": 60, "name": "Menethil Harbor (Menethil - Auberdine)"},
    {"path": 295, "at": [6406.2, 823.1], "s": 60, "name": "Auberdine (Menethil - Auberdine)"},
    {"path": 292, "at": [-3905.2, -585.8], "s": 60, "name": "Menethil Harbor (Menethil - Theramore)"},
    {"path": 292, "at": [-4016.4, -4740.6], "s": 60, "name": "Theramore (Menethil - Theramore)"},
    {"path": 293, "at": [8533.6, 1025.0], "s": 60, "name": "Rut'theran Village (Rut'theran - Auberdine)"},
    {"path": 293, "at": [6594.4, 759.8], "s": 60, "name": "Auberdine (Rut'theran - Auberdine)"},
    {"path": 241, "at": [-1005.6, -3841.7], "s": 60, "name": "Ratchet (Booty Bay - Ratchet)"},
    {"path": 241, "at": [-14277.8, 582.9], "s": 60, "name": "Booty Bay (Booty Bay - Ratchet)"},
    {"path": 303, "at": [-4197.3, 3286.6], "s": 30, "name": "Feathermoon Stronghold (Feathermoon ferry)"},
    {"path": 303, "at": [-4347.8, 2444.4], "s": 60, "name": "Feralas coast (Feathermoon ferry)"},
]


# a dry point on land at a ship stop (wow commander msg_dafe91adf68b a, msg_4b37bf5b641e; 2026-12-14 08:03 Menethil:
# the leave dropped all five into the water beside Serenity's Shore, 12-13 Owenfrost drowned there): the leave is a
# move_to it while the ship is docked (a move_to off a vehicle at a station steps off), and the way ashore of those in
# the water. A stop is the entry whose at is within ship_near_yd (2-D) of where the ship docked; none: leave_transport.
# via: points walked in turn before dry (msg_fb7d28056e44, the navigator's 08:10 test at Menethil's Auberdine berth:
# both a move_to off and leave_transport land at z -14.3 under the hull; under water 26 yd west, then straight up, then
# the shallows south to the shore). Measured points only (07:09 Menethil: the party's ship_wait spot on the Theramore
# pier; 08:10 the navigator's); the others when walked.
DEFAULTS["ship_shore"] = [
    {"at": [-3905.2, -585.8], "dry": [-3894.4, -632.9, 6.4], "name": "Menethil Harbor (Menethil - Theramore)"},
    # msg_83ec6073f7f4 2: off the hull as short a way as works: the navigator 08:23 "x > -3730 the hull takes you
    # back on deck", plus the clear stage's 4 yd arrival tolerance (review-penalty 2): x -3735, not -3738 (08:10)
    {"at": [-3709.5, -575.1], "via": [[-3735.0, -562.0, -12.0], [-3735.0, -562.0, 8.0]], "dry": [-3712.0, -704.0, 6.6],
     "name": "Menethil Harbor (Menethil - Auberdine)"},
]


def _fin(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _num3(q):
    return isinstance(q, list) and len(q) == 3 and all(_fin(x) for x in q)


def _shore_entry(e):
    # review-shore 9: finite numbers only, no unknown keys (a typo like "vias" would drop the leg that matters)
    return (isinstance(e, dict) and set(e) <= {"at", "via", "dry", "name"} and isinstance(e.get("at"), list)
            and len(e["at"]) == 2 and all(_fin(x) for x in e["at"]) and _num3(e.get("dry"))
            and (e.get("via") is None or (isinstance(e["via"], list) and len(e["via"]) <= 5
                                          and all(_num3(q) for q in e["via"])))
            and (e.get("name") is None or isinstance(e["name"], str)))


def _dock_entry(e):
    return (isinstance(e, dict) and isinstance(e.get("s"), (int, float)) and not isinstance(e.get("s"), bool)
            and 5 <= e["s"] <= 600 and isinstance(e.get("at"), list) and len(e["at"]) == 2
            and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in e["at"])
            and (e.get("path") is None or (isinstance(e["path"], int) and not isinstance(e["path"], bool)))
            and (e.get("name") is None or isinstance(e["name"], str)))


def _ok(k, v):
    d = DEFAULTS[k]
    if k == "ship_dock_s":
        return isinstance(v, list) and all(_dock_entry(e) for e in v)
    if k == "ship_shore":
        return isinstance(v, list) and all(_shore_entry(e) for e in v)
    if k in ("tram_exits", "tram_platforms"):
        return isinstance(v, list) and bool(v) and all(
            isinstance(e, list) and len(e) == 3 and all(isinstance(x, (int, float)) for x in e) for e in v)
    if isinstance(d, list):
        return isinstance(v, list) and all(isinstance(x, str) and x for x in v)
    if isinstance(d, str):
        return isinstance(v, str) and bool(v)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    if isinstance(d, int) and not float(v).is_integer():
        return False
    _, lo, hi = DEFAULTS_RANGED[k]
    return lo <= v <= hi


def load(path=CONFIG):
    cfg = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULTS.items()}
    bad = []
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raw = {}
    except (OSError, ValueError) as e:
        return cfg, [f"{path}: {e}"]
    if not isinstance(raw, dict):
        return cfg, [f"{path}: a JSON object is expected"]
    for k, v in raw.items():
        if k not in DEFAULTS:
            bad.append(f"unknown key {k}")
        elif _ok(k, v):
            cfg[k] = int(v) if isinstance(DEFAULTS[k], int) and not isinstance(DEFAULTS[k], bool) else v
        else:
            bad.append(f"bad value for {k}: {v!r}")
    return cfg, bad
