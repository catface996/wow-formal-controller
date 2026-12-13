"""Owentank (tank) decision tree: v1, the old teamfight tank guard (wow/teamfight/lib/tankguard.py and
watch/tank_guard.py, described in 决策树/Owentank-坦克-决策树.md part two), ported 2026-12-04. Part one of that file
is a draft with open questions: not implemented. One action a pass (since 2026-12-06 the guard may run a second pass and send a second one, decide/pairing.py).

  [A0] under water, 20 s of breath or less (30 s when stuck out of a fight or in a travel hold; with the switch
       breath_main_above on, default off: any time when stuck under a main that breathes above it) -> stop_follow,
       then surface (breath.py TABLE; logs 提示 / 重要 / 警告)
  (no position, dead, unreadable, flying, aboard, stale data: the gate stops the round before this tree, decide/gate.py)
  [B] out of combat                                  -> nothing (the tank never follows and never pulls)
  [C] in combat, on ONE locked mob (prepare: lock_step)
      drop_sheep        the mob it auto-attacks is a sheep / gouged with > SHEEP_REENGAGE_S left -> stop_attack
      stop_chase        its attack order is on a fleeing mob with a mob ahead, out of melee reach -> stop_attack
                        (shared.b_stop_chase, the same for all melee; user 2026-12-05)
      lock_out_of_view  the lock is in nobody's view, less than LOCK_GONE_S (a pillar) -> nothing, no new lock
      no_target         nothing to lock (nothing fights the party, or all of it asleep and the only-sheep case
                        below does not hold) -> nothing
      sheep_only        the lock is the only sheep left (sheep_lock, below), within melee reach, the tank's attack
                        not on it yet -> attack it: the hit wakes it (Supervisor msg_b282b61c5973 G1)
      taunt             the lock on another member (any hp: user 2026-12-04 "先普通攻击，再嘲讽"), the tank's own auto-attack on it
                        accepted at least TAUNT_AFTER_ATTACK_S ago (user: "先进行平A一次…必须判断距离够，才能用嘲讽"),
                        within a taunt's spellbook range (less TAUNT_MARGIN_YD), not refused for range on it within
                        TAUNT_FAR_S, out of the global cooldown: Taunt -> Mocking Blow (Battle Stance only,
                        STANCE_OF) -> Sunder Armor (15+ rage) -> Heroic Strike (a fallback only, not the 45-rage dump
                        line), all on the lock (Supervisor msg_01d4ec619ba4 batch 1 T), every TAUNT_RETRY_S; no
                        taunt spell castable: no taunt cast (the round goes to the attack / threat)
      attack            the lock within reach or already attacked: attack it when the tank is not on it yet; out of
                        reach (the server chases it): again every ATTACK_REFRESH_S; a taunt refused for range: again
      interrupt         the lock casting something interruptible within Shield Bash's range less TAUNT_MARGIN_YD, out
                        of the global cooldown: Shield Bash (2026-12-05: only here, no threat filler any more)
      threat            the lock within reach, every THREAT_EVERY_S, out of the global cooldown: [Thunder Clap
                        (Battle Stance only, STANCE_OF), Demoralizing Shout when 2+ mobs fight within THUNDER_YD, no sheep / gouge within SHEEP_NEAR_YD
                        and no idle hostile within the spell's radius + 2 yd; Demoralizing Shout not again within its
                        30 s unless a new mob fights within its radius] Revenge (Defensive State on) -> Battle
                        Shout (not on the tank, the lock on the tank, 25+ rage) -> Heroic Strike (45+ rage) -> Sunder
                        Armor -> Bloodrage (less than 15 rage, hp 50 %+): ONE cast with the rest as fallback
      hit / chase       engaged, nothing to send this round
      far_lock          the lock out of reach, the tank not on it: the FAR_LOCK table, first case that holds decides
                        outranked     a G1 lock (memory lock "outrank", until an attack on it is accepted) still
                                      on an endangered member within OUTRANK_YD, the walk there still pulls nobody
                                      new (walk_clear), not healer_far     -> go now (G1, the user's scorecard 2026-12-08)
                        outranked_blocked  a G1 lock whose walk would now pull a mob -> end it (outrank_blocked, no
                                      kill), drop its focus mark, hold; rule 1 picks again next round
                        sheep_only    the lock is the only sheep left (sheep_lock, below), not opened on yet, its sheep
                                      mark still on (its last SHEEP_REENGAGE_S too), the walk there pulls nobody new
                                      (walk_clear) and, with heal_reach on, not healer_far -> go now, in an instance
                                      too: the one exception to in_instance (Supervisor msg_b282b61c5973 G1); once
                                      opened, or its mark gone (awake), the usual rows
                        sheep_blocked the same lock, the walk not clear (or healer_far) -> stay, no order (the user's
                                      "走不通就等"; it holds in the sheep's last SHEEP_REENGAGE_S, when update_lock keeps
                                      the lock without judging the case: review-sheep-only-20261211 low 1)
                        instance_on_member  not map 0 / 1, it fights a member, it has not come (watched PULL_WATCH_S,
                                      less than COMING_MIN_YD closer over COMING_WINDOW_S), no not-started hostile
                                      within PICK_IDLE_YD of it or on the way -> go (G2, the user decided 2026-12-08
                                      by the scorecard, Supervisor msg_55b3a13596e0: three wipes, 2026-12-06 / 07 / 08);
                                      never a lock only a status lists (its hidden neighbours are hidden too)
                        hidden_on_member  not map 0 / 1, a lock only a member's status lists (Supervisor
                                      msg_a988fd77cfd8 F3), that status puts it within HIDDEN_AT_MEMBER_YD of the
                                      member it attacks, no not-started hostile within PICK_IDLE_YD of that spot nor
                                      on the way -> attack it by id, again every ATTACK_REFRESH_S until accepted
                                      (Supervisor msg_172a340b7198 2)
                        in_instance   not map 0 / 1                       -> stay (user 2026-12-06 "在副本中，拉怪的时候，
                                                                             等怪自己过来，tank不要走上去")
                        unseen        a lock only a member's status lists, the status gave no position (every row
                                      below reads the lock's position): within HIDDEN_OPEN_YD (30 yd) of the member it
                                      attacks by that status -> wait TANK_WAIT_S, then attack it by id (as above);
                                      farther, or no distance given -> stay (Supervisor msg_172a340b7198 2; never a
                                      walk to a point nobody knows)
                        next_in_fight a lock died in this fight, it fights a member, the way there passes no
                                      not-started hostile (PICK_IDLE_YD), it is not healer_far
                                                                          -> go now, also to meet it (user 2026-12-07)
                        coming        COMING_MIN_YD closer over COMING_WINDOW_S, or first watched < PULL_WATCH_S ago
                                                                          -> stay until it is in reach
                        on_healer     it hits Owenheal                    -> go now
                        near_mob      switch near_mob_over_far_lock (off), healer_far holds, a mob fighting the
                                      party within TAUNT_REACH_YD         -> lock that one, attack it
                        healer_far    switch heal_reach (off): it stands more than HEALER_REACH_YD from Owenheal
                                      and no nearer it than the tank      -> stay, no order (Supervisor 2026-12-08)
                        other_wait                                        -> wait TANK_WAIT_S, then go
                        "go" = attack it, the server walks the tank there (no move_to is ever sent); the wait counts
                        from the round it stopped coming

Heal reach, behind the switch heal_reach in decide/config.json (Owentank; default off: the tank fights as before;
Supervisor msg_5b8a89fba339: not live until the user answers whether a mob hitting the tank may replace a far lock,
the switch near_mob_over_far_lock, also default off) (Supervisor for the user 2026-12-08, msg_88a56faeb3e7, after the
tank died 17:42 in Hillsbrad about
100 yd from Owenheal, AgentIssue wow:issue:tank-far-from-healer-retreat-stuck:20261208T1742Z): on a continent the
tank steps out to a far lock (next_in_fight, other_wait) only when the lock, where the walk ends, stands within
HEALER_REACH_YD of Owenheal (the healer's 40 yd spell range less 10 yd); farther, it stays and sends nothing that
round (healer_far), unless the walk ends nearer Owenheal than the tank stands now (Supervisor msg_88da2633cd91 item
3: the tank already 60 yd off, the lock between them). The on_healer row is not limited: that mob is at the healer
already. With near_mob_over_far_lock on, a far lock that healer_far holds gives way to a mob fighting the party within
melee reach of the tank (row near_mob: the far lock ends "near_mob", no kill; the near one is locked and attacked).
No Owenheal to stay near
(dead, a ghost, on another map, on a flight path or aboard, not in the record): no limit. Owenheal's position not
read: the tank stays, for HEALER_UNREAD_S at most (then, e.g. disconnected: no limit). The 4 s count of other_wait
runs on meanwhile (the lock has stopped coming), so once the healer is near enough the tank goes at once if the lock
has stood that long. A lock that ended other than dead while the tank's attack order was on it (gone behind a pillar,
stopped fighting, a sheep) leaves that order "stale": locked again, it is not "attacking" (on_lock) until a new
attack is accepted, so a far one goes through FAR_LOCK instead of the 4 s chase refresh (review-tank-healer-reach item
4; heal_reach only). near_mob covers only a far lock the tank is not on yet: while it chases a lock it already
attacks (the attack rule's 4 s refresh), a mob hitting it is still left alone. In a retreat a stuck leg of the tank's
way back turns its walk toward Owenheal (shared.r_walk stuck_to; behind its own switch retreat_stuck_to, default off,
Supervisor msg_1d63b9bd5104) instead of skipping to its next point.
Held in place in a retreat (Supervisor for the user 2026-12-08, msg_1f58903c6869, shared.holding: a root / stun
debuff by name; switch retreat_rooted, off by default): rooted, it auto-attacks the nearest mob attacking it within shared.HIT_BACK_YD
(shared.r_hit_back; no Taunt, Shield Bash or other ability), stunned it sends nothing; the leg is walked again
once the hold ends.

The lock (rule 1, user 2026-12-04: "每次只锁定一个目标，直到目标死亡，再更换最近的目标"): one mob until it dies, then the
next mob fighting the party, chosen (user 2026-12-05 "按这个改，目标就是尽快干死一个，但是不能招惹更多") as the quickest
kill within EASY_PICK_YD of the tank: least hp % x RANK_COST (normal 1, elite / rare 3, boss 10), then the nearest;
never one whose spot has a hostile mob that has not started within PICK_IDLE_YD while that mob is farther than
PICK_IDLE_YD from the tank now (walking there would stir it); none of them: the nearest, as before. No mob of the
record fights the party, but a member's status lists an attacker nobody's look shows (seen: false, e.g. behind a
wall; Supervisor msg_a988fd77cfd8 F3): that one is the lock (status_only / hidden_lock: the one the tank already
attacks, else the nearest with a position), read from the status entry (name, level, the position when the status
gave one; no hp, no rank: a normal mob); with a position it goes through the rules like any lock (in an instance
not G2: the row hidden_on_member instead), without one the far-lock rows hidden_on_member (instances: within
HIDDEN_AT_MEMBER_YD of its member by that status) and unseen (continents: within HIDDEN_OPEN_YD, after TANK_WAIT_S)
attack it by id. A mob the record lists always goes first: a hidden one is taken only when
there is no other, and it ends ("hidden_yield", no kill) the round a usable mob of the record fights the party, which
rule 1 then picks as if no lock had been there (review-guard-hp0-20261211 item 1: kept by rule 1, the tank idled or
chased an unseen mob while a seen one hit it); else it is kept until it dies, leaves every status and look for
LOCK_GONE_S, or a look shows it (then a lock like any other). A lock the tank saw die is not taken again from a
status read before that round (read_before_kill; review-guard-hp0-20261211 low 1). The first lock
of a fight is the mob the tank already attacks, if it fights (with heal_reach on: not a stale order's mob unless it
stands within TAUNT_REACH_YD). A mob
hitting Owenheal (or anyone) never makes the tank switch, except under G1 (live by the user's scorecard decision
2026-12-08, Supervisor msg_55b3a13596e0 item 2; outrank / outranking): a mob within OUTRANK_YD (15 yd) of the tank
that hits Owenheal, or another member below OUTRANK_HP %, and outranks the lock (a higher rank by RANK_COST, or the
same rank and OUTRANK_LEVELS levels above) takes the lock (not from a lock at OUTRANK_KEEP_HP % or less, only when a
taunt can follow: taunt_ready, and beyond TAUNT_REACH_YD only when walking there pulls nobody new: walk_clear; the
far-lock row outranked then walks to it at once).
Only sheep left (Supervisor msg_b282b61c5973 G1, for the user's rule via msg_15b81ba90095 "当还有被变羊后的怪没有击杀
的时候，不能向下一个目标移动，要把变羊后的怪物也击杀"; the log check of 2026-12-11: 50 such gaps in a day, the party idle a
median 12 s, then the lock in the sheep's last 2 s, and 9 times it woke and hit a member first): rule 1 finds no mob
to lock and no attacker only a status lists, every mob of the record that fights the party is a sheep and no gouge
mark is out anywhere (sheep_left): the tank locks one of them at once (sheep_lock, memory lock "sheep_only"), the
nearest to the tank, then the lowest id, but only one whose walk pulls nobody new (walk_clear: no not-started
hostile within PICK_IDLE_YD, 15 yd, of it, the radius of pick_lock's stirs and of G2's instance walk, nor on the
straight way there) and, with the switch heal_reach on, not too far from Owenheal (healer_far_at). None of them:
it waits as before (no_target; a sheep is a mob again in its last SHEEP_REENGAGE_S). Within melee reach the rule
sheep_only attacks it, farther the far-lock row sheep_only goes at once, in an instance too, but only while the walk
is clear (walk_clear and the heal reach asked by the row itself every round, also in the sheep's last
SHEEP_REENGAGE_S, when the case is no longer judged); not clear, the row sheep_blocked holds until it is clear or the
mark is gone (review-sheep-only-20261211 low 1: in those 2 s, the tank's attack refused, the row walked to it past a
mob that had come near; the user's rule "走不通就等"). A second sheep stays
asleep (no AoE within SHEEP_NEAR_YD of it) until the first dies or it is in its last SHEEP_REENGAGE_S. Until the
tank has opened on it (its attack accepted and the sheep within TAUNT_REACH_YD: the hit lands; memory lock
"opened") the case is judged again every round, and the round it no longer holds the lock ends "sheep_yield" (no
kill; with the auto-attack on it drop_sheep stops it). Once opened it is kept like any lock while its sheep mark
lasts (a gouge on it still ends it "controlled"), and the tank publishes the "woken" mark on it (decide/marks.py,
sheep_woken): read_all then leaves it out of "sheep" for every guard, so the mage, the paladin and the rogue follow
the tank's lock as on any mob (with their threat waits), and the mage withdraws its own sheep there.
The lock ends when the mob
  outranked  G1 above (no kill)
  outrank_blocked  a far G1 lock whose walk would now pull a mob is given back (FAR_LOCK row outranked_blocked)
  hidden_yield  a lock only a status lists, the round a usable mob of the record fights the party (no kill)
  dies       it vanished from the record, last seen with hp <= DEAD_HP % or within DEAD_NEAR_YD of the tank
  is gone    it vanished otherwise and stayed out of every member's view LOCK_GONE_S
  evades     no party target for LOCK_IDLE_S and farther than LOCK_EVADE_YD (near the tank: stunned or fleeing, kept)
  sleeps     a sheep / gouge mark (decide/marks.py), unless a sheep in its last SHEEP_REENGAGE_S (a gouge: never)
             or the only-sheep lock below ("controlled")
  sheep_yield  an only-sheep lock the tank has not opened on yet, the round that case no longer holds (no kill)
  fight over the fight clock says the fight is over
  near_mob   (switch near_mob_over_far_lock) the heal reach holds it and a mob in melee reach takes its place: no kill
  flees      it flees (shared.fleeing: <= 30 % hp, no target, running from the party) with a hostile mob that has not
             started within 20 yd of its path ahead: no chase (user 2026-12-05 "追的前提是前方没有更多的怪"); with
             nothing ahead it is kept and chased as before
While a lock is in view it is published as the "focus" mark for FOCUS_S (data/marks/Owentank.json): the mage does not
sheep it.

Differences from v1 and why:
  - v1 sent taunt + attack + threat cast in one round. One action a round now (user rule), by priority:
    stop_attack on a sheep > taunt > attack > interrupt > threat cast. "Attacking" is the last attack / stop_attack the server
    accepted (shared.learn_common: memory["attacking"], memory["attack_t"]).
  - The record lists only living mobs: v1 released a lock when its corpse was seen; here a lock that vanishes is a
    death when it was last seen low or next to the tank, else a pillar (LOCK_GONE_S).
  - A threat / taunt spell that costs more rage than the tank has is left out of the cast (no wasted calls); a cast
    with nothing left is not sent.
  - Mobs fighting the party: any mob whose target is a member (v1: hostile ones only; a neutral mob that attacks is
    fighting too).
  - "Every N s" against rounds that come once a second, a little late: the taunt retry and the 4 s attack refresh and
    the 4 s wait take shared.TICK_SLACK_S off (the round at about N s); the threat rotation keeps v1's strict 1.2 s,
    i.e. every second round, which also leaves the 0.8 s global cooldown (shared.GCD_BY_MEMBER) time to run out.
Taunt / threat timers are stamped when the rule picks the cast (as v1 did): the chosen action is always sent.

Changes of 2026-12-04 (user rules and reviews/review-trees-20261204.md):
  - user: "打治疗的怪，如果是tank主抗的，tank自己抢回来"; "怪在打法师，血量不低的时候，不需要tank或者骑士救" (the tank
    does not go after a mob that is not its lock); then, asked whether the lock on the mage is taunted off too:
    "先普通攻击，再嘲讽，保证普通攻击是让tank近身到目标，确保嘲讽生效": the lock is taunted off any member, always
    after the tank's own attack on it has walked it in (TAUNT_AFTER_ATTACK_S, the taunt's range); while a taunt is
    wanted and the tank is still out of its reach, the attack is sent again every ATTACK_CLOSE_S to keep it closing in.
  - live 13:57:53-13:58:23: a lock 5-6 yd away got 31 "out of range" Taunts in a row and no attack. A taunt spell is
    tried only within its spellbook range less TAUNT_MARGIN_YD; refused for range / sight -> no taunt on that mob for
    TAUNT_FAR_S and attack it again (the server walks in).
  - issue 4: no taunt / threat cast inside the global cooldown (shared.gcd); the attack still goes out.
  - issue 6: Thunder Clap / Demoralizing Shout only without an idle hostile within their radius + 2 yd.
  - issue 12: only a sheep counts as a mob again in its last SHEEP_REENGAGE_S; a gouge is kept off to its end.
  - a mob called dead by the server is dropped (shared.drop_dead): the lock ends as dead. A mob read with hp 0 is
    alive (the record lists no corpses) and is locked and hit like any other (Supervisor msg_a988fd77cfd8 F1, after
    Gnomeregan 2026-12-11 03:55: a 0 % elite hit the tank ~95 s while the tank stood in no_target).

Rotation of 2026-12-05 (user "优化技能组合", "先从盗贼和坦克开始"; today since 00:00 UTC: Shield Bash 199 accepted,
Demoralizing Shout 47, Sunder Armor 43, Heroic Strike 0; a Deadmines fight read live at 13:07-13:08: the tank's rage
stays between 1 and 20, and Defensive State, the block / dodge / parry aura that opens Revenge, is on most rounds):
  - Shield Bash only interrupts (the interrupt rule above). As the threat filler it took the 10-15 rage that Sunder
    Armor needed, and it was cooling when a caster cast.
  - Revenge first while Defensive State is on: 5 rage, the most threat per rage. The aura comes in the status the
    collector already reads (status.reactive says the same, but the collector does not keep that field).
  - Bloodrage (no cost, 60 s cooldown, some health) while the rage cannot pay Sunder Armor: the fight starts at 0.
  - Heroic Strike only from 45 rage, as a rage dump before Sunder Armor.
  - Battle Shout when it is not on the tank, the lock is on the tank and 25+ rage leaves Sunder Armor paid after it;
    judged on the next status reads like the rogue's Slice and Dice (shared.self_buff_check: a miss waits 30 s,
    twice as long each miss in a row).
  - Demoralizing Shout not again within its duration (30 s, skill file duration_s) unless a mob fighting within its
    radius was not among the ones the last one reached (demo_on; live 13:39:42 / 13:39:44 and 13:39:55 / 13:39:57: cast
    twice 2 s apart, 10 rage each, while Thunder Clap was cooling). The mobs' debuffs cannot be read.

Stance (Supervisor for the user 2026-12-08, skills audit T1, reviews/skills-audit-20261208.md): Thunder Clap and
Mocking Blow are cast only while the tank's own auras show Battle Stance (STANCE_OF, castable, taunt_reach_any).
The server is cmangos with the 1.12 rules (Tactical Mastery sits in the warrior's Arms tree, Taunt reaches 5 yd),
where both need Battle Stance; the tank stays in Defensive Stance (this guard never changes stance), and the
server still answered "OK queued" to both (199 / 185 accepted since 12-04): the casts did nothing. In a 30-min
probe (snapshot rage around each accepted cast) the one Mocking Blow was followed by a 14 rage fall in 2.5 s, one
Sunder Armor's worth, not Sunder + Mocking Blow. Now, Defensive Stance on: a Taunt cooling leaves no taunt this
round (taunt_t is not stamped by a cast that does nothing; the round goes to the attack / threat), and the AoE
part of the threat cast is Demoralizing Shout alone. The target lock, the taunt's conditions and timing are the
user's rules and are unchanged."""
import math

