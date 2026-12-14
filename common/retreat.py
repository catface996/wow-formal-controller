"""Stage 5: the whole party retreats (大撤退) along the way it came: one judgement for all five guards.

User 2026-12-06: "增加另外一个机制，就是整个team大撤退，发现有大量怪物朝队伍跑过来，并且基于数量，等级，精英，普通等个数的判断，
决定是否大撤退，如果[确定]大撤退，就要使用队列里的点位，自动move到对应的下一个点位，直到脱离战斗，或者[没]有位置可选"; then
"先按照你的建议来写一个版本，记录好日志，方便后续的分析优化" (my eight proposals as they were) and "不同角色的加权值不一样，比如，
队伍没了tank，没人抗，不容打赢，没了治疗，也不容易打赢".

  threat   every mob fighting the party (on a living member's attackers) and every hostile mob coming at it: within
           COMING_YD of the nearest member and closing in by COMING_YD_S or more, its own movement over the last ~2 s
           against where the members stand now; an elite / rare / boss also from COMING_BIG_YD (60) when at least
           COMING_BIG_HEADING of its own speed is closing in (msg_8deacd5ac8d6). Each weighs its rank (RANK_WEIGHT: normal 1, rare 2, elite 3,
           rare elite 4, boss 10; unknown 1) times its level against the party's average (x1.2 a level above, x0.8 a
           level below, at least 0.3). threat = the sum. Only the mobs on the main's map count (2026-12-08 10:51,
           Shadowfang Keep: the main walked out of the instance to map 0 while the other four fought Rethilgore's
           group on map 33, about 480 yd away by raw coordinates; those mobs scored 3.9, then 2.1, against the main's
           line 1.8 and a retreat started on map 0; the Supervisor: "撤退跨地图混算 ... 只按同一张地图算"), by the rule
           the travel hold uses too (common/samemap.py; Supervisor msg_7bcc777453c9: "规则要统一"): a mob the record
           lists (somebody's look shows it) is on the maps of the members whose look sees it (its seen_by: a look
           lists only its own map's units, while the mob's target is only an id and may still name the main that
           walked out); an attacker only a status lists (seen: false: no sighting, no position) is on the map of the
           member whose status lists it; an attacker seen only from beyond the record's range_yd (100 yd: seen: true
           but not in the record's mobs, so its viewers are unknown) is on no known map and does not count (it used
           to go by its target, which may still name a member on another map: followup review item 1). A member
           whose map is unknown is not on the main's map. With no main, or the main's map unknown (unreadable this
           round, its status not read yet), every mob counts as before. A member's map is its last status's
           (collector/record.py): with status_s up to poll_s (config.json: 1 and 1) the status is read right after
           the look every round, so it changes with the look; with a longer status_s, or when that status read fails
           (the look read), the member counts on its old map until its next good status read.
  strength the members alive near the main (same map, HERE_YD), each by its role weight (retreat_weights: the tank
           and the healer 1.5, the paladin 0.8, the mage and the rogue 0.6; full party 5.0): without its tank or its
           healer the party is much weaker (the user's words above).
  line     retreat_threat (6) x strength / full strength: 6 with all five, 4.2 without the tank (or the healer), 2.4
           without both.
  start    threat >= line, unless: no main; an instance or an unknown map (retreat_in_instances 0: no leash there,
           running never sheds them, and the agents pull elites there on purpose); the main has no way back (its
           trail on this map); a coming mob within BLOCK_YD of the first BLOCK_LEG_YD of the way back (they come from
           behind: running back runs into them, fight here). A skip is logged when its reason changes.
  routes   (retreat_one_route 1, the default since 2026-12-12 msg_bed3986416f3: every member takes the main's way,
           from its point nearest to him on: join_route) else at the start, each member's own trail on the main's map, newest point first, up to a break (a jump of more
           than the trail's jump_yd), points within ROUTE_SKIP_YD of where it stands left out; a member without one
           takes the main's. Fixed for the retreat: the guards walk them point by point (decide/trees/shared.py
           r_walk).
  end      out of combat (CALM_S without any sign: nobody near the main in combat or attacked by a mob on the main's
           map, no mob on the main's map fighting or coming: a member fighting on another map does not keep the
           retreat going, nor does a mob on another map whose target still names the main, which the record's own
           attacked flag counts: followup review item 2, Supervisor msg_7bcc777453c9), or the main at
           its route's last point ("no more points": nothing left to choose), or the main stuck (moved < STUCK_YD in
           STUCK_S, judged only on a round that read its position: an unreadable main raised a TypeError there and
           no guard file was written that round, Supervisor msg_7bcc777453c9), or no main, or "chased" (below). Then
           the party fights as before; no second retreat until that episode is over.
  chased   (撤退 a; Supervisor msg_55b3a13596e0 for the user, who decided by the scorecard
           orca/scorecard-guard-changes-20261208.md #3: "撤退超过 20 秒、追兵仍在打同一个人 → 结束撤退，回到正常战斗";
           this overrides his earlier "暂时不需要优化撤退方案"; 2026-12-08 had 8 retreats of 45 s or more, 6 with deaths)
           running has not shed the chasers: some member here (alive, near the main on its map) is hit now by a mob
           that has been hitting that same member for retreat_chase_s (20) or more in this retreat, counted from its
           start round. "Hitting him" in a round (Supervisor msg_f64cda038366 decision 3, review-retreat-ab item 5: a
           Frost-Nova-rooted mob 50 yd back, a sheep that still names its last victim, a chaser that cannot keep up
           must not count) = in his attackers on the main's map (samemap.attackers_on: its look target is him, or
           only his status lists it; the list the threat counts as "fighting") AND within CHASE_YD (10) of him this
           round (the attackers entry's distance, the record's: his own look's when he sees it, else from the
           positions; none known: not counted). A pair (member, mob) counts from its first such round; a gap (no such
           round) of up to CHASE_GAP_S (5) keeps it (a look that missed it, a melee mob a step outside 10 yd between
           swings), a longer one starts it again at its next such round (that chaser was shed for a while). A mob
           that turned to someone else is a new pair on him; one that stopped (evaded home, died) is no pair.
           Withheld (decision 4) while any mob fighting the party on the main's map (the threat's "fighting" list:
           every living member's attackers, at any distance, not only the counted ones: stopping to fight brings
           every mob that is on the party into that fight, a rooted or slower strong one a few seconds later) is
           above the party's average level by longmove's danger line: a normal mob DANGER_LEVELS (7) or more, an
           elite / rare / rare elite / boss (BIG_RANKS, longmove/danger.py's) or an NPC (record kind "npc") at
           DANGER_LEVELS_ELITE (3) or more (longmove/danger.py counts: level >= party level + line; a line 0 turns
           that kind off; the numbers are longmove's effective danger_levels / danger_levels_elite, read by its own
           loader when module 2 starts, config.longmove_lines; an attacker only a status lists has no rank or kind:
           the normal line). A hostile NPC guard (hostile_guard: longmove/danger.py's own hostile_mobs and is_guard,
           roles gossip alone or none) withholds it whatever its level while longmove's danger_guards_all is on
           (Supervisor msg_fc2927e4bdde no. 2, as longmove counts guards; its effective value read with the two
           lines, common's copy DANGER_GUARDS_ALL 1; off: a guard by the NPC line, 3). Running on is then the retreat
           as it was before 撤退 a. Such a mob is remembered for the retreat (strong_seen: when it was last too strong,
           its rank / NPC / guard, the highest level seen; the follow-up review item 1, Supervisor msg_2bc12abbf6b8):
           one too strong within CHASE_GAP_S (5 s, the gap the pair counting tolerates) still withholds the end, and a
           round's entry without rank or kind (only a status lists it) is judged by what was seen of it; so the round
           it killed its target (a dead member's attackers do not count) or a look that missed it does not end the
           retreat, and a strong mob shed or killed lets it end 5 s later. A chase_withheld line (at most every
           WITHHELD_LOG_S, or when the strongest changes) names the strongest of them (seen_s_ago) and the guards
           among them. The end line names the
           member and his counted mobs (distance, for how long) with the line, strength and party level. A member
           farther than HERE_YD (100) from the main is not here: his chasers do not end the retreat, though they
           still count in the threat and keep its fight going (the healer's 撤退 b stand is limited so that it does
           not fall that far behind: decide/trees/healer.py MOBBED).

Logs (common.jsonl, {"retreat": ...}) for analysing and tuning it later: start (threat, line, strength, every mob with
its weight, how it counts, distance, closing speed; route lengths), skip (why), tick (every TICK_S while it runs:
threat, chasers, the main's points left, hp, the member the same counted mob has hit the longest and for how long),
end (how, after how long, how far the main got; chased: the member, the mobs with their distance, the limit, line,
strength, party level), chase_withheld (撤退 a held back by a too strong chaser or a hostile guard), and one assess
line per danger episode (its peak threat against the line, the mobs at the peak, whether it retreated), so the
threshold can be checked against real fights."""
import json
import math
from pathlib import Path