from decide.tree import HOLD, Group, Rule
from . import breath
from . import shared as S
from .shared import dist

SELF, HEALER = "Owentank", "Owenheal"
TAUNT, MOCKING_BLOW = "Taunt", "Mocking Blow"
THUNDER_CLAP, DEMO_SHOUT = "Thunder Clap", "Demoralizing Shout"
SUNDER, HEROIC_STRIKE, SHIELD_BASH = "Sunder Armor", "Heroic Strike", "Shield Bash"
REVENGE, BLOODRAGE, BATTLE_SHOUT = "Revenge", "Bloodrage", "Battle Shout"
DEFENSIVE_STATE = "Defensive State"   # the aura a block / dodge / parry gives for 5 s: Revenge is usable meanwhile
TAUNTS = (TAUNT, MOCKING_BLOW)
BATTLE_STANCE = "Battle Stance"
STANCE_OF = {THUNDER_CLAP: BATTLE_STANCE, MOCKING_BLOW: BATTLE_STANCE}  # 1.12: only in that stance (2026-12-08);
                                                                       # cast only while the tank's auras show it

TAUNT_REACH_YD = 6.0        # melee reach (Taunt / Mocking Blow / melee range 5 + 1): attack, threat casts
TAUNT_MARGIN_YD = 0.5       # a taunt is tried only within its spellbook range less this (Taunt 5 yd: 4.5 yd)
TAUNT_RANGE_DEFAULT_YD = 5.0
TAUNT_FAR_S = 3.0           # a taunt refused for range / sight on a mob: no taunt on it for this long, attack it
TAUNT_RETRY_S = 2.5          # after a taunt: the next one no sooner (the mob's new target shows in the data a round
                             # or two later; with the warrior's 1 s cooldown a 1 s retry burnt Mocking Blow on a
                             # mob the Taunt had already taken)
TAUNT_AFTER_ATTACK_S = 0.8  # user 2026-12-04: auto-attack first; taunt from the round after the attack was accepted
TANK_WAIT_S = 4.0           # the far lock stopped coming and is not on Owenheal: wait this long first
HEALER_REACH_YD = 30.0      # continents: step out only to a lock this close to Owenheal (Supervisor 2026-12-08:
                            # the healer's 40 yd spell range less 10 yd)
HEALER_UNREAD_S = 10.0      # Owenheal's position not read this long (offline): the reach no longer holds the tank
REACH_SWITCH = "heal_reach"                   # decide/config.json Owentank: the heal reach on (default off)
NEAR_SWITCH = "near_mob_over_far_lock"        # ... a mob in melee reach replaces a far lock held by it (default off)
HEALER_CHECK_GAP_S = 4.0    # ... counted over rounds this close together only (the gate skips rounds: a flight); a
                            # read that times out stretches a collector round to about 2.8 s (deadline 2 s + 1 s
                            # poll), so 4 s keeps those counting (review-tank-healer-reach-final item 1)
COMING_WINDOW_S = 2.0       # "coming": it got COMING_MIN_YD closer to the tank over the last COMING_WINDOW_S
COMING_MIN_YD = 1.5
PULL_WATCH_S = 2.0          # a far lock counts as coming this long after it is first watched (no trend yet)
WATCH_GAP_S = 4.0           # not watched this long (an earlier fight, another lock meanwhile): watch it afresh. Not
                            # COMING_WINDOW_S: a read that times out stretches a collector round to ~2.8 s, and a
                            # 2 s gap restarted the watch every such round (coming forever: G2 merged with
                            # test_owenheal_reads_timing_out_still_reach_the_10_s)
THREAT_EVERY_S = 1.2
THUNDER_YD = 8.0            # Thunder Clap radius: 2+ mobs fighting within it
DEMO_YD = 10.0              # Demoralizing Shout radius (skill file radius_yd first)
DEMO_DURATION_S = 30.0      # Demoralizing Shout lasts this long (skill file duration_s first): no second one meanwhile
                            # unless a mob fighting within its radius was not there at the last one (2026-12-05)
SHEEP_NEAR_YD = 10.0        # a sheep / gouged mob this close: no Thunder Clap / Demoralizing Shout
SHEEP_REENGAGE_S = 2.0      # a sheep counts as a mob again in its last 2 s (a gouge does not, issue 12)
LOCK_GONE_S = 3.0           # the lock vanished (not a death): keep it this long (a pillar)
LOCK_IDLE_S = 6.0           # the lock in view with no party target this long ...
LOCK_EVADE_YD = 15.0        # ... and farther than this from the tank: it evaded, release
DEAD_HP = 20                # a lock that vanishes, last seen with hp <= this % ...
DEAD_NEAR_YD = 8.0          # ... or within this many yards of the tank, died (the record lists no corpses)
ATTACK_REFRESH_S = 4.0      # attacking the lock but out of reach: send attack again this often
ATTACK_CLOSE_S = 2.0        # a taunt wanted, the tank on the lock but still out of the taunt's reach: attack again
FOCUS_S = 4.0               # the focus mark is valid this long, refreshed every round
LOCK_ENDED_KEEP = 5
STATUS_LAG_S = 3.0          # a kill: a status of unknown age does not lock the dead mob again this long (the collector
                            # keeps a status's attackers 2 x poll_s + 1 s: 3 s at poll_s 1; review-guard-hp0 low 1)
CONTINENTS = (0, 1)         # Eastern Kingdoms, Kalimdor; any other map is an instance: a far lock is not walked to
                            # (G2: unless instance_on_member)
HIDDEN_AT_MEMBER_YD = 8.0   # in an instance a lock only a status lists is attacked only this close to the member it
                            # hits, by that status (it is at the member; Supervisor msg_172a340b7198 2)
HIDDEN_OPEN_YD = HEALER_REACH_YD   # on a continent, without a position: no farther than this from that member (the
                            # far table's 30 yd), then the TANK_WAIT_S wait (Supervisor msg_172a340b7198 2)
# a new lock (user 2026-12-05 "按这个改，目标就是尽快干死一个，但是不能招惹更多"): the quickest kill within EASY_PICK_YD
# of the tank, by hp % x RANK_COST (look gives hp % only; an elite has about 3x a normal mob's hp), never one whose
# spot has a hostile mob that has not started within PICK_IDLE_YD while that mob is farther than PICK_IDLE_YD from the
# tank now (walking there would bring it in); none of them: the nearest, as before
EASY_PICK_YD = 10.0
PICK_IDLE_YD = 15.0
RANK_COST = {"normal": 1.0, "elite": 3.0, "rare": 3.0, "rare_elite": 3.0, "boss": 10.0}
# G1 (live: the user's scorecard decision 2026-12-08, Supervisor msg_55b3a13596e0 item 2): a mob more dangerous than
# the lock (outranks: a higher rank by RANK_COST, or the same rank and OUTRANK_LEVELS above it) takes the lock when it
# hits Owenheal (any hp) or another member below OUTRANK_HP %, and stands within OUTRANK_YD of the tank. Within
# TAUNT_REACH_YD the tank attacks and taunts it where it stands; farther (a far lock) only when walking there pulls
# nobody new (walk_clear), and then the far-lock table walks to it at once (row outranked)
OUTRANK_LEVELS = 2
OUTRANK_HP = 50
OUTRANK_YD = 15.0           # was TAUNT_REACH_YD 6 yd on the branch; the scorecard: "距离条件由 6 码放宽到 15 码"
                            # (Gnomeregan 2026-12-08 21:21: the mob on the healer stood 21 yd off)
OUTRANK_KEEP_HP = 20        # G1: a lock at this hp % or less is finished first (a second or two), not handed over
WALK_IN_SEEN_S = 1.0        # G1 beyond melee reach: a candidate whose track (S.fleeing) has no point this old is too
                            # new to tell whether it runs in: not taken yet (review-tank-g1-15yd item 1)
# the single-target rotation (2026-12-05), rage in the spellbook's units (x10)
HS_DUMP_RAGE = 450          # Heroic Strike only from 45 rage (before Sunder Armor): rage that would go to waste
TAUNT_SUNDER_RAGE = 150     # behind the taunt (msg_01d4ec619ba4 batch 1 T): Sunder Armor only with 15+ rage
BATTLE_SHOUT_RAGE = 250     # Battle Shout (10) only with Sunder Armor (15) still paid after it
BLOODRAGE_BELOW_RAGE = 150  # Bloodrage while the rage cannot pay Sunder Armor ...
BLOODRAGE_MIN_HP = 50       # ... and the tank's hp is at least this (it costs health)
REVENGE_MIN_LEFT_S = 1.0    # Revenge while Defensive State has at least this long left


# ---------- what the rules look at ----------
def fight(c):
    return c.flags.get("fight")


def asleep(c):
    """{mob id: until} of the mobs damage would wake: anyone's sheep or gouge marks (the latest until wins)."""
    out = {}
    for k in c.marked("sheep", "gouge"):
        out[k] = max(float((c.marks.get(kind) or {}).get(k, 0.0)) for kind in ("sheep", "gouge"))
    return out


def usable(c, x, sleep):
    """A mob the tank may lock and hit: not asleep, or a sheep (not gouged) in its last SHEEP_REENGAGE_S."""
    if x["id"] not in sleep:
        return True
    return x["id"] not in c.marked("gouge") and sleep[x["id"]] - c.now <= SHEEP_REENGAGE_S


def rage(c):
    """Rage now, in the spellbook's units (x10), or None when the record does not say."""
    p = c.me.get("power") or {}
    cur = p.get("cur")
    return float(cur) if p.get("type") == "rage" and isinstance(cur, (int, float)) and not isinstance(cur, bool) else None


def castable(c, names, yd=None):
    """The spells of `names` (in order) the tank knows, that no recent failure marked, whose stance (STANCE_OF) is on
    and whose cost the rage pays; yd given: only those whose spellbook range (less TAUNT_MARGIN_YD) reaches that far
    (the taunts)."""
    r = rage(c)
    out = []
    for n in names:
        s = c.spell(n)
        if not s or not c.ready(n) or not stance_ok(c, n) or (r is not None and float(s.get("cost") or 0) > r):
            continue
        if yd is not None and yd > taunt_reach(s):
            continue
        out.append(n)
    return out


def stance_ok(c, name):
    """The stance the spell needs (STANCE_OF) shows in the tank's auras, or it needs none. Auras not read: not on."""
    need = STANCE_OF.get(name)
    return need is None or my_aura(c, need) is not None


def taunt_reach(s):
    """How far a taunt spell is tried: its spellbook range less TAUNT_MARGIN_YD (Taunt: 5 -> 4.5 yd)."""
    rng = float(s.get("range") or 0) or TAUNT_RANGE_DEFAULT_YD
    return rng - TAUNT_MARGIN_YD


def cast(names, target, why):
    """One cast action: the first spell, the others as its fallback (a self-centred spell gets no target)."""
    a = {"do": "cast", "spell": names[0], "target": target, "why": why}
    if len(names) > 1:
        a["fallback"] = [{"spell": n, "target": target} for n in names[1:]]
    return a


def lock(c):
    return c.flags.get("lock")


def in_reach(c):
    return bool(lock(c)) and c.flags["yd"] <= TAUNT_REACH_YD


def on_lock(c):
    """The tank's auto-attack is on the lock (the last attack the server accepted), and not a stale order left from
    an earlier lock on the same mob (end_lock)."""
    return bool(lock(c)) and c.memory.get("attacking") == lock(c)["id"] and c.memory.get("attack_stale") != lock(c)["id"]


def engaged(c):
    return in_reach(c) or on_lock(c)


def far(c):
    return bool(lock(c)) and not engaged(c)


def victim(x):
    return x.get("attacking")


# ---------- the lock ----------
def end_lock(c, lk, why):
    c.memory.pop("lock", None)
    if why != "dead" and reach_on(c) and c.memory.get("attacking") == lk["id"]:
        c.memory["attack_stale"] = lk["id"]  # a new attack must walk it in again if it is locked again (on_lock)
    ended = (c.memory.get("lock_ended") or [])[-(LOCK_ENDED_KEEP - 1):]
    c.memory["lock_ended"] = ended + [{"t": c.now, "id": lk["id"], "name": lk.get("name"), "why": why}]
    if why == "dead":
        c.memory["kills"] = c.memory.get("kills", 0) + 1   # locks killed in this fight (far lock: next_in_fight)
        # when: status_only leaves it out of the statuses read before this round (review-guard-hp0-20261211 low 1)
        killed = {k: v for k, v in (c.memory.get("killed") or {}).items() if c.now - v["t"] <= S.DEAD_FORGET_S}
        killed[str(lk["id"])] = {"t": c.now, "src": record_ts(c)}
        c.memory["killed"] = killed


def record_ts(c):
    """The ts of the record this round reads (when the collector's round began; a status's age counts from it)."""
    ts = (c.info.get("source") or {}).get("ts")
    return float(ts) if isinstance(ts, (int, float)) and not isinstance(ts, bool) else c.now


def kill_cost(x):
    """How much there is left to kill: hp % x RANK_COST (unknown hp: 100 %; unknown rank: a normal mob)."""
    hp = x.get("hp_pct")
    hp = float(hp) if isinstance(hp, (int, float)) and not isinstance(hp, bool) else 100.0
    return hp * RANK_COST.get(x.get("rank") or "normal", 1.0)


def stirs(c, y, idle):
    """Locking y would bring the tank near a mob that has not started: one within PICK_IDLE_YD of y that is farther
    than PICK_IDLE_YD from the tank now. -> that mob or None."""
    me = c.my["pos"]
    return next((z for z in idle if dist(z["pos"], y["pos"]) <= PICK_IDLE_YD and dist(z["pos"], me) > PICK_IDLE_YD),
                None)


def idle_hostiles(c):
    """Hostile mobs that have not started: not fighting the party, not under crowd control, not fleeing."""
    fight, ctl, flee = S.fighting_ids(c), S.controlled(c), set(S.fleeing(c))
    return [z for z in c.mobs if z.get("pos") and z.get("reaction") == "hostile" and z["id"] not in fight
            and z["id"] not in ctl and z["id"] not in flee]