from . import samemap

try:   # 撤退 a's guard test is longmove's own (Supervisor msg_fc2927e4bdde: judge "guard" exactly as longmove does);
    #    longmove/danger.py imports math only, so importing it has no side effects
    from longmove.danger import hostile_mobs as longmove_hostile_mobs, is_guard as longmove_is_guard
except Exception:  # noqa: BLE001  module 2 starts all the same: no mob is a guard, the level lines only
    longmove_hostile_mobs = longmove_is_guard = None   # (config.longmove_lines says so in the start line)

COMING_YD, COMING_YD_S = 40.0, 2.0
COMING_BIG_YD = 60.0   # wow commander msg_8deacd5ac8d6 (2): an elite / rare / boss (BIG_RANKS) counts as coming from here
COMING_BIG_HEADING = 0.7   # ... beyond COMING_YD only when this share of its own speed or more is closing in
RANK_WEIGHT = {"normal": 1.0, "rare": 2.0, "elite": 3.0, "rare_elite": 4.0, "boss": 10.0}
LEVEL_UP, LEVEL_DOWN, LEVEL_MIN = 1.2, 0.8, 0.3
HERE_YD = 100.0       # the default of config retreat_here_yd (160 since 2026-12-12, wow commander msg_143ab8e4e5f9)
FAR_YD = 400.0        # a member farther than retreat_here_yd but within this of the main gets a way too: to the main,
#                       then the main's way back (22:34 Owenblade, 135 yd off, got none and died alone)
BLOCK_YD, BLOCK_LEG_YD, MELEE_YD = 20.0, 30.0, 8.0
ROUTE_SKIP_YD = 4.0
JOIN_SKIP_YD = 8.0     # join_route: the main's points this close to a member are behind him already (the five stand
#                        a few yd apart; decide's retreat walk wants the first point back the way they came)
ARRIVE_YD = 4.0
STUCK_YD, STUCK_S = 2.0, 6.0
CALM_S = 3.0
CHASE_S = 20.0    # 撤退 a: the same mob on the same member this long in a retreat ends it (config retreat_chase_s)
CHASE_YD = 10.0   # ... counted in a round only while that mob is this close to him (Supervisor msg_f64cda038366 no. 3)
CHASE_GAP_S = 5.0  # ... a pair not counted for longer than this starts again (that chaser was shed for a while)
# ... withheld while a mob fighting the party is this many levels above the party's average (longmove's danger line,
# Supervisor msg_f64cda038366 no. 4): copies of longmove/config.py's defaults danger_levels / danger_levels_elite, used
# when longmove's loader cannot be read (common/config.py longmove_lines; test_retreat.Strong checks they are equal)
DANGER_LEVELS, DANGER_LEVELS_ELITE = 7, 3
# ... and while a hostile NPC guard fights the party, whatever its level (Supervisor msg_fc2927e4bdde no. 2: longmove's
# danger_guards_all, read the same way; this copy of its default is used when its loader cannot be read)
DANGER_GUARDS_ALL = 1
BIG_RANKS = frozenset({"elite", "rare", "rare_elite", "rareelite", "boss", "worldboss"})   # longmove/danger.py's
# never abandon the chased (wow commander 2026-12-13 msg_a9c2fea8663b; the user: "两只蜘蛛能打过，为什么要撤退";
# ontology rule fight-if-winnable-never-abandon-chased:v1; 15:01 Searing Gorge: two normal Glassweb Spiders 44 / 45
# (+9 over the party) webbed Owenheal, the four ran on, 撤退 a was withheld as "too strong", he died at 15:02):
WINNABLE_MAX = 3      # wow commander msg_5ff2e7236eac (grind --pack-max 3): 3 only when each is at most the party's top
#                       level + 1 (WINNABLE_PACK_ABOVE), 2 at any level as before
WINNABLE_PAIR, WINNABLE_PACK_ABOVE = 2, 1
#                       winnable: at most this many mobs fighting or coming, all normal (no elite / rare / boss, no NPC
#                       or guard), with all five here
CHASE_NORMAL_S = 8.0  # winnable and the same mob on the same member this long while his hp drops: the retreat ends
HELD_MAX_S = 15.0     # a member rooted / stunned and hit: winnable, the retreat ends at once; else the others wait
HELD_HP_PCT = 25.0    # within HOLD_FOR_YD of him (hold_for) and it ends after this long held, or once his hp is below this
HOLD_FOR_YD = 30.0    # (the guards' r_walk keeps them this close to him)
HELD_FRESH_S = 3.0    # his status at most this old says whether he is held (decide/trees/shared.py's)
WITHHELD_LOG_S = 10.0  # a chase_withheld line at most this often (or when the strongest chaser changes)
TICK_S = 5.0
CONTINENTS = (0, 1)
DEFAULT_WEIGHTS = {"Owentank": 1.5, "Owenheal": 1.5, "Owenlight": 0.8, "Owenfrost": 0.6, "Owenblade": 0.6}