def pick_lock(c, cands):
    """A new lock among the mobs fighting the party: within EASY_PICK_YD of the tank and stirring nobody, the least
    kill_cost (then the nearest); none of them: the nearest, as before. -> (mob, why text)."""
    me, idle = c.my["pos"], idle_hostiles(c)
    near = [y for y in cands if dist(y["pos"], me) <= EASY_PICK_YD and not stirs(c, y, idle)]
    if near:
        x = min(near, key=lambda y: (kill_cost(y), dist(y["pos"], me), y["id"]))
        why = f"quickest kill of {len(near)}: {x.get('hp_pct')} % {x.get('rank') or 'normal'}" if len(near) > 1 else ""
        return x, why
    x = min(cands, key=lambda y: (dist(y["pos"], me), y["id"]))
    return x, ("nearest: none within 10 yd that stirs nobody" if len(cands) > 1 else "")


def update_lock(c):
    """Rule 1. memory["lock"] = {"id", "name", "t0", "seen" (last round it fought the party), "hp", "yd" (at the last
    sighting), "away" (first round it was out of view), "sheep_only" / "opened" (sheep_lock / sheep_woken)}. ->
    (locked mob or None, why): "kept", "first", or the old lock's end (dead, gone, controlled, not_fighting,
    hidden_yield, sheep_yield) when this round took a new one; (None, "kept_out_of_view") while the lock is behind a
    pillar; (None, end or None) when nothing is left to lock."""
    m, now, me = c.memory, c.now, c.my["pos"]
    sleep = asleep(c)
    lk, ended = m.get("lock"), None
    cands = [y for y in c.mobs if victim(y) and y.get("pos") and usable(c, y, sleep)]
    if lk:
        x = next((y for y in c.mobs if y["id"] == lk["id"]), None)
        if x is not None:
            lk.pop("status_only", None)   # somebody's look shows it now: a lock like any other
        elif lk.get("status_only"):
            x = next((y for y in status_only(c) if y["id"] == lk["id"]), None)   # still only in a status
        if x is None:
            low = lk.get("hp") is not None and lk["hp"] <= DEAD_HP
            said = lk["id"] in (c.flags.get("dead") or ()) or \
                (lk.get("status_only") and lk["id"] in (c.memory.get("dead") or {}))   # an unlisted one: memory only
            if low or lk.get("yd", math.inf) <= DEAD_NEAR_YD or said:
                ended = "dead"
            elif lk.get("status_only") and cands:
                ended = "hidden_yield"   # out of the statuses too, a mob of the record fights the party: that one now
            else:
                lk.setdefault("away", now)
                if now - lk["away"] < LOCK_GONE_S:
                    return None, "kept_out_of_view"  # behind a pillar for a moment: no new target meanwhile
                ended = "gone"
        elif x.get("status_only") and cands:
            # a hidden lock is the last resort only (review-guard-hp0 item 1): a mob of the record fights the party,
            # so the hidden one ends at once, no kill, and rule 1 picks from the record as if it had never been locked
            ended = "hidden_yield"
        elif not usable(c, x, sleep) and not (lk.get("sheep_only") and sheep_kept(c, lk, x, sleep, cands)):
            # an only-sheep lock not opened on yet whose case is over gives way (no kill); else a sheep / gouge
            ended = "sheep_yield" if lk.get("sheep_only") and x["id"] not in c.marked("gouge") else "controlled"
        elif x["id"] in S.no_chase(c):
            ended = "fled"  # it flees with a mob ahead: no chase (user 2026-12-05), the next mob fighting the party
        else:
            lk.pop("away", None)
            d = dist(x.get("pos"), me)
            lk["hp"], lk["yd"] = x.get("hp_pct"), d
            if victim(x) or (lk.get("sheep_only") and x["id"] in sleep):
                lk["seen"] = now   # an only-sheep lock on a sheep without a target (sheep_left) is not "not fighting"
            if now - lk["seen"] <= LOCK_IDLE_S or d <= LOCK_EVADE_YD:
                return x, "kept"
            ended = "not_fighting"
        end_lock(c, lk, ended)
    if not cands:
        x, why = hidden_lock(c, sleep, ended)
        return (x, why) if x is not None else sheep_lock(c, sleep, ended)   # only sheep left: open on one (G1)
    cur = m.get("attacking")
    # the mob the tank already attacks is the first lock, unless that order is stale (end_lock): then pick_lock
    # chooses, e.g. a mob hitting the tank point-blank rather than the old one far off (follow-up review item 1); a
    # hidden lock that gave way counts as none (the record's first lock, as before it was taken)
    x = next((y for y in cands if y["id"] == cur and (not lk or ended == "hidden_yield")
              and (m.get("attack_stale") != cur or dist(y["pos"], me) <= TAUNT_REACH_YD)), None)
    pick_why = ""
    if x is None:
        x, pick_why = pick_lock(c, cands)
    take_lock(c, x, pick_why)
    return x, ended or "first"


def take_lock(c, x, pick_why):
    """x is the lock from this round (memory["lock"]); pick_why (how it was chosen) goes into the attack's why."""
    c.flags["lock_pick"] = pick_why
    c.memory["lock"] = {"id": x["id"], "name": x.get("name"), "t0": c.now, "seen": c.now, "hp": x.get("hp_pct"),
                        "yd": dist(x["pos"], c.my["pos"])}


# ---------- rule 1's last resort: an attacker only a status lists (Supervisor msg_a988fd77cfd8 F3) -------------
def status_only(c):
    """The attackers only a member's own status lists (seen: false: nobody's look shows them, e.g. behind a wall;
    collector/record.py attackers_of: id, name, level, pos when the status gave one, its distance from that member),
    as mobs the lock rules read: {"id", "name", "level", "rank" None, "reaction" "hostile", "pos" (None: not given),
    "hp_pct" None, "cast" None, "target" {that member's id and name}, "attacking" (that member), "member_yd" (its
    distance from that member, as that status gave it: the far-lock rows hidden_on_member / unseen; None: not given),
    "status_only" True}.
    Members not here (away, not alive, not read) are left out, and so are mobs the record lists or the server called
    dead (memory["dead"]: drop_dead's flags["dead"] holds only listed ones), and a lock the guard saw die in a status
    read before that (read_before_kill); a mob two statuses list: the first member by name. Once a pass (flags)."""
    if "status_only" in c.flags:
        return c.flags["status_only"]
    listed = {y["id"] for y in c.mobs}
    dead = set(c.flags.get("dead") or ()) | {str(k) for k in c.memory.get("dead") or {}}
    away, out, taken = getattr(c, "away", ()), [], set()
    for name in sorted(c.collected):
        rec, ind = c.collected[name], c.members.get(name) or {}
        if name in away or not isinstance(rec, dict) or not rec.get("ok") or ind.get("state") != "alive":
            continue
        for a in rec.get("attackers") or []:
            aid = str(a.get("id")) if isinstance(a, dict) and a.get("id") is not None else None
            if aid is None or a.get("seen") is not False or aid in listed or aid in dead or aid in taken \
                    or read_before_kill(c, aid, rec):
                continue
            taken.add(aid)
            pos = a.get("pos")
            out.append({"id": aid, "name": a.get("name"), "level": a.get("level"), "rank": None, "reaction": "hostile",
                        "pos": list(pos) if isinstance(pos, (list, tuple)) and len(pos) >= 2 and None not in pos[:2]
                        else None, "hp_pct": None, "cast": None, "target": {"id": rec.get("id") or ind.get("id"),
                                                                            "name": name},
                        "attacking": name, "member_yd": yards(a.get("distance")), "status_only": True})
    c.flags["status_only"] = out
    return out


def read_before_kill(c, aid, rec):
    """The guard saw `aid` die as its lock (end_lock "dead": memory["killed"], the record ts of that round) and this
    member's status was read no later than that round (the record's ts less its status_age_s; the collector keeps a
    status's attackers up to 2 x poll_s + 1 s): the status is older than the record's view of the death and does not
    lock the corpse again. The read time unknown: for STATUS_LAG_S after the kill. A status read after it that still
    lists the mob counts (the death was only judged from the looks: alive behind a wall). Review-guard-hp0-20261211
    low 1: a status 1-3 s old re-locked a fresh corpse for a round and counted the kill twice."""
    k = (c.memory.get("killed") or {}).get(aid)
    if k is None:
        return False
    age = rec.get("status_age_s")
    if isinstance(age, (int, float)) and not isinstance(age, bool):
        return record_ts(c) - float(age) <= k["src"]
    return c.now - k["t"] < STATUS_LAG_S


def yards(v):
    """A distance a status gave: a number of yards (not a bool, finite, not below 0), else None (not given)."""
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0
    return float(v) if ok else None


def hidden_lock(c, sleep, ended):
    """Rule 1 with no mob of the record fighting the party: an attacker only a status lists (status_only) becomes
    the lock; the one the tank already attacks first, else the nearest of those with a position, else the first.
    -> (lock, why) as update_lock; (None, ended) when there is none. memory["lock"]["status_only"]: update_lock looks
    for it among the status attackers too while no look shows it, and ends it ("hidden_yield") once a mob of the
    record fights the party."""
    hidden = [y for y in status_only(c) if usable(c, y, sleep)]
    if not hidden:
        return None, ended
    me, cur = c.my["pos"], c.memory.get("attacking")
    x = next((y for y in hidden if y["id"] == cur), None) or \
        min(hidden, key=lambda y: (dist(y.get("pos"), me), y["id"]))
    where = f"{dist(x['pos'], me):.0f} yd" if x.get("pos") else "no position"
    take_lock(c, x, f"only {victim(x)}'s status lists it, {where}")
    c.memory["lock"]["status_only"] = True
    return x, ended or "first"


# ---------- rule 1 when only sheep are left (Supervisor msg_b282b61c5973 G1) ----------------------------------------
def sheep_left(c, sleep):
    """The only-sheep case (Supervisor msg_b282b61c5973 G1; the user's rule via msg_15b81ba90095 "当还有被变羊后的怪没有
    击杀的时候，不能向下一个目标移动，要把变羊后的怪物也击杀"): no gouge mark out anywhere, every mob of the record whose target
    is a member asleep (sleep: a sheep; the gouges are out already), none that only a status lists and may be hit.
    -> the sheep the tank may open on now, the nearest to the tank first, then the lowest id: with a position, the walk
    there pulling nobody new (walk_clear: no not-started hostile within PICK_IDLE_YD of it nor on the straight way;
    sheep and other controlled mobs are no such hostile, idle_hostiles) and, with the switch heal_reach on, not too far
    from Owenheal (healer_far_at). [] when the case does not hold: the tank waits as before."""
    if c.marked("gouge"):
        return []
    fighting = [y for y in c.mobs if victim(y)]
    if any(y["id"] not in sleep for y in fighting) or any(usable(c, y, sleep) for y in status_only(c)):
        return []
    # a sheep whose target is nobody counts too (commander 2026-12-13 msg_0efb8c86afe9: 01:47:25 a Witch Doctor sheeped
    # before it had a target, record target null; no fight sign left, nobody opened on it, the party waited 20 s for
    # it to wake): any mob of the record with a sheep mark
    sheep = c.marked("sheep")
    left = fighting + [y for y in c.mobs if not victim(y) and y["id"] in sheep and y["id"] in sleep]
    me = c.my["pos"]
    ok = [y for y in left if y.get("pos") and walk_clear(c, y) and not healer_far_at(c, y["pos"])]
    return sorted(ok, key=lambda y: (dist(y["pos"], me), y["id"]))


def sheep_lock(c, sleep, ended):
    """Rule 1's last resort after hidden_lock: nothing to lock but sheep (sheep_left) -> the first of them is the lock
    from this round (memory lock "sheep_only"); a second one stays asleep until the first dies or it is in its last
    SHEEP_REENGAGE_S. -> (lock, why) as update_lock; (None, ended) when the case does not hold."""
    left = sheep_left(c, sleep)
    if not left:
        return None, ended
    x = left[0]
    more = f", {len(left) - 1} more left asleep" if len(left) > 1 else ""
    take_lock(c, x, f"only sheep left: its sheep {sleep[x['id']] - c.now:.0f} s more{more}")
    c.memory["lock"]["sheep_only"] = True
    return x, ended or "first"


def sheep_kept(c, lk, x, sleep, cands):
    """An only-sheep lock while its sheep mark lasts: kept once the tank opened on it (lk "opened", sheep_woken), a gouge
    on it aside; before that only while the case holds this round (no mob that may be hit fights the party: cands, and
    it is among sheep_left)."""
    if x["id"] in c.marked("gouge"):
        return False
    return bool(lk.get("opened")) or (not cands and any(y["id"] == x["id"] for y in sheep_left(c, sleep)))


def sheep_lock_on(c, mid=None):
    """The lock (memory, also while it is behind a pillar) is an only-sheep lock (sheep_lock), mid given: on that mob."""
    lk = c.memory.get("lock") or {}
    return bool(lk.get("sheep_only")) and (mid is None or lk.get("id") == mid)


def sheep_woken(c, marks, why):
    """The "woken" mark (decide/marks.py) on an only-sheep lock the tank has opened on: its attack on it accepted (on_lock)
    and the sheep within TAUNT_REACH_YD, so the hit lands (memory lock "opened" from that round on), refreshed every
    round for FOCUS_S while it is the lock, kept while it is behind a pillar (as the focus mark), gone with the lock.
    read_all leaves a woken mob out of "sheep": the others hit it as any mob of the tank's, the mage drops its sheep."""
    if why == "kept_out_of_view":
        return
    lk, x = c.memory.get("lock") or {}, lock(c)
    if x is not None and sheep_lock_on(c, x["id"]):
        if not lk.get("opened") and on_lock(c) and c.flags["yd"] <= TAUNT_REACH_YD:
            lk["opened"] = c.now
        if lk.get("opened"):
            marks["woken"] = {x["id"]: c.now + FOCUS_S}
            return
    marks.pop("woken", None)


def sheep_why(c, x):
    """The why text's tail for an only-sheep lock: how it was chosen (the round it was taken), else what is left of
    its sheep."""
    pick = c.flags.get("lock_pick")
    if pick:
        return pick
    until = asleep(c).get(x["id"])
    return f"only sheep left: its sheep {until - c.now:.0f} s more" if until is not None else "only sheep left: awake"


# ---------- G1: a more dangerous mob on the healer takes the lock (live: the user's scorecard, 2026-12-08) -------
def rank_tier(x):
    """How high a mob's rank is: its RANK_COST (normal 1 < elite / rare / rare elite 3 < boss 10; unknown: normal)."""
    return RANK_COST.get(x.get("rank") or "normal", 1.0)


def level_of(x):
    lv = x.get("level")
    return lv if isinstance(lv, int) and not isinstance(lv, bool) else None


def outranks(y, x):
    """y is more dangerous than x: a higher rank (rank_tier), or the same rank and OUTRANK_LEVELS or more levels above
    it. A lower rank never outranks, whatever its level: two mobs can never take the lock from each other in turn."""
    ty, tx = rank_tier(y), rank_tier(x)
    if ty != tx:
        return ty > tx
    ly, lx = level_of(y), level_of(x)
    return ly is not None and lx is not None and ly >= lx + OUTRANK_LEVELS


def endangered(c, who):
    """G1 looks after this member: Owenheal at any hp, another member (not the tank) below OUTRANK_HP %."""
    if who == HEALER:
        return True
    hp = (c.members.get(who) or {}).get("hp_pct") if who not in (None, SELF) else None
    return isinstance(hp, (int, float)) and not isinstance(hp, bool) and hp < OUTRANK_HP


def nearly_dead(x):
    """The lock has OUTRANK_KEEP_HP % or less left: G1 lets the party finish it (review-tank-g1-g2 item 7)."""
    hp = x.get("hp_pct")
    return isinstance(hp, (int, float)) and not isinstance(hp, bool) and hp <= OUTRANK_KEEP_HP


def taunt_ready(c):
    """A taunt can follow a G1 hand-over (review-tank-g1-g2 item 3: Taunt cools 10 s, and in Defensive Stance there is
    no Mocking Blow to fall back on): castable() allows one (known, the stance, the rage, not marked: the executor marks
    a taunt the server took unavailable for its spellbook cooldown, and one refused for a while)."""
    return bool(castable(c, TAUNTS))


def outranking(c, x):
    """G1, live by the user's scorecard decision 2026-12-08 (the Stockade 2026-12-07 09:53:11-28: Bazil
    Thredd, elite 29, hit Owenheal 2 yd from the tank for ~20 s while it kept its Defias Insurgent lock, elite 25, by
    rule 1; the healer died 09:53:31). The mob that takes the lock from x: it hits a member G1 looks after (endangered),
    stands within OUTRANK_YD of the tank (beyond TAUNT_REACH_YD: walk_clear), may be hit (usable, not fleeing with a
    mob ahead) and outranks x; several:
    the highest rank, then level, then the nearest. -> that mob or None. Any other mob never takes the lock (rule 1)."""
    me, sleep, ahead = c.my["pos"], asleep(c), S.no_chase(c)
    # the lock is in melee reach and itself on Owenheal / a member below OUTRANK_HP: no walk away from it (review-tank-
    # g1-15yd item 3: off a 3 yd elite 27 on the healer to a 14 yd elite 29 on the mage, one round after taking it)
    held = bool(x.get("pos")) and dist(x["pos"], me) <= TAUNT_REACH_YD and endangered(c, victim(x))
    ys = [y for y in c.mobs if y["id"] != x["id"] and y.get("pos") and endangered(c, victim(y))
          and usable(c, y, sleep) and y["id"] not in ahead and dist(y["pos"], me) <= OUTRANK_YD and outranks(y, x)
          and (dist(y["pos"], me) <= TAUNT_REACH_YD or (walk_clear(c, y) and not walking_in(c, y) and not held))]
    if not ys:   # beyond melee reach: pull nobody new, and a mob running in comes to the tank (user 2026-12-06)
        return None
    # one the tank reaches without walking first (review-tank-g1-15yd item 3: not off a 3 yd elite 27 on the healer
    # to a 14 yd elite 29 on the mage), then the highest rank, level, the nearest
    return min(ys, key=lambda y: (dist(y["pos"], me) > TAUNT_REACH_YD, -rank_tier(y), -(level_of(y) or 0),
                                  dist(y["pos"], me), y["id"]))


def walking_in(c, y):
    """G1 beyond melee reach (review-tank-g1-15yd item 1: during a pull a mob running at the healer from 20 yd was
    taken at 14 yd and the tank stepped out to meet it): y got COMING_MIN_YD or more closer to the tank since its
    oldest point WALK_IN_SEEN_S to COMING_WINDOW_S + 0.5 s ago (its track: memory["flee"]["track"], kept every pass
    by S.fleeing, which prepare runs before the lock), or it has no such point yet (too new to tell). Such a mob is
    left to come into melee reach, as the user's 2026-12-06 "等怪自己过来" says; there G1 takes it without a walk."""
    pts = ((c.memory.get("flee") or {}).get("track") or {}).get(y["id"]) or []
    old = [p for t, p in pts if WALK_IN_SEEN_S <= c.now - t <= COMING_WINDOW_S + 0.5]
    if not old:
        return True
    me = c.my["pos"][:2]
    return dist(old[0][:2], me) - dist(y["pos"][:2], me) >= COMING_MIN_YD


def outrank(c, x, why):
    """G1 after rule 1 (update_lock -> (x, why)): a mob that outranks the lock x takes it (outranking), unless x is
    nearly dead (OUTRANK_KEEP_HP: finished first) or no taunt could follow (taunt_ready). A lock kept from an earlier
    round ends "outranked" (no kill); one rule 1 took this round is replaced (the old lock's end is already recorded).
    The new lock is attacked and taunted like any lock (attack first, TAUNT_AFTER_ATTACK_S, the taunt's range,
    TAUNT_RETRY_S); the focus mark moves to it at once, so the mage no longer rescues the healer from it and the
    paladin waits for the tank's threat on it. -> (lock, why)."""
    y = outranking(c, x) if x is not None and not nearly_dead(x) and taunt_ready(c) else None
    if y is None:
        return x, why
    if why == "kept":
        end_lock(c, c.memory["lock"], "outranked")
        why = "outranked"
    take_lock(c, y, outrank_why(c, y, x))
    c.memory["lock"]["outrank"] = True   # a far G1 lock is walked to at once (FAR_LOCK row outranked)
    return y, why


def outrank_why(c, y, x):
    """The attack's why: "outranks Defias Insurgent: elite 29 over elite 25, on Owenheal" (a low member: its hp %)."""
    v = victim(y)
    hp = "" if v == HEALER else f" {(c.members.get(v) or {}).get('hp_pct')} %"
    return (f"outranks {x.get('name')}: {y.get('rank') or 'normal'} {level_of(y)} over "
            f"{x.get('rank') or 'normal'} {level_of(x)}, on {v}{hp}")


def coming(c):
    """Is the far lock walking toward the tank? Keeps the last COMING_WINDOW_S of its positions and measures its own
    walk against where the tank stands now. -> (coming, yards it got closer); once a pass (flags)."""
    if "coming" in c.flags:
        return c.flags["coming"]
    x, m, now, me = lock(c), c.memory, c.now, c.my["pos"]
    keep = S.fighting_ids(c) | {x["id"]}
    track, first, stall = (m.setdefault(k, {}) for k in ("track", "first_seen", "stall"))
    for d in (track, first, stall):
        for k in [k for k in d if k not in keep]:
            del d[k]
    here = list(x["pos"][:2])
    seen = track.get(x["id"])
    lock_t0 = (m.get("lock") or {}).get("t0", -math.inf)
    if not seen or now - seen[-1][0] > WATCH_GAP_S or first.get(x["id"], -math.inf) < lock_t0:
        # not watched lately (an earlier fight), or watched before this lock began (another lock meanwhile: A, then
        # B, then A again; review-tank-g2-merge item 2): watch it afresh, the PULL_WATCH_S first watch and the
        # TANK_WAIT_S count included (review-tank-g1-g2 item 1: a pull of the same mob in the next fight was judged
        # "not coming" in its first round)
        first[x["id"]] = now
        stall.pop(x["id"], None)
    old = [(t, p) for t, p in track.get(x["id"], []) if now - t <= COMING_WINDOW_S]
    if not old and seen and now - seen[-1][0] <= WATCH_GAP_S:
        # a stretched round (a read timing out: ~2.75 s) or a short pillar left no point within COMING_WINDOW_S: its
        # walk since the last point counts (review-tank-g2-merge item 1: one point gave a gain of 0, "not coming",
        # and G2 walked up to a mob running in)
        old = [seen[-1]]
    hist = old + [(now, here)]
    track[x["id"]] = hist
    gain = dist(hist[0][1], me[:2]) - dist(here, me[:2])
    fresh = now - first[x["id"]] < PULL_WATCH_S
    c.flags["coming"] = (fresh or gain >= COMING_MIN_YD, gain)
    return c.flags["coming"]


# ---------- prepare / learn ----------
def prepare(c):
    m = c.memory
    if c.last and c.last.get("t") != m.get("last_t"):
        m["last_t"] = c.last.get("t")
        learn(c, c.last)
    S.undo_failed_cast(c)  # the server reported an accepted cast failed (events): its waits end (decide/castwatch.py)
    S.held_end(c)  # a hold of the retreat-rooted rules is over: its rooted_end line (switch retreat_rooted)
    S.self_buff_check(c, BATTLE_SHOUT)
    S.drop_dead(c)
    S.fleeing(c)  # every pass, so the mobs' tracks have no gaps
    if not reach_on(c):
        m.pop("attack_stale", None)   # the switch turned off mid-fight: nothing stale (review-tank-switches item 1)
    h, last = c.members.get(HEALER), m.get("healer_check_t")
    m["healer_check_t"] = c.now
    if isinstance(h, dict) and h.get("state") not in ("dead", "ghost") and not h.get("pos"):
        if last is None or c.now - last > HEALER_CHECK_GAP_S:
            m["healer_unread_t"] = c.now   # rounds the gate skipped (flying, stale data): count afresh (healer_unread_s)
        else:
            m.setdefault("healer_unread_t", c.now)
    else:
        m.pop("healer_unread_t", None)
    on, _, _ = S.fight_clock(c)
    if not on and sheep_left(c, asleep(c)):
        # out of the fight with a sheep left (its target nobody: no fight sign; commander msg_0efb8c86afe9): the tank
        # fights on, its C_fight opens on the sheep (sheep_lock); only the tank, the others' fight clocks are untouched
        on = c.flags["fight"] = True
        c.flags["sheep_fight"] = True
    marks = m.setdefault("marks", {})
    c.flags.update(lock=None, lock_why=None, yd=math.inf)
    if not on:
        if m.get("lock"):
            end_lock(c, m["lock"], "fight_over")
        m.pop("kills", None)
        m.pop("attack_stale", None)
        marks.pop("focus", None)
        marks.pop("woken", None)
        return
    x, why = outrank(c, *update_lock(c))  # rule 1 keeps or picks the lock, then G1
    c.flags.update(lock=x, lock_why=why, yd=dist(x.get("pos"), c.my["pos"]) if x else math.inf)
    if x:
        marks["focus"] = {x["id"]: c.now + FOCUS_S}  # the locked mob: Owenfrost does not sheep it
    elif why != "kept_out_of_view":
        marks.pop("focus", None)
    sheep_woken(c, marks, why)  # an only-sheep lock the tank opened on: the others hit it, the mage drops its sheep