def _d2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _d3(a, b):
    dz = a[2] - b[2] if len(a) > 2 and len(b) > 2 and a[2] is not None and b[2] is not None else 0.0
    return math.hypot(a[0] - b[0], a[1] - b[1], dz)


def _seg(p, a, b):
    """Flat distance from p to the segment a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    u = 0.0 if n < 1e-9 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.hypot(p[0] - (a[0] + u * dx), p[1] - (a[1] + u * dy))


def _r(v):
    return None if v is None else round(v, 1)


def _pos(p):
    return [round(float(v), 1) for v in p[:3] if v is not None] if p else None


def off(error):
    """The output of a round whose judgement raised (common/pipeline.py, Supervisor msg_9e5b77e04755: "某一步出错只关掉
    那一步"): no retreat and no routes, so the five guards fight as they would without this stage; state "error" and
    the error for whoever reads it (/api/party: pause_moves false)."""
    return {"on": False, "state": "error", "since": None, "why": None, "score": None, "line": None, "strength": None,
            "threats": None, "routes": {}, "error": error}


def level_factor(mob_level, party_level):
    if not isinstance(mob_level, (int, float)) or not isinstance(party_level, (int, float)):
        return 1.0
    d = mob_level - party_level
    return LEVEL_UP ** d if d >= 0 else max(LEVEL_MIN, LEVEL_DOWN ** (-d))


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def chase_yd(a, me_pos):
    """How far an attackers entry `a` is from the member it attacks: the entry's distance (collector/record.py
    attackers_of: that member's own look's when it lists the mob, else from the positions; a status-only one: its
    status'), else from the entry's position and `me_pos`; None when neither is known."""
    d = a.get("distance")
    if _num(d):
        return float(d)
    p = a.get("pos")
    if p and me_pos and len(p) >= 2 and all(_num(v) for v in p[:2]):
        return _d3(p, me_pos)
    return None


def danger_line(rank, npc, normal, big):
    """longmove/danger.py Levels.of: the levels above the party a mob must be to count as too strong: `big` for an
    elite / rare / boss rank (BIG_RANKS) or an NPC, `normal` for the rest (0: that kind never counts)."""
    return big if npc or str(rank or "").lower() in BIG_RANKS else normal


def too_strong(level, rank, npc, party_level, normal, big, guard=False, guards_all=False):
    """longmove/danger.py counts with the party's average level for the main's: a hostile NPC guard (guard:
    hostile_guard) whatever its level when guards_all is on (a party level known, as longmove wants a main level);
    else level >= party level + its line (a guard by the NPC line)."""
    if guard and guards_all:
        return _num(party_level)
    n = danger_line(rank, npc or guard, normal, big)
    return bool(n) and _num(level) and _num(party_level) and level >= party_level + n


def hostile_guard(x):
    """Is record mob x a hostile NPC guard, judged as longmove judges the mobs of its view: longmove/danger.py
    hostile_mobs (hostile, alive, a name, a level and a position) and is_guard (kind npc and its look roles gossip
    alone or none, the Tarren Mill Deathguard [gossip], the Southshore Guard []; Supervisor 2026-12-08 "敌对、而且除了
    gossip 没有任何服务角色的"). A neutral NPC the record keeps while it attacks the party is not one (longmove looks at
    hostile mobs only). False without longmove's functions (not importable)."""
    if longmove_is_guard is None or longmove_hostile_mobs is None or not isinstance(x, dict):
        return False
    return bool(longmove_hostile_mobs([x])) and bool(longmove_is_guard(x))


def route_of(trail, pos, dry=False):
    """A member's way back: its trail's points newest first, up to a break, leaving out the ones next to `pos`. dry
    (retreat_skip_water): the points where he swam are left out too (2026-12-12 17:41, the way back through shallow
    water: 17 yd in 20 s, the murlocs swam after them), unless that leaves none; the guard's move_to finds the way
    to the next dry point on the server's navmesh."""
    if trail is None or not pos:
        return []
    pts = [(p["pos"], bool(p.get("swim"))) for p in reversed(list(trail.points))]
    out, wet, prev = [], [], None
    for p, swim in pts:
        if prev is not None and _d3(prev, p) > trail.jump_yd:
            break
        out.append(list(p))
        wet.append(swim)
        prev = p
    if out and _d3(out[0], pos) > trail.jump_yd:
        return []        # not on this path (a teleport since the last point)
    if dry and any(wet) and not all(wet):
        out = [p for p, w in zip(out, wet) if not w]
    while out and _d3(out[0], pos) <= ROUTE_SKIP_YD:
        out.pop(0)
    return out


def join_route(route, pos):
    """The main's way back for a member at pos (retreat_one_route): from its point nearest to him on, leaving out the
    ones next to him (he walks there first, then along it with the main)."""
    if not route or not pos:
        return list(route or [])
    i = min(range(len(route)), key=lambda k: _d3(route[k], pos))
    out = [list(p) for p in route[i:]]
    while len(out) > 1 and _d3(out[0], pos) <= JOIN_SKIP_YD:
        out.pop(0)       # the one he stands by (a few yd beside the main's line): the next one back is his first
    return out


FORCE_FILE = Path(__file__).resolve().parents[1] / "data" / "retreat_force.json"


class Retreat:
    def forced(self, ts):
        """A forced retreat asked for (data/retreat_force.json {"until": epoch s}, written by collector/reenter.py when
        a member is in combat right after entering the world; wow commander 2026-12-12 msg_143ab8e4e5f9): while it
        lasts any threat starts the retreat, not only one at the line."""
        try:
            until = float(json.loads(Path(self.force_path).read_text(encoding="utf-8")).get("until"))
        except (OSError, ValueError, TypeError, AttributeError):
            return False
        return until > ts

    def __init__(self):
        self.force_path = FORCE_FILE
        self.track = {}       # mob id -> [(ts, pos)] of the last seconds
        self.state = "idle"   # idle / retreat / done (until the danger episode is over)
        self.since = None
        self.why = None
        self.routes = {}
        self.sign_t = None    # the last time there was any sign of danger
        self.ep_start = None
        self.peak = None      # the episode's highest threat: {"score", "line", "mobs", "t"}
        self.last_skip = None
        self.start_pos = None
        self.main_seen = []   # [(ts, pos)] of the main while retreating (stuck check)
        self.tick_t = None
        self.retreated = False
        self.chase = {}       # (member, mob id) -> {"first", "last"}: the rounds of this retreat that mob was hitting
        #                       that member close by (撤退 a: the first counted round, the latest; a gap > CHASE_GAP_S
        #                       starts it again)
        self.withheld = None  # the last chase_withheld line: {"t", "id" (its strongest chaser)} (rate limit)
        self.hopeless_t = None  # the last chase_withheld "hopeless" line (retreat_chase_hopeless; rate limit)
        self.held_t = {}       # member -> since when he has been held (rooted / stunned) and hit in this retreat
        self.hold_for = None   # {"member", "pos", "since", "aura"}: the others wait within HOLD_FOR_YD of him
        self.strong_seen = {}  # mob id -> {"t" (the last round it was too strong), "rank", "npc", "guard", "level"
        #                        (the highest seen), "entry" (its strong() entry then)}: the too strong mobs seen
        #                        fighting the party in this retreat (follow-up review item 1; a new retreat: empty)

    def threats(self, ind, rec, here, ts, window, on_map=None):
        """[{"id", "name", "rank", "level", "w", "how" (fighting / coming), "yd", "closing_yd_s"}] heaviest first.
        on_map: the members on the main's map (samemap.members_on); only the mobs and attackers on it count
        (common/samemap.py: a mob the record lists by its seen_by, an attacker only a status lists by the map of the
        member it attacks, one seen only from beyond range_yd not at all). None: every mob counts."""
        members, raw = ind.get("members") or {}, rec.get("members") or {}
        now_pos = [members[n]["pos"] for n in here if members[n].get("pos")]
        lv = [raw[n].get("level") for n in here if isinstance((raw.get(n) or {}).get("level"), (int, float))]
        party_level = sum(lv) / len(lv) if lv else None
        mobs = {str(x.get("id")): x for x in rec.get("mobs") or [] if isinstance(x, dict) and x.get("pos")}
        for k in [k for k in self.track if k not in mobs]:
            del self.track[k]
        for k, x in mobs.items():
            pts = [(t, p) for t, p in self.track.get(k, []) if ts - t <= window and t < ts] + [(ts, list(x["pos"]))]
            self.track[k] = pts
        mobs = {k: x for k, x in mobs.items() if samemap.mob_on(x, on_map)}
        on_att = samemap.attackers_on(rec, on_map)
        att = {}      # mob id -> one attackers entry of a living member, on the main's map
        for n, i in members.items():
            if isinstance(i, dict) and i.get("state") == "alive":
                for a in on_att.get(n) or []:
                    att.setdefault(str(a["id"]), a)
        out = []
        for k in set(att) | set(mobs):
            x = mobs.get(k)
            yd = min((_d3(x["pos"], p) for p in now_pos), default=None) if x else None
            closing = speed = None
            if x and now_pos:
                old = [(t, p) for t, p in self.track.get(k, [])[:-1] if ts - t >= 0.5]
                if old:
                    t0, p0 = old[0]
                    closing = (min(_d3(p0, p) for p in now_pos) - yd) / (ts - t0)
                    speed = _d3(p0, x["pos"]) / (ts - t0)
            if k in att:
                how = "fighting"
            elif x and x.get("reaction") == "hostile" and yd is not None and closing is not None \
                    and closing >= COMING_YD_S and (yd <= COMING_YD or (
                        str(x.get("rank") or "").lower() in BIG_RANKS and yd <= COMING_BIG_YD
                        and speed is not None and closing >= COMING_BIG_HEADING * speed)):
                # review-elite 2: the 40-60 yd band only for one heading at the party (most of its own movement is
                # closing in), not an elite running past
                how = "coming"
            else:
                continue
            src = x or att[k]
            rank, level = (x or {}).get("rank"), src.get("level")
            w = RANK_WEIGHT.get(rank, 1.0) * level_factor(level, party_level)
            out.append({"id": k, "name": src.get("name"), "rank": rank, "level": level, "w": round(w, 2),
                        "how": how, "yd": _r(yd), "closing_yd_s": _r(closing), "pos": _pos(x["pos"]) if x else None})
        out.sort(key=lambda m: -m["w"])
        return out, party_level

    def blocked(self, threats, route, main_pos):
        """Coming mobs (not on the party yet) within BLOCK_YD of the first BLOCK_LEG_YD of the way back."""
        if not route:
            return []
        end = next((p for p in route if _d2(p, main_pos) >= BLOCK_LEG_YD), route[-1])
        return [m for m in threats if m["how"] == "coming" and m["pos"] and (m["yd"] or 0) > MELEE_YD
                and _seg(m["pos"], main_pos, end) <= BLOCK_YD]

    def step(self, ind, rec, main, ts, cfg, trails):
        """One round. trails: member -> common.trail.MapTrails. -> (the output for the guards, [lines to log])."""
        members, raw = ind.get("members") or {}, rec.get("members") or {}
        poll = rec.get("poll_s") if isinstance(rec.get("poll_s"), (int, float)) and rec.get("poll_s") > 0 else 1.0
        window = max(2.0, 2 * poll) + 0.5
        mi = members.get(main) if main else None
        mpos, mmap = (mi or {}).get("pos"), (mi or {}).get("map")
        # carried by a flight path or a ship (2026-12-07 05:01-05:02: flying over Searing Gorge / Burning Steppes the
        # party "met" a Magma Elemental 47 and a Rogue Black Drake 52, score 343 - mobs on the ground below a flight;
        # only "no way back" kept it from a retreat that would have run on after landing): nobody carried is here,
        # and while the main is carried nothing is judged
        carried = lambda i: bool(i.get("flying") or i.get("transport"))  # noqa: E731
        here_yd = float(cfg.get("retreat_here_yd") or HERE_YD)
        here = [n for n, i in members.items() if isinstance(i, dict) and i.get("state") == "alive" and i.get("pos")
                and not carried(i)
                and (not mpos or (i.get("map") == mmap and _d3(i["pos"], mpos) <= here_yd))]
        if mi and carried(mi):
            here = []
        weights = cfg.get("retreat_weights") or DEFAULT_WEIGHTS
        full = sum(weights.get(n, 1.0) for n in members) or 1.0
        strength = sum(weights.get(n, 1.0) for n in here)
        line = cfg["retreat_threat"] * strength / full
        # only the mobs on the main's map (2026-12-08 10:51 Shadowfang Keep, common/samemap.py)
        on_map = samemap.members_on(members, main)
        threats, party_level = self.threats(ind, rec, here, ts, window, on_map)
        score = round(sum(m["w"] for m in threats), 2)
        # attacked: by a mob on the main's map (the record's flag also counts one on another map still naming him:
        # followup review item 2, Supervisor msg_7bcc777453c9 "撤退结束判断也按地图过滤被攻击标记")
        on_att = samemap.attackers_on(rec, on_map)
        fight = any(members[n].get("combat") or on_att.get(n) for n in here)
        counted = self._counted(here, on_att, members)   # 撤退 a: who is hit close by whom this round
        if threats or fight:
            self.sign_t = ts
            if self.ep_start is None:
                self.ep_start, self.peak, self.last_skip, self.retreated = ts, None, None, False
        active = self.sign_t is not None and ts - self.sign_t < CALM_S
        logs = []
        if active and (self.peak is None or score > self.peak["score"]):
            self.peak = {"score": score, "line": round(line, 2), "mobs": threats[:8], "t": ts,
                         "strength": round(strength, 2), "here": here}
        if not active:
            if self.state == "retreat":
                logs.append(self._end(ts, "out of combat", mpos, members, score))
            if self.ep_start is not None and self.peak is not None:
                pk = self.peak
                logs.append({"retreat": "assess", "peak": pk["score"], "line": pk["line"],
                             "ratio": round(pk["score"] / pk["line"], 2) if pk["line"] else None,
                             "retreated": self.retreated, "strength": pk["strength"], "here": pk["here"],
                             "mobs": [{k: m[k] for k in ("name", "rank", "level", "w", "how", "yd")} for m in pk["mobs"]],
                             "episode_s": round(ts - self.ep_start, 1), "party_level": _r(party_level)})
            self.ep_start, self.peak = None, None
            self.state, self.routes = "idle", {}
        elif self.state == "idle" and ((score >= line and line > 0) or (score > 0 and self.forced(ts))):
            dry = bool(cfg.get("retreat_skip_water"))
            route_main = route_of(trails.get(main).queue(mmap) if main in trails else None, mpos, dry) if mi else []
            why_not = None
            if mi is None:
                why_not = "no main"
            elif mmap not in CONTINENTS and not cfg.get("retreat_in_instances"):
                why_not = "in an instance (or on an unknown map): no leash there"
            elif not route_main:
                why_not = "no way back (the main has no trail here)"
            else:
                blk = self.blocked(threats, route_main, mpos)
                if blk:
                    why_not = "mobs on the way back: " + ", ".join(str(m["name"]) for m in blk[:3])
            if why_not:
                if why_not != self.last_skip:
                    self.last_skip = why_not
                    logs.append({"retreat": "skip", "why": why_not, "main": main, "score": score, "line": round(line, 2),
                                 "strength": round(strength, 2), "mobs": threats[:8]})
            else:
                self.routes = {}
                one = cfg.get("retreat_one_route")
                for n in here:
                    if one and n != main:
                        # every member along the main's way (wow commander 2026-12-12 msg_bed3986416f3: 17:55 each took
                        # his own trail, the five split up, Owenblade's led back into the Mirefin nest and he died)
                        self.routes[n] = join_route(route_main, members[n]["pos"]) or route_main
                        continue
                    r = route_of(trails[n].queue(mmap), members[n]["pos"], dry) if n in trails else []
                    self.routes[n] = r or route_main
                for n, i in members.items():   # alive farther off on this map: run to the main, then his way back
                    if n in self.routes or not isinstance(i, dict) or i.get("state") != "alive" or not i.get("pos") \
                            or carried(i) or i.get("map") != mmap or not mpos or _d3(i["pos"], mpos) > FAR_YD:
                        continue
                    self.routes[n] = [list(mpos)] + join_route(route_main, mpos)
                self.state, self.since, self.retreated = "retreat", ts, True
                self.why = (f"threat {score:g} >= {line:.1f} (strength {strength:.1f} of {full:.1f})" if score >= line
                            else f"forced (collector.reenter: in combat right after entering the world), threat {score:g}")
                self.start_pos, self.main_seen, self.tick_t = list(mpos), [(ts, list(mpos))], ts
                self.chase, self.withheld, self.strong_seen = {}, None, {}
                self.held_t, self.hold_for = {}, None
                self._chase_note(ts, counted)
                self._strong_round(ts, threats, rec, party_level, cfg)
                logs.append({"retreat": "start", "why": self.why, "main": main, "map": mmap, "score": score,
                             "line": round(line, 2), "strength": round(strength, 2), "full": round(full, 2),
                             "here": here, "party_level": _r(party_level), "mobs": threats[:12],
                             "routes": {n: len(r) for n, r in self.routes.items()}})
        elif self.state == "retreat":
            how, chased = None, None
            self._chase_note(ts, counted)
            strong, normal, big, guards_all = self._strong_round(ts, threats, rec, party_level, cfg)
            if mi is None or main not in self.routes:
                how = "no main"
            else:
                route = self.routes[main]
                if mpos:
                    self.main_seen = [(t, p) for t, p in self.main_seen if ts - t <= STUCK_S] + [(ts, list(mpos))]
                if mpos and route and _d3(mpos, route[-1]) <= ARRIVE_YD:
                    how = "no more points"
                elif not route:
                    how = "no more points"
                elif mpos and len(self.main_seen) > 1 and ts - self.since >= STUCK_S and \
                        ts - self.main_seen[0][0] >= STUCK_S - poll and \
                        max(_d3(p, mpos) for _t, p in self.main_seen) < STUCK_YD:
                    # only on a round that read its position (Supervisor msg_7bcc777453c9: with the main unreadable
                    # this raised a TypeError, and none of the five guard files was written that round)
                    how = "stuck"
            if how is None:
                how, chased = self._never_abandon(ts, threats, rec, raw, members, counted, here, strength, full, logs)
            if how is None:
                # 撤退 a: the same mob still on the same member after retreat_chase_s (module docstring, "chased"),
                # unless a too strong mob fights the party, or did within CHASE_GAP_S (decision 4 and the follow-up
                # review item 1: it is withheld, the retreat runs on)
                chased = self._chased(ts, counted, here, cfg.get("retreat_chase_s") or CHASE_S)
                hopeless = cfg.get("retreat_chase_hopeless") or 0.0
                if chased:
                    if strong:
                        line_w = self._withheld(ts, chased, strong, party_level, normal, big, guards_all)
                        if line_w:
                            logs.append(line_w)
                        chased = None
                    elif hopeless and line > 0 and score >= line * hopeless:
                        # still far too many to fight (retreat_chase_hopeless x the line): running on is the only
                        # chance (they may leash), stopping here is the wipe of 2026-12-12 17:42
                        if ts - (self.hopeless_t or -1e9) >= WITHHELD_LOG_S:
                            self.hopeless_t = ts
                            logs.append({"retreat": "chase_withheld", "why": "hopeless",
                                         "after_s": round(ts - (self.since or ts), 1), "member": chased["member"],
                                         "mobs": chased["mobs"], "score": score, "line": round(line, 2),
                                         "hopeless": hopeless})
                        chased = None
                    else:
                        how = "chased"
                        chased.update(line=round(line, 2), strength=round(strength, 2), party_level=_r(party_level))
            if how:
                logs.append(self._end(ts, how, mpos, members, score, **(chased or {})))
                self.state = "done"
            elif ts - (self.tick_t or ts) >= TICK_S:
                self.tick_t = ts
                held = self._held(ts, counted, here)
                logs.append({"retreat": "tick", "main": main, "after_s": round(ts - self.since, 1), "score": score,
                             "chasers": sum(1 for m in threats if m["how"] == "fighting"),
                             "coming": sum(1 for m in threats if m["how"] == "coming"),
                             "main_left": self._left(self.routes.get(main) or [], mpos),
                             "hp": {n: members[n].get("hp_pct") for n in here},
                             # the member the same mob has attacked the longest in this retreat (撤退 a's measure)
                             "chased": held[0][1] if held else None,
                             "chased_s": round(held[0][0], 1) if held else None})
        out = {"on": self.state == "retreat", "state": self.state, "since": self.since if self.state != "idle" else None,
               "why": self.why if self.state != "idle" else None, "score": score, "line": round(line, 2),
               "strength": round(strength, 2), "threats": len(threats),
               "routes": self.routes if self.state == "retreat" else {}}
        if self.state == "retreat" and self.hold_for:
            out["hold_for"] = dict(self.hold_for)
        return out, logs

    def winnable(self, threats, rec, here, strength, full):
        """wow commander 2026-12-13 msg_a9c2fea8663b (fight-if-winnable-never-abandon-chased:v1): the five here (all
        of the party's strength) and at most WINNABLE_MAX mobs fighting or coming, every one of them normal (no elite /
        rare / boss: BIG_RANKS; no NPC, no hostile guard) -> (True, why) else (False, why). Two: the level does not count
        (15:01 two normal spiders 9 levels above were "too strong" for 撤退 a, the party beats one alone in 10 s); three:
        each at most the top level here + WINNABLE_PACK_ABOVE (msg_5ff2e7236eac)."""
        if full <= 0 or strength < full - 1e-6:
            return False, "not all here"
        mobs = [m for m in threats if m["how"] in ("fighting", "coming")]
        if not mobs:
            return False, "no mobs"
        if len(mobs) > WINNABLE_MAX:
            return False, f"{len(mobs)} mobs"
        if len(mobs) > WINNABLE_PAIR:
            # msg_5ff2e7236eac: three only at most the party's top level + WINNABLE_PACK_ABOVE (two: any level)
            mem = rec.get("members") or {}
            lvs = [mem[n].get("level") for n in here if isinstance((mem.get(n) or {}).get("level"), (int, float))]
            top = max(lvs) if lvs else None
            if top is None or any(not isinstance(m.get("level"), (int, float)) or m["level"] > top + WINNABLE_PACK_ABOVE
                                  for m in mobs):
                return False, f"{len(mobs)} mobs, one above level {top} + {WINNABLE_PACK_ABOVE}"
        rec_mob = {str(x.get("id")): x for x in rec.get("mobs") or [] if isinstance(x, dict)}
        for m in mobs:
            x, seen = rec_mob.get(m["id"]), self.strong_seen.get(m["id"]) or {}
            rank = str(m["rank"] or seen.get("rank") or "normal").lower()
            if rank in BIG_RANKS:
                return False, f"{m['name']} {rank}"
            if (x or {}).get("kind") == "npc" or seen.get("npc") or (x is not None and hostile_guard(x)) or seen.get("guard"):
                return False, f"{m['name']} npc"
        return True, f"{len(mobs)} normal"

    def held_now(self, raw, name, ts, rec_ts):
        """(kind, aura) when member name's own status (at most HELD_FRESH_S old with the record's age) has a root or a
        stun debuff with time left (decide/trees/shared.py ROOT_AURAS / STUN_AURAS, by name), else None."""
        try:
            from decide.trees.shared import ROOT_AURAS, STUN_AURAS
        except Exception:  # noqa: BLE001  decide not importable: no hold is judged
            return None
        m = raw.get(name) or {}
        age, auras = m.get("status_age_s"), m.get("auras")
        if not _num(age) or not isinstance(auras, list):
            return None
        age_s = float(age) + (max(0.0, ts - float(rec_ts)) if _num(rec_ts) else 0.0)
        if age_s > HELD_FRESH_S:
            return None
        out = None
        for a in auras:
            if not isinstance(a, dict) or a.get("type") != "debuff":
                continue
            left = a.get("remaining_sec")
            if left is not None and (not _num(left) or float(left) - age_s <= 0):
                continue
            if a.get("name") in STUN_AURAS:
                return ("stun", a["name"])
            if a.get("name") in ROOT_AURAS:
                out = out or ("root", a["name"])
        return out

    def _never_abandon(self, ts, threats, rec, raw, members, counted, here, strength, full, logs):
        """Every round of a retreat, before 撤退 a (wow commander 2026-12-13 msg_a9c2fea8663b): -> (how, extra) that
        ends it, else (None, None).
          held   a member here rooted / stunned (held_now) and hit by a counted mob (within CHASE_YD): winnable, the
                 retreat ends now; else the others wait within HOLD_FOR_YD of him (self.hold_for, the guards' r_walk)
                 and it ends once he has been held HELD_MAX_S or his hp is below HELD_HP_PCT, too strong or not.
          chased_normal  winnable and the same mob has hit the same member CHASE_NORMAL_S while his hp drops
                 (hp_loss_per_s > 0, common/pipeline.py)."""
        ok, why = self.winnable(threats, rec, here, strength, full)
        hit = {n for n, _mid in counted}
        held = {}
        for n in here:
            h = self.held_now(raw, n, ts, rec.get("ts")) if n in hit else None
            if h:
                held[n] = h
                self.held_t.setdefault(n, ts)
            else:
                self.held_t.pop(n, None)
        if held:
            n = min(held, key=lambda k: (self.held_t[k], k))
            kind, aura = held[n]
            for_s = ts - self.held_t[n]
            hp = (members.get(n) or {}).get("hp_pct")
            low = _num(hp) and hp < HELD_HP_PCT
            mobs = [{"id": mid, "for_s": _r(ts - self.chase[(m, mid)]["first"]) if (m, mid) in self.chase else None}
                    for m, mid in counted if m == n]
            extra = {"member": n, "held": kind, "aura": aura, "held_s": _r(for_s), "hp_pct": hp, "winnable": ok,
                     "winnable_why": why, "mobs": mobs}
            if ok or for_s >= HELD_MAX_S or low:
                self.hold_for = None
                return "held", dict(extra, why="winnable" if ok else "held too long" if for_s >= HELD_MAX_S else "hp low")
            pos = (members.get(n) or {}).get("pos")
            if pos and (self.hold_for or {}).get("member") != n:
                logs.append({"retreat": "hold_for", "after_s": _r(ts - (self.since or ts)), **extra,
                             "pos": [round(v, 1) for v in pos if v is not None], "yd": HOLD_FOR_YD})
            self.hold_for = {"member": n, "pos": list(pos), "since": self.held_t[n], "aura": aura} if pos else None
            return None, None
        if self.hold_for:
            logs.append({"retreat": "hold_for_end", "after_s": _r(ts - (self.since or ts)),
                         "member": self.hold_for["member"], "why": "free or not hit"})
            self.hold_for = None
        if ok:
            chased = self._chased(ts, counted, here, CHASE_NORMAL_S)
            if chased:
                loss = (members.get(chased["member"]) or {}).get("hp_loss_per_s")
                if _num(loss) and loss > 0:
                    return "chased_normal", dict(chased, winnable_why=why, hp_loss_per_s=_r(loss))
        return None, None

    def _left(self, route, pos):
        """Route points left from the one nearest to pos."""
        if not route or not pos:
            return 0
        i = min(range(len(route)), key=lambda k: _d3(route[k], pos))
        return len(route) - i

    def _counted(self, here, on_att, members):
        """撤退 a's pairs this round (module docstring, "chased"): {(member here, mob id): (its attackers entry, yd)}
        for each mob in his attackers on the main's map within CHASE_YD of him (chase_yd; unknown: not counted)."""
        out = {}
        for n in here:
            me = (members.get(n) or {}).get("pos")
            for a in on_att.get(n) or []:
                yd = chase_yd(a, me)
                if yd is not None and yd <= CHASE_YD:
                    out[(n, str(a["id"]))] = (a, yd)
        return out

    def _chase_note(self, ts, counted):
        """Every round of a retreat (its start round too): each pair counted this round (_counted) keeps its first
        round, or starts again when its last counted round is more than CHASE_GAP_S ago (self.chase; a new retreat
        starts it empty)."""
        for k in counted:
            st = self.chase.get(k)
            if st is None or ts - st["last"] > CHASE_GAP_S:
                self.chase[k] = {"first": ts, "last": ts}
            else:
                st["last"] = ts

    def _held(self, ts, counted, here):
        """[(seconds, member, attackers entry, yd)] of the pairs counted this round: how long that mob has been on that
        member close by in this retreat (since its first round, self.chase), longest first (then the member's place in
        `here`, then the mob id)."""
        out = []
        place = {n: k for k, n in enumerate(here)}
        for (n, mid), (a, yd) in counted.items():
            st = self.chase.get((n, mid))
            if st is not None:
                out.append((ts - st["first"], place.get(n, len(place)), n, a, yd))
        out.sort(key=lambda x: (-x[0], x[1], str(x[3]["id"])))
        return [(s, n, a, yd) for s, _k, n, a, yd in out]

    def _chased(self, ts, counted, here, chase_s):
        """撤退 a (module docstring, "chased"): the member here whose same mob has hit him close by the longest, once
        that is chase_s or more -> {"member", "mobs": [{"id", "name", "for_s", "yd"}] (his mobs on him that long),
        "chase_s"}; else None."""
        held = [h for h in self._held(ts, counted, here) if h[0] >= chase_s]
        if not held:
            return None
        who = held[0][1]
        return {"member": who, "chase_s": chase_s,
                "mobs": [{"id": str(a["id"]), "name": a.get("name"), "for_s": round(s, 1), "yd": _r(yd)}
                         for s, n, a, yd in held if n == who]}

    def strong(self, threats, rec, party_level, normal, big, guards_all=False):
        """The mobs fighting the party on the main's map (threats "fighting") too strong for 撤退 a (too_strong: an NPC
        by the record's kind; a hostile NPC guard, hostile_guard, whatever its level with guards_all, longmove's
        danger_guards_all), strongest first (its threat weight, then its level): [{"id", "name", "level", "rank",
        "npc", "guard", "any_level" (a guard counted whatever its level), "over" (levels above the party), "line",
        "yd", "w"}]. A mob judged too strong earlier in this retreat (strong_seen) keeps what was seen of it when this
        round does not say (follow-up review item 1: only a status lists it now, without rank or kind): its rank, NPC
        and guard, and the highest level seen."""
        rec_mob = {str(x.get("id")): x for x in rec.get("mobs") or [] if isinstance(x, dict)}
        out = []
        for m in threats:
            if m["how"] != "fighting":
                continue
            x, seen = rec_mob.get(m["id"]), self.strong_seen.get(m["id"]) or {}
            rank = m["rank"] or seen.get("rank")
            npc = (x or {}).get("kind") == "npc" if x is not None else bool(seen.get("npc"))
            guard = hostile_guard(x) if x is not None else bool(seen.get("guard"))
            level = max((v for v in (m["level"], seen.get("level")) if _num(v)), default=m["level"])
            if too_strong(level, rank, npc, party_level, normal, big, guard, guards_all):
                out.append({"id": m["id"], "name": m["name"], "level": level, "rank": rank, "npc": npc,
                            "guard": guard, "any_level": bool(guard and guards_all),
                            "over": _r(level - party_level),
                            "line": danger_line(rank, npc or guard, normal, big), "yd": m["yd"], "w": m["w"]})
        out.sort(key=lambda s: (-s["w"], -s["level"], s["id"]))
        return out

    def _strong_round(self, ts, threats, rec, party_level, cfg):
        """Every round of a retreat (its start round too): the too strong mobs fighting the party now (strong) go into
        this retreat's memory (strong_seen); -> (the ones that withhold the chased end: those of this round and those
        too strong within CHASE_GAP_S before, each with "seen_s_ago", strongest first; normal; big; guards_all). One
        round without the strong mob in the fighting list (it just killed its target, whose attackers no longer count;
        a look that missed it) does not let 撤退 a end the retreat: the follow-up review item 1, the gap the pair
        counting tolerates too; once it is gone longer (shed, killed) the end comes CHASE_GAP_S later."""
        normal = cfg.get("retreat_danger_levels", DANGER_LEVELS)
        big = cfg.get("retreat_danger_levels_elite", DANGER_LEVELS_ELITE)
        guards_all = cfg.get("retreat_danger_guards_all", DANGER_GUARDS_ALL)
        now = self.strong(threats, rec, party_level, normal, big, guards_all)
        for s in now:
            old = self.strong_seen.get(s["id"]) or {}
            lv = max((v for v in (s["level"], old.get("level")) if _num(v)), default=s["level"])
            self.strong_seen[s["id"]] = {"t": ts, "rank": s["rank"] or old.get("rank"), "npc": s["npc"],
                                         "guard": s["guard"], "level": lv, "entry": dict(s)}
        ids = {s["id"] for s in now}
        held = [{**s, "seen_s_ago": 0.0} for s in now]
        held += [{**e["entry"], "seen_s_ago": round(ts - e["t"], 1)} for k, e in self.strong_seen.items()
                 if k not in ids and ts - e["t"] <= CHASE_GAP_S]
        held.sort(key=lambda s: (-s["w"], -s["level"], s["id"]))
        return held, normal, big, guards_all

    def _withheld(self, ts, chased, strong, party_level, normal, big, guards_all=False):
        """The chase_withheld line when it is due (the first of this retreat, WITHHELD_LOG_S after the last one, or
        another strongest chaser), else None. guards: the hostile guards among the too strong ones that count whatever
        their level (at most 5)."""
        w = self.withheld
        if w and ts - w["t"] < WITHHELD_LOG_S and w["id"] == strong[0]["id"]:
            return None
        self.withheld = {"t": ts, "id": strong[0]["id"]}
        return {"retreat": "chase_withheld", "after_s": round(ts - (self.since or ts), 1), "member": chased["member"],
                "mobs": chased["mobs"], "chase_s": chased["chase_s"], "strongest": strong[0],
                "too_strong": len(strong), "party_level": _r(party_level),
                "guards": [{k: s[k] for k in ("id", "name", "level", "yd")} for s in strong if s["any_level"]][:5],
                "danger_levels": {"normal": normal, "elite_rare_npc": big, "every_hostile_guard": bool(guards_all)}}

    def _end(self, ts, how, mpos, members, score, **extra):
        line = {"retreat": "end", "how": how, "after_s": round(ts - (self.since or ts), 1), "score": score,
                "main_moved_yd": _r(_d3(self.start_pos, mpos)) if self.start_pos and mpos else None,
                "hp": {n: i.get("hp_pct") for n, i in members.items() if isinstance(i, dict)},
                "dead": [n for n, i in members.items() if isinstance(i, dict) and i.get("state") in ("dead", "ghost")],
                **extra}
        self.routes = {}
        return line