def learn(c, last):
    """The previous action: attack / stop_attack -> memory["attacking"], ["attack_t"] (shared bookkeeping); a taunt
    the server refused for range / sight while no taunt spell went -> memory["taunt_far"][mob] = t (no taunt on it for
    TAUNT_FAR_S, attack); the taunt cast's fallback (Sunder Armor / Heroic Strike) accepted instead of a taunt spell
    -> memory["taunt_t"] back to the one before (no taunt landed: the next one need not wait TAUNT_RETRY_S)."""
    do, ok, entry, _tid, t, r = S.learn_common(c, last)
    if do in ("attack", "stop_attack") and ok:
        c.memory.pop("attack_stale", None)   # a fresh order (or none): nothing stale left
    lk = c.memory.get("lock")
    if do == "attack" and ok and lk and str(lk["id"]) == str((last.get("action") or {}).get("target")):
        lk.pop("outrank", None)   # the walk to the G1 lock is on: a normal lock from now (review-tank-g1-15yd item 2)
    if do == "cast" and ok and entry.get("name") == BATTLE_SHOUT:
        S.self_buff_cast(c, BATTLE_SHOUT, t)  # judged on the next status reads (shared.self_buff_check)
    if do == "cast" and ok and entry.get("name") == DEMO_SHOUT:
        c.memory["demo_shout"] = {"t": t, "ids": c.memory.pop("demo_pending", [])}  # demo_on()
    if do != "cast":
        return
    taunted = ok and entry.get("name") in TAUNTS
    if ok and not taunted and (last.get("action") or {}).get("spell") in TAUNTS:
        before = c.memory.pop("taunt_before", None)   # taunt() kept it when it stamped taunt_t
        if before is None:
            c.memory.pop("taunt_t", None)
        else:
            c.memory["taunt_t"] = before
    if taunted:
        return
    for tr in r.get("tried") or []:
        if tr.get("spell") in TAUNTS and tr.get("why") == "target" and tr.get("detail") in ("range", "sight") \
                and tr.get("target"):
            c.memory.setdefault("taunt_far", {})[str(tr["target"])] = t


# ---------- [C] rules ----------
def drop_sheep(c):
    """Stop auto-attacking a mob that became a sheep / gouged (a sheep counts again in its last SHEEP_REENGAGE_S; the
    only-sheep lock is attacked on purpose: sheep_lock)."""
    a = c.memory.get("attacking")
    until = asleep(c).get(a) if a else None
    if until is None or usable(c, {"id": a}, asleep(c)) or sheep_lock_on(c, a):
        return None
    return {"do": "stop_attack", "why": f"{a} is asleep (sheep / gouge) {until - c.now:.0f} s more"}


def sheep_open_due(c):
    """An only-sheep lock within melee reach that the tank's auto-attack is not on yet (on_lock)."""
    return sheep_lock_on(c) and in_reach(c) and not on_lock(c)


def open_sheep(c):
    """Attack the only sheep left (Supervisor msg_b282b61c5973 G1): the hit wakes it; one lock, the others follow it."""
    x = lock(c)
    return {"do": "attack", "target": x["id"], "why": f"open on {x['name']} {yd_text(c.flags['yd'])} ({sheep_why(c, x)})"}


def taunt_far(c, x):
    """When a taunt on x was last refused for range / sight, if within TAUNT_FAR_S; else None."""
    t = (c.memory.get("taunt_far") or {}).get(x["id"])
    return t if t is not None and c.now - t < TAUNT_FAR_S else None


def taunt(c):
    """Only the lock, off any member (user 2026-12-04: "打治疗的怪，如果是tank主抗的，tank自己抢回来"; "先普通攻击，再
    嘲讽，保证普通攻击是让tank近身到目标，确保嘲讽生效"). The tank's own auto-attack goes on the mob first (the server
    walks it into melee); a taunt only once that attack was accepted at least TAUNT_AFTER_ATTACK_S ago, so this round's
    distance is measured after the walk-in, and only within the taunt's spellbook range; refused for range lately:
    attack first."""
    x, m = lock(c), c.memory
    v = victim(x)
    if v is None or v == SELF:  # on the tank already, or no target at all (stunned, fleeing): no taunt
        return None
    if m.get("attacking") != x["id"] or m.get("attack_stale") == x["id"] \
            or c.now - m.get("attack_t", c.now) < TAUNT_AFTER_ATTACK_S:
        return None  # attack it first (the attack rule): the taunt comes once the tank is on it and close
    if taunt_far(c, x) is not None:
        return None
    if c.now - m.get("taunt_t", -1e9) < TAUNT_RETRY_S - S.TICK_SLACK_S:
        return None
    names = castable(c, TAUNTS, c.flags["yd"])
    if not names:
        return None  # both cooling, no rage, or out of their range: the round goes to the attack / threat
    m["taunt_before"], m["taunt_t"] = m.get("taunt_t"), c.now   # learn puts it back when a fallback went instead
    return cast(names + taunt_backup(c), x["id"], f"taunt {x['name']} off {v} ({yd_text(c.flags['yd'], '.1f')})")


def taunt_backup(c):
    """The taunt cast's fallbacks behind the taunt spells (Supervisor msg_01d4ec619ba4 batch 1 T: at least two spells
    for every attack decision): Sunder Armor with TAUNT_SUNDER_RAGE (15) rage or more, then Heroic Strike, on the
    same lock; Heroic Strike only as a fallback, so not held to the threat cast's HS_DUMP_RAGE line. Both as castable
    allows them (known, not marked, the rage pays, within the taunt's reach); rage not read: as castable (allowed)."""
    r = rage(c)
    return [n for n in castable(c, (SUNDER, HEROIC_STRIKE), c.flags["yd"])
            if not (n == SUNDER and r is not None and r < TAUNT_SUNDER_RAGE)]


def attack(c):
    x, m, d = lock(c), c.memory, c.flags["yd"]
    if m.get("attacking") != x["id"] or m.get("attack_stale") == x["id"]:
        pick = c.flags.get("lock_pick")
        return {"do": "attack", "target": x["id"], "why": f"lock {x['name']} {yd_text(d)}" + (f" ({pick})" if pick else "")}
    far = taunt_far(c, x)
    if far is not None and m.get("attack_t", -1e9) < far:
        return {"do": "attack", "target": x["id"],
                "why": f"taunt out of range on {x['name']} {yd_text(d, '.1f')}: attack, walk in"}
    if d > TAUNT_REACH_YD and c.now - m.get("attack_t", -1e9) >= ATTACK_REFRESH_S - S.TICK_SLACK_S:
        return {"do": "attack", "target": x["id"], "why": f"chase {x['name']} {yd_text(d)}: attack again"}
    v = victim(x)
    if v is not None and v != SELF and taunt_reach_any(c) < d <= TAUNT_REACH_YD \
            and c.now - m.get("attack_t", -1e9) >= ATTACK_CLOSE_S - S.TICK_SLACK_S:
        # user: the attack is what brings the tank in for the taunt; still short of it: attack again (the chase)
        return {"do": "attack", "target": x["id"], "why": f"close in on {x['name']} {d:.1f} yd for the taunt off {v}"}
    return None


def yd_text(d, spec=".0f"):
    """A distance for a why text, "12 yd"; "no position" for none (math.inf: a lock only a status lists that gave
    no position; review-guard-hp0-20261211 detail 4: the chase read "chase Wall Mob inf yd")."""
    return f"{d:{spec}} yd" if math.isfinite(d) else "no position"


def taunt_reach_any(c):
    """The farthest a known taunt the stance allows reaches (its spellbook range less TAUNT_MARGIN_YD)."""
    reach = [taunt_reach(s) for s in (c.spell(n) for n in TAUNTS if stance_ok(c, n)) if s]
    return max(reach) if reach else TAUNT_RANGE_DEFAULT_YD - TAUNT_MARGIN_YD


def aoe_clear(c, name, radius):
    """No idle hostile within the AoE's radius + 2 yd (issue 6)."""
    s = c.spell(name)
    r = float(S.rank_table(c, s, "radius_yd") or radius) if s else radius
    return not S.idle_near(c, c.my["pos"], r)


def my_aura(c, name):
    """The tank's own aura of that name from its last status read, or None."""
    return next((a for a in c.me.get("auras") or [] if a.get("name") == name), None)


def revenge_open(c):
    """Defensive State is on (a block, dodge or parry in the last 5 s) with REVENGE_MIN_LEFT_S left: Revenge works."""
    a = my_aura(c, DEFENSIVE_STATE)
    if not a:
        return False
    left = a.get("remaining_sec")
    return left is None or float(left) - float(c.me.get("status_age_s") or 0) >= REVENGE_MIN_LEFT_S


def single_threat(c, x):
    """The single-target part of the threat cast, in order (2026-12-05; castable() then drops what the rage cannot
    pay): Revenge while Defensive State is on (5 rage, the most threat per rage) > Battle Shout when it is not on the
    tank, the lock is on the tank and the rage pays Sunder Armor after it > Heroic Strike from HS_DUMP_RAGE >
    Sunder Armor > Bloodrage while the rage cannot pay Sunder Armor and hp >= BLOODRAGE_MIN_HP. Shield Bash is no
    threat spell any more (interrupt())."""
    r, hp = rage(c), c.my.get("hp_pct")
    out = []
    if revenge_open(c):
        out.append(REVENGE)
    if (my_aura(c, BATTLE_SHOUT) is None and victim(x) == SELF and r is not None and r >= BATTLE_SHOUT_RAGE
            and not S.self_buff_pending(c, BATTLE_SHOUT) and not S.self_buff_off(c, BATTLE_SHOUT)):
        out.append(BATTLE_SHOUT)
    if r is not None and r >= HS_DUMP_RAGE:
        out.append(HEROIC_STRIKE)
    out.append(SUNDER)
    if (r is None or r < BLOODRAGE_BELOW_RAGE) and (hp is None or hp >= BLOODRAGE_MIN_HP):
        out.append(BLOODRAGE)
    return tuple(out)


def demo_ids(c):
    """Mob ids fighting the party (not asleep) within Demoralizing Shout's radius of the tank."""
    s = c.spell(DEMO_SHOUT)
    r = float(S.rank_table(c, s, "radius_yd") or DEMO_YD) if s else DEMO_YD
    sleep = asleep(c)
    return {y["id"] for y in c.mobs if victim(y) and y["id"] not in sleep and dist(y.get("pos"), c.my["pos"]) <= r}


def demo_on(c):
    """The last Demoralizing Shout is still on every mob it can reach: less than its duration ago, and every mob
    fighting within its radius now was there then (live 13:39:42 / 13:39:44: cast twice 2 s apart, 10 rage each, while
    Thunder Clap was cooling). The debuff on the mobs cannot be read (look shows no mob auras)."""
    d = c.memory.get("demo_shout")
    if not d:
        return False
    s = c.spell(DEMO_SHOUT)
    dur = float(S.rank_table(c, s, "duration_s") or DEMO_DURATION_S) if s else DEMO_DURATION_S
    return c.now - d["t"] < dur and not (demo_ids(c) - set(d["ids"]))


def threat(c):
    x, m, me = lock(c), c.memory, c.my["pos"]
    if c.now - m.get("threat_t", -1e9) < THREAT_EVERY_S:
        return None
    sleep = asleep(c)
    close = [y for y in c.mobs if victim(y) and y["id"] not in sleep and dist(y.get("pos"), me) <= THUNDER_YD]
    sheep_near = any(y["id"] in sleep and dist(y.get("pos"), me) <= SHEEP_NEAR_YD for y in c.mobs)
    aoe = len(close) >= 2 and not sheep_near
    aoe_names = tuple(n for n, r in ((THUNDER_CLAP, THUNDER_YD), (DEMO_SHOUT, DEMO_YD))
                      if aoe and aoe_clear(c, n, r) and not (n == DEMO_SHOUT and demo_on(c)))
    names = castable(c, aoe_names + single_threat(c, x))
    if not names:
        return None  # nothing the rage pays: wait for rage
    m["threat_t"] = c.now
    if DEMO_SHOUT in names:
        m["demo_pending"] = sorted(demo_ids(c))  # the mobs it reaches, kept by learn() if it is the one accepted
    return cast(names, x["id"], f"threat on {x['name']}" + (f", {len(close)} mobs within 8 yd" if aoe_names else ""))


def interrupt(c):
    """Shield Bash only to interrupt (2026-12-05; before, it was the threat filler: 199 casts today, most with 10-15
    rage that could not pay Sunder Armor, and none kept for a cast): the lock casting something interruptible, within
    the spell's range (less TAUNT_MARGIN_YD). Only the lock: a melee spell on another mob would turn the tank's
    auto-attack to it (rule 1)."""
    x = lock(c)
    cst = x.get("cast") or {}
    if not cst.get("interruptible"):
        return None
    names = castable(c, (SHIELD_BASH,), c.flags["yd"])
    if not names:
        return None
    return cast(names, x["id"], f"interrupt {x['name']} {cst.get('name')} {cst.get('left_ms')} ms")

# ---------- [C] far lock: the lock is out of reach and the tank is not on it yet ----------
# One table (user 2026-12-07: "把这个决策流程整理的简单易懂，容易扩展，容易维护"). Read it top to bottom: the first case
# whose condition holds decides, and the guard logs its name (Owentank/C_fight/far_lock/<case>). A new case is one
# more row with a condition function; every case has its own test (decide/tests/test_tank.py FarLock).
#   then (always HOLD or an action, never None: a None would fall through to the next row)
#         hold               stay where it stands this round
#         hold_restart_wait  stay; the lock walks in, so the TANK_WAIT_S count starts again once it stops
#         hold_count_wait    stay; the TANK_WAIT_S count runs on (the lock stands, the tank may not go there yet)
#         take_near          the far lock gives way to a mob in melee reach: lock it and attack it
#         go                 attack it: the server walks the tank there (no move_to is ever sent)
#         go_unseen          attack a lock only a status lists by id: every ATTACK_REFRESH_S until accepted
#         wait_unseen        continents, no position: within HIDDEN_OPEN_YD of its member wait TANK_WAIT_S, then
#                            go_unseen; else stay
#         wait_then_go       stay until the lock has stood TANK_WAIT_S since it stopped coming, then go
def in_instance(c):
    """On a map that is not one of the continents (a dungeon, a raid; an unknown map counts as one, as in
    common/travel.py and common/retreat.py)."""
    return c.my.get("map") not in CONTINENTS


def is_coming(c):
    """The lock walks toward the tank (coming() keeps its track)."""
    return coming(c)[0]


def on_healer(c):
    """The lock hits Owenheal."""
    healer = (c.members.get(HEALER) or {}).get("id")
    return (lock(c).get("target") or {}).get("id") == healer


def reach_on(c):
    """The heal reach switch (decide/config.json Owentank heal_reach, re-read every round; default off)."""
    return c.setting(REACH_SWITCH, False) is True


def healer_far(c):
    """The lock, where a walk to it would end, stands more than HEALER_REACH_YD from Owenheal (Supervisor 2026-12-08:
    "大陆上，坦克只在上前后的位置离 Owenheal 不超过 30 码时才 attack 走过去；超过就原地等"). The rows before this one
    leave only continents. No Owenheal to stay near: never far (not in the record, dead, a ghost, on a flight path or
    aboard: it heals nobody here, decide/context.py; on another map); Owenheal's position not read (unreadable): far,
    the tank stays until it is read again, at most HEALER_UNREAD_S (healer_unread_s), then no limit. Never far when
    the walk ends nearer Owenheal than the tank stands now (Supervisor msg_88da2633cd91 item 3), nor while the switch
    heal_reach is off (reach_on)."""
    return healer_far_at(c, lock(c).get("pos"))


def healer_far_at(c, pos):
    """healer_far for a walk that ends at pos (the lock's position; sheep_left asks it for each sheep)."""
    if not reach_on(c):
        return False
    h = c.members.get(HEALER)
    if not isinstance(h, dict) or h.get("state") in ("dead", "ghost"):
        return False
    if h.get("flying") or h.get("transport"):
        return False
    if h.get("map") is not None and c.my.get("map") is not None and h["map"] != c.my["map"]:
        return False
    if not h.get("pos"):
        return healer_unread_s(c) < HEALER_UNREAD_S - S.TICK_SLACK_S
    d = dist(pos, h["pos"])
    return d > HEALER_REACH_YD and d >= dist(c.my.get("pos"), h["pos"])


def near_mob(c):
    """With near_mob_over_far_lock on, a far lock that healer_far holds: the nearest mob fighting the party within
    TAUNT_REACH_YD of the tank (one hitting the tank first), usable (not asleep), not the lock. -> that mob or None."""
    if c.setting(NEAR_SWITCH, False) is not True or not healer_far(c):
        return None
    me, x, sleep = c.my["pos"], lock(c), asleep(c)
    near = [y for y in c.mobs if victim(y) and y.get("pos") and y["id"] != x["id"] and usable(c, y, sleep)
            and dist(y["pos"], me) <= TAUNT_REACH_YD]
    return min(near, key=lambda y: (victim(y) != SELF, dist(y["pos"], me), y["id"])) if near else None


def take_near(c):
    """The far lock ends ("near_mob", not a kill) and the near mob is locked and attacked (its focus mark too)."""
    old, x = lock(c), near_mob(c)
    if x is None:
        return HOLD
    m = c.memory
    end_lock(c, m.get("lock") or {"id": old["id"], "name": old.get("name")}, "near_mob")
    d = dist(x["pos"], c.my["pos"])
    m["lock"] = {"id": x["id"], "name": x.get("name"), "t0": c.now, "seen": c.now, "hp": x.get("hp_pct"), "yd": d}
    m.setdefault("marks", {})["focus"] = {x["id"]: c.now + FOCUS_S}
    return {"do": "attack", "target": x["id"],
            "why": f"{x['name']} {d:.0f} yd on {victim(x)} instead of far lock {old['name']} (Owenheal out of reach)"}


def healer_unread_s(c):
    """How long Owenheal's position has not been read (alive or unreadable, not dead): prepare keeps
    memory["healer_unread_t"], the first round without it; 0 while it is read."""
    t = c.memory.get("healer_unread_t")
    return c.now - t if t is not None else 0.0


def kills_this_fight(c):
    """Locks that died in this fight: end_lock counts a lock that ends "dead"; prepare clears the count when the fight
    clock says the fight is over (FIGHT_CALM_S without a sign of a fight: a pull right after counts as the same
    fight). A lock that was sheeped / gouged, fled with a mob ahead, went out of view or stopped fighting is no kill."""
    return c.memory.get("kills", 0)


def stirs_on_the_way(c, x):
    """Walking from the tank to x brings it within PICK_IDLE_YD of a hostile mob that has not started, and closer to
    it than it stands now (a mob behind the tank, or one the path only passes as far as now, is no reason).
    -> that mob or None."""
    me = c.my["pos"]
    for z in idle_hostiles(c):
        near = S.seg_dist(z["pos"], me, x["pos"])
        if near <= PICK_IDLE_YD and near < dist(z["pos"], me) - 1.0:
            return z
    return None


def next_in_fight(c):
    """A group fight goes on (user 2026-12-07: "如果是已经开始群殴，tank攻击的目标已经死亡，要不要快速去攻击下一个已经在战斗的
    目标"): a lock died in this fight already (kills_this_fight), this one fights a member (anyone, the tank too: a
    caster at range), the way there passes no hostile mob that has not started (stirs_on_the_way), and it stands
    within reach of Owenheal (healer_far, Supervisor 2026-12-08)."""
    x = lock(c)
    return kills_this_fight(c) > 0 and victim(x) is not None and stirs_on_the_way(c, x) is None and not healer_far(c)


def idle_near_lock(c, x):
    """A hostile mob that has not started (idle_hostiles) within PICK_IDLE_YD of the lock, or None."""
    return next((z for z in idle_hostiles(c) if dist(z["pos"], x["pos"]) <= PICK_IDLE_YD), None)


def walk_clear(c, x):
    """G2: walking to x pulls nobody new: no not-started hostile within PICK_IDLE_YD of it (idle_near_lock, counted as
    it is, also one the tank already stands near) and none the straight way there passes (stirs_on_the_way; the
    server may walk around a wall, that way is not checked)."""
    return idle_near_lock(c, x) is None and stirs_on_the_way(c, x) is None


def g1_far(c):
    """The lock is a G1 hand-over (memory lock "outrank", set by outrank(), cleared once an attack on it is accepted)."""
    return bool((c.memory.get("lock") or {}).get("outrank"))


def outranked_far(c):
    """G1 (live, Supervisor msg_55b3a13596e0 item 2: "距离条件由 6 码放宽到 15 码"; msg_3e4ed61c363e: "换过来的锁定当轮
    attack 过去，不走等怪的那几条"): a G1 lock beyond melee reach that still is one (it hits Owenheal or a member below
    OUTRANK_HP %, within OUTRANK_YD: review-tank-g1-15yd item 2), the walk there still pulls nobody new (walk_clear),
    and (switch heal_reach) not too far from Owenheal (healer_far, item 5). The tank goes at once: no watch for it to
    come (in_instance, coming) and no TANK_WAIT_S wait (other_wait), since the hand-over is for the member it hits."""
    x = lock(c)
    return (g1_far(c) and endangered(c, victim(x)) and c.flags["yd"] <= OUTRANK_YD and walk_clear(c, x)
            and not healer_far(c))


def outranked_blocked(c):
    """A G1 lock beyond melee reach whose walk would now pull a mob (walk_clear false; msg_3e4ed61c363e: "惊怪时照原来
    各条" is for the hand-over, and the old rows would leave the tank standing in in_instance while the focus mark
    keeps the mage off that mob: review-tank-g1-15yd item 4): G1 gives it back."""
    return g1_far(c) and not walk_clear(c, lock(c))


def sheep_far(c):
    """The lock is the only sheep left (sheep_lock_on), the tank has not opened on it yet and its sheep mark is still
    on (asleep, its last SHEEP_REENGAGE_S too): it never comes, so in_instance's "副本里等怪自己过来" cannot bring it
    (Supervisor msg_b282b61c5973 G1). Opened on (woken), or its mark gone (it woke, or ran out), it is an awake mob:
    out of reach without the tank's attack on it, the usual rows below decide."""
    lk = c.memory.get("lock") or {}
    return sheep_lock_on(c) and not lk.get("opened") and lock(c)["id"] in asleep(c)


def sheep_walk_ok(c):
    """The walk to the far only-sheep lock pulls nobody new (walk_clear) and, with heal_reach on, does not end too far
    from Owenheal (healer_far). Asked by the rows themselves every round: update_lock judges the case (sheep_kept, the
    same checks) only while the sheep is not usable, so not in its last SHEEP_REENGAGE_S (review-sheep-only-20261211
    low 1: there, the tank's attack refused and a not-started mob come near it, the row went without a check)."""
    return walk_clear(c, lock(c)) and not healer_far(c)


def sheep_go(c):
    """Row sheep_only: a far only-sheep lock (sheep_far) whose walk is clear (sheep_walk_ok) -> the tank goes at once,
    in an instance too, the one exception to in_instance."""
    return sheep_far(c) and sheep_walk_ok(c)


def sheep_blocked(c):
    """Row sheep_blocked: a far only-sheep lock (sheep_far) whose walk is not clear -> stay, no order (the user's rule
    "走不通就等"): no usual row below (on_healer, next_in_fight, other_wait) walks the tank to a sheep past a mob. It
    holds only in the sheep's last SHEEP_REENGAGE_S (before that update_lock gives such a lock back, sheep_yield),
    until the walk is clear again or the mark is gone (awake: the usual rows)."""
    return sheep_far(c) and not sheep_walk_ok(c)


def instance_on_member(c):
    """G2, live by the user's scorecard decision 2026-12-08 (Supervisor msg_55b3a13596e0; three wipes: Blackfathom Deeps 2026-12-06, the
    tank held 46 s while casters at range beat the others; the Stockade 2026-12-07, far Bazil held 22 s; the Stockade
    2026-12-08 13:58:38-14:00:15, the next lock on the healer held 97 s while the healer, paladin, mage and rogue
    died; user 2026-12-07: "治疗死后，tank空站着一段时间，没有发起攻击，其他角色在攻击"). In an instance the tank
    still waits for the pull to come (in_instance below), except for a lock that fights a member (anyone, the tank
    too: a caster at range) and has not come (is_coming false: watched PULL_WATCH_S and less than COMING_MIN_YD closer
    over the last COMING_WINDOW_S), with no not-started hostile within PICK_IDLE_YD of it (idle_near_lock) and none
    the way there passes (stirs_on_the_way): walking there pulls nobody new (walk_clear). Never a lock only a status
    lists (status_only): G2's watch and walk check read only what the looks show, and the mobs hidden with it are
    hidden too; hidden_on_member below decides for it (review-guard-hp0-20261211 item 2)."""
    x = lock(c)
    return in_instance(c) and not x.get("status_only") and victim(x) is not None and not is_coming(c) \
        and walk_clear(c, x)


def hidden_spot(c):
    """Where the walk to a lock only a status lists ends: its own position when the status gave one, else the member
    it attacks (it stands within member_yd of that member), or None (that member's position not read)."""
    x = lock(c)
    return x.get("pos") or (c.members.get(victim(x)) or {}).get("pos")


def hidden_on_member(c):
    """In an instance, a lock only a status lists (status_only, with or without a position) is attacked by id only
    when that status puts it within HIDDEN_AT_MEMBER_YD of the member it attacks (it is right at the member) and the
    walk to that spot pulls nobody new (walk_clear of hidden_spot, as G2's check); farther, the status gave no
    distance, or the walk is not clear: in_instance below holds, the tank waits for it to come (Supervisor
    msg_172a340b7198 2, review-guard-hp0-20261211 item 2: the old row unseen attacked it in any instance at once)."""
    x = lock(c)
    if not in_instance(c) or not x.get("status_only"):
        return False
    d, spot = x.get("member_yd"), hidden_spot(c)
    return d is not None and d <= HIDDEN_AT_MEMBER_YD and spot is not None and walk_clear(c, {"pos": spot})


def hold(c):
    return HOLD


def hold_restart_wait(c):
    c.memory.setdefault("stall", {}).pop(lock(c)["id"], None)
    return HOLD


def hold_count_wait(c):
    c.memory.setdefault("stall", {}).setdefault(lock(c)["id"], c.now)
    return HOLD


def go(c):
    x = lock(c)
    return {"do": "attack", "target": x["id"],
            "why": f"step out to {x['name']} {yd_text(c.flags['yd'])} (on {victim(x) or 'nobody'})"}


def go_sheep(c):
    """go for an only-sheep lock (row sheep_only): the why says so."""
    x = lock(c)
    return {"do": "attack", "target": x["id"],
            "why": f"step out to {x['name']} {yd_text(c.flags['yd'])} ({sheep_why(c, x)})"}


def go_outranked(c):
    """go for a G1 lock (row outranked): the why names the hand-over the round G1 took it ("outranks <old lock>:
    elite 29 over elite 25, on Owenheal"), later rounds "G1 lock"."""
    x = lock(c)
    return {"do": "attack", "target": x["id"],
            "why": f"step out to {x['name']} {yd_text(c.flags['yd'])} ({c.flags.get('lock_pick') or 'G1 lock'})"}


def release_outranked(c):
    """End the G1 lock ("outrank_blocked", no kill) and its focus mark: next round rule 1 picks again (G1 does not take
    it back while its walk is not clear). HOLD this round."""
    end_lock(c, c.memory["lock"], "outrank_blocked")
    c.memory.setdefault("marks", {}).pop("focus", None)
    return HOLD


def wait_then_go(c):
    waited = c.now - c.memory.setdefault("stall", {}).setdefault(lock(c)["id"], c.now)
    return HOLD if waited < TANK_WAIT_S - S.TICK_SLACK_S else go(c)


def unseen(c):
    """On a continent (the rows above leave no instance), the lock is an attacker only a member's status lists
    (status_only) and that status gave no position: every row below reads the lock's position (the walk there,
    whether it comes, how far it stands from Owenheal)."""
    x = lock(c)
    return bool(x.get("status_only")) and not x.get("pos")


def wait_unseen(c):
    """The far table's rules with the only distance known, the status's from the member it attacks (member_yd;
    Supervisor msg_172a340b7198 2): within HIDDEN_OPEN_YD (the far table's 30 yd) the TANK_WAIT_S wait of other_wait,
    counted from the first round within it (memory lock "unseen_wait"), also when it hits Owenheal (no coming / on_healer
    without a position), then attack it by id (go_unseen); farther, or the status gave no distance: stay, no order,
    and the wait starts again once it is within. Never a walk to a guessed point."""
    lk, d = c.memory["lock"], lock(c).get("member_yd")
    if d is None or d > HIDDEN_OPEN_YD:
        lk.pop("unseen_wait", None)
        return HOLD
    waited = c.now - lk.setdefault("unseen_wait", c.now)
    return HOLD if waited < TANK_WAIT_S - S.TICK_SLACK_S else go_unseen(c)


def go_unseen(c):
    """Attack a lock only a status lists by id (Supervisor msg_a988fd77cfd8 F3): the server walks the tank to it as
    for any attack, never a move_to toward a point nobody knows. Not accepted (refused, or not on it yet): again every
    ATTACK_REFRESH_S (memory["unseen_t"], stamped when a row picks it), HOLD in between; once accepted the attack
    rule's 4 s chase refresh takes over (engaged)."""
    x, m = lock(c), c.memory
    t = (m.get("unseen_t") or {}).get(x["id"])
    if t is not None and c.now - t < ATTACK_REFRESH_S - S.TICK_SLACK_S:
        return HOLD
    m["unseen_t"] = {x["id"]: c.now}
    where = f"{c.flags['yd']:.0f} yd off" if x.get("pos") else "no position"
    d = x.get("member_yd")
    near = f"{d:.0f} yd from {victim(x)}" if d is not None else f"on {victim(x)}"
    return {"do": "attack", "target": x["id"],
            "why": f"{x.get('name')} {near}: only its status lists it ({where}), attack, the server walks in"}


FAR_LOCK = (
    # case            condition        then                # why, and whose rule
    ("outranked",     outranked_far,   go_outranked),      # G1 换来的锁定（打治疗或血 <50% 的队员，比原锁定更危险）在
                                                           # 6-15 码外、走过去不惊动没开打的怪：马上过去 (用户 2026-12-08 按评分表定)
    ("outranked_blocked", outranked_blocked, release_outranked),  # G1 换来的远处锁定，走过去会惊怪了：放掉它，下轮重新选
    ("sheep_only",    sheep_go,        go_sheep),          # 只剩被变羊的怪、走过去不惊怪：马上过去打它，副本里也一样
                                                           # (Supervisor msg_b282b61c5973 G1，用户规则：羊也要杀掉再走)
    ("sheep_blocked", sheep_blocked,   hold),              # 同一只羊，走过去会惊怪（或离治疗太远）：原地等，不发命令
                                                           # (用户规则：走不通就等；review-sheep-only-20261211 低 1)
    ("instance_on_member", instance_on_member, go),        # 副本里它在打队员、2 秒没过来、它 15 码内和路上都没有
                                                           # 没开打的怪：过去 (G2，用户 2026-12-08 按评分表定)；只在
                                                           # status 里的不算
    ("hidden_on_member", hidden_on_member, go_unseen),     # 副本里只在队员 status 里的攻击者，status 说它离那个队员
                                                           # <= 8 码、走到那里不惊怪：按 id attack (Supervisor msg_172a340b7198)
    ("in_instance",   in_instance,     hold),              # 副本里等怪自己过来，坦克不走上去 (user 2026-12-06)
    ("unseen",        unseen,          wait_unseen),       # 大陆上只在 status 里、没坐标的攻击者：离它打的队员 <= 30 码
                                                           # 就等 4 秒再按 id attack，更远或不知道多远就等；不往猜的点走
                                                           # (Supervisor msg_172a340b7198)
    ("next_in_fight", next_in_fight,   go),                # 群殴中已杀掉一只，它在打队友，路上没有没开打的怪：马上
                                                           # 过去，它在走过来也迎上去 (user 2026-12-07)
    ("coming",        is_coming,       hold_restart_wait), # 它在朝坦克走：等它走到近战距离 (2026-12-03)
    ("on_healer",     on_healer,       go),                # 它在打 Owenheal：马上过去 (2026-12-03)
    ("near_mob",      near_mob,        take_near),         # 开关 near_mob_over_far_lock（默认关）：被 30 码限制挡住时，
                                                           # 改打贴身在打队伍的怪 (Supervisor 2026-12-08，等用户)
    ("healer_far",    healer_far,      hold_count_wait),   # 大陆上：它离 Owenheal 超过 30 码，原地等，这一轮不发命令
                                                           # (Supervisor 2026-12-08)
    ("other_wait",    lambda c: True,  wait_then_go),      # 其他：先等 4 秒，不过来再过去 (2026-12-03)
)


TREE = Group(
    "Owentank",
    breath.RULE,  # under water and about to drown: surface first (all five guards, 2026-12-05)
    S.retreat_group(stuck_to=HEALER, rooted=(S.HIT_BACK,)),  # the party retreats (module 2 decides, user 2026-12-06):
                                       # walk the way back, no attack; a stuck leg: on toward Owenheal (Supervisor
                                       # 2026-12-08); rooted: hit back the nearest mob on it, a stun: nothing
                                       # (Supervisor 2026-12-08, msg_1f58903c6869)
    S.travel_group(),  # travelling, hold fire (module 2 judges it, user 2026-12-06): no lock, taunt or attack
    Rule("B_out_of_combat", lambda c: not fight(c), lambda c: HOLD),
    Group("C_fight",
          Rule("drop_sheep", lambda c: True, drop_sheep),
          Rule("stop_chase", lambda c: True, S.b_stop_chase),
          Rule("lock_out_of_view", lambda c: c.flags.get("lock_why") == "kept_out_of_view", lambda c: HOLD),
          Rule("no_target", lambda c: not lock(c), lambda c: HOLD),
          Rule("sheep_only", sheep_open_due, open_sheep),  # only sheep left, one in reach: open on it (G1)
          Rule("taunt", lambda c: bool(lock(c)) and not S.gcd(c), taunt),
          Rule("attack", engaged, attack),
          Rule("interrupt", lambda c: in_reach(c) and not S.gcd(c), interrupt),
          Rule("threat", lambda c: in_reach(c) and not S.gcd(c), threat),
          Rule("hit", in_reach, lambda c: HOLD),
          Rule("chase", on_lock, lambda c: HOLD),
          Group("far_lock", *(Rule(name, when, then) for name, when, then in FAR_LOCK), when=far),
          when=fight),
    prepare=prepare,
)
