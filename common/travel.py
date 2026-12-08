"""Stage 4: travelling, hold fire (赶路不还手), one judgement for all five guards.

User 2026-12-06: "如果是在做任务，需要跑到目的地，但是经常会被怪物打断，是否可以设置受到攻击的血量上限的检查，比如50%，
只要没有低于50%且，且在运动中，就不发起攻击，这个是可以做统一判断的 ... 是计算完所有数据，交个5个守护进程时就可以做的判断",
then agreed to the refinements ("可以，按照这个来优化"):
  - "moving" is the agent's walk, not a guard's own step: the main was already walking (TRAVEL_START_YD_S or more)
    out of combat when the fight began, and still walks in that round (TRAVEL_KEEP_YD_S). Out of combat the tank,
    paladin and rogue guards never move and the healer / mage only follow the main, so the main's walk then comes
    from outside (an agent's move_to). A walk on a flight path or a transport does not count;
  - the main itself attacking one of the mobs on the party (its own target is one of them: the agent walked it to a
    quest mob or gave it an attack order) is a fight, never a hold (review-travel-hold-20261206 item 1);
  - any ATTACKED member below travel_hold_hp_pct (default 50 %), or with an unknown hp -> the whole party fights (only
    the low one stopping would leave him alone); a member who dies (or is unreadable > UNREAD_S) in the hold too;
  - travel_max_attackers (default 3) different mobs on the party, or an elite / rare elite / boss among them, or one
    nobody's look shows (its rank is unknown) -> fight now (classic Dazed lets chasers keep up: a train dragged to the
    destination is worse);
  - only what is on the main's map counts (Supervisor msg_7bcc777453c9: "赶路不还手也只按同一张地图算 ... 规则要统一"), by
    the retreat's rule (common/samemap.py): the mobs on the party, the attacked members (an attacker on another map
    whose target still names one does not make him attacked) and the fight itself (a member's fight on another map
    is no fight of this walk). An attacker seen only from beyond the record's range_yd (seen: true, not in the
    record's mobs) is on no known map and does not count either; one only a status lists (seen: false) is on the
    map of the member it attacks. The hold makes all five hold fire, so a living member in combat or attacked on
    another map (or with its map unknown) releases it: the main's walk sheds nothing there;
  - the main stands still longer than the stop time (TRAVEL_STOP_S, longer with a slow poll) -> arrived (or the
    agent stopped): fight;
  - once released, the party fights until that fight is over (no flip-flop between holding and fighting);
  - not in an instance (travel_hold_in_instances 0, the default; a main whose map is unknown counts as inside): the
    server's leash is off in dungeons (cmangos CombatManager::Update, "disabled in instances"), so running never
    sheds the mobs there, it only drags them into the next pack. In the open world a mob gives up once it has not hit
    anyone for its pursuit time (15 s by default, every hit either way starts it again) and its target is more than
    LeashRadius (30 yd by default) from where that last hit was (upstream cmangos-classic defaults; this server is a
    fork, not measured here).

The speed window follows the collector's poll period (2 s, at least two periods): a 3 s poll still gives a speed.

States: idle (no fight, the main stands) / travelling (no fight, the main walks) / hold (a fight that began while
travelling, every condition still holds: the guards do not fight back) / released (that fight, fought normally) /
fight (a fight that began otherwise: normal). A fight is over after CALM_S without a sign of one (on the main's map: a
member in combat, a mob on a member).

Pure apart from its own short memory (the main's positions of the last seconds, the state): no game calls, no files.
The pipeline hands the output to every guard (data/guards/<member>.json "travel") and logs the changes
(common.jsonl {"travel": "hold" / "release" / "end" / "fight", "main", ...}; a hold released in its first round is one
release line with held_s 0; "fight" is a fight that began while travelling and was not held, with its why)."""
import math

from . import samemap

TRAVEL_WINDOW_S = 2.0      # the main's speed: straight-line yards over the readings of the last 2 s (2 poll periods)
TRAVEL_START_YD_S = 3.0    # out of combat at this speed or more: travelling (a run is ~7 yd/s)
TRAVEL_KEEP_YD_S = 1.5     # in the hold: still moving (Dazed halves a run to ~3.5 yd/s); the round it starts too, on the
                           # last step alone (the 2 s window still shows 3.5 yd/s a second after a stop)
TRAVEL_STOP_S = 3.0        # standing longer than this: arrived / stopped (a short pause between two move_to is not)
UNREAD_S = 3.0             # a member of the hold unreadable this long: release (one busy round is no reason)
MAIN_UNKNOWN_S = 6.0       # the main's position unknown this long in the hold: release
CALM_S = 3.0               # no sign of a fight this long: it is over (as decide/trees/shared.py FIGHT_CALM_S)
JUMP_YD_S = 40.0           # faster than this between two readings: a teleport, not a walk
ELITE_RANKS = ("elite", "rare_elite", "boss")
CONTINENTS = (0, 1)        # Eastern Kingdoms, Kalimdor; every other map of 1.12 is an instance (dungeon, raid, BG)


def _dist2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _names(att):
    return sorted(str(n or k) for k, n in att.items())[:5]


def _poll(rec):
    p = rec.get("poll_s")
    return float(p) if isinstance(p, (int, float)) and not isinstance(p, bool) and p > 0 else 1.0


def off(main, cfg, error):
    """The output of a round whose judgement raised (common/pipeline.py, Supervisor msg_9e5b77e04755: "某一步出错只关掉
    那一步"): no hold, so the five guards fight as they would without this stage; state "error" and the error for
    whoever reads it (/api/party, longmove: not a hold)."""
    return {"hold": False, "state": "error", "since": None, "why": None, "main": main, "main_speed_yd_s": None,
            "attackers": None, "hp_pct": cfg.get("travel_hold_hp_pct"), "max_attackers": cfg.get("travel_max_attackers"),
            "error": error}


class Travel:
    def __init__(self):
        self.seen = []          # [(ts, pos, map)] of the main over the last speed window
        self.seen_of = None     # whose positions those are
        self.step_v = None      # the main's speed over its last step (the two most recent readings)
        self.state, self.since, self.why = "idle", None, None
        self.moving_t = None    # the last time the main walked (travelling: >= start speed; hold: >= keep speed)
        self.pos_t = None       # the last time the main's position was read
        self.fight_t = None     # the last time there was a sign of a fight
        self.fight_start = None
        self.held_s = None      # how long the hold of this fight lasted
        self.release_why = None
        self.crew = {}          # the hold's members: name -> when it was last read alive

    def speed(self, main, ts, pos, map_, window):
        """The main's speed in yd/s over the last `window` seconds; None without two readings or a position. A round
        without a position keeps the older readings (one failed read does not lose the walk)."""
        if main != self.seen_of:
            self.seen, self.seen_of = [], main
        self.step_v = None
        if not pos or len(pos) < 2 or pos[0] is None or pos[1] is None:
            return None
        if self.seen:
            t0, p0, m0 = self.seen[-1]
            if (m0 is not None and map_ is not None and m0 != map_) or \
                    (ts > t0 and _dist2(p0, pos) / (ts - t0) > JUMP_YD_S):
                self.seen = []   # another map, a teleport: a new path
        self.seen = [(t, p, m) for t, p, m in self.seen if ts - t <= window + 0.5 and t < ts]
        self.seen.append((ts, list(pos), map_))
        if len(self.seen) >= 2:
            tp, pp, _m = self.seen[-2]
            self.step_v = _dist2(pp, pos) / (ts - tp)
        t0, p0, _m = self.seen[0]
        if ts - t0 < 0.5:
            return None
        return _dist2(p0, pos) / (ts - t0)

    def _set(self, state, ts, why=None):
        self.state, self.since, self.why = state, ts, why

    def step(self, ind, rec, main, ts, cfg):
        """One round. ind: the basic indicators; rec: the collector record (attackers, mob ranks, the main's target);
        main: the main's name or None. -> (the output for the guards, [changes to log])."""
        members = ind.get("members") or {}
        raw = rec.get("members") or {}
        poll = _poll(rec)
        window, stop_s = max(TRAVEL_WINDOW_S, 2 * poll), max(TRAVEL_STOP_S, 2 * poll)
        mi = members.get(main) if main else None
        carried = bool(mi and (mi.get("flying") or mi.get("transport")))
        if carried:
            self.seen = []   # a flight path or a ship carries it: no walk of its own
        v = self.speed(main, ts, mi.get("pos"), mi.get("map"), window) if mi and not carried else None
        if mi and mi.get("pos"):
            self.pos_t = ts
        alive = [n for n, i in members.items() if isinstance(i, dict) and i.get("state") == "alive"]
        ranks = {str(x.get("id")): x.get("rank") for x in rec.get("mobs") or [] if isinstance(x, dict)}
        # only what is on the main's map counts, by the retreat's rule (common/samemap.py; Supervisor msg_7bcc777453c9:
        # "赶路不还手也只按同一张地图算 ... 规则要统一")
        on = samemap.members_on(members, main)
        on_att = samemap.attackers_on(rec, on)
        att = {}   # mob id -> name, every mob on a living member, on the main's map
        for n in alive:
            for a in on_att.get(n) or []:
                att.setdefault(str(a["id"]), a.get("name"))
        attacked = [n for n in alive if on_att.get(n)]     # by a mob on the main's map
        away = [n for n in alive if on is not None and n not in on]   # not on the main's map (or its map unknown)
        # a fight's sign, on the main's map (an attacked member's attackers are in att)
        if att or any(members[n].get("combat") for n in alive if n not in away):
            self.fight_t = ts
        in_fight = self.fight_t is not None and ts - self.fight_t < CALM_S
        hp_line, most = cfg["travel_hold_hp_pct"], cfg["travel_max_attackers"]
        main_tgt = str(((raw.get(main) or {}).get("target") or {}).get("id") or "") if main else ""
        changes = []
        if not in_fight:
            if self.state in ("hold", "released"):
                held = round((self.fight_t or ts) - self.since, 1) if self.state == "hold" else self.held_s
                changes.append({"travel": "end", "main": main, "how": "outran" if self.state == "hold" else "fought",
                                "fight_s": round((self.fight_t or ts) - (self.fight_start or ts), 1), "held_s": held,
                                **({"released": self.release_why} if self.state == "released" else {})})
            if v is not None and v >= TRAVEL_START_YD_S:
                self.moving_t = ts
            walking = mi is not None and self.moving_t is not None and ts - self.moving_t <= stop_s
            state = "travelling" if walking else "idle"
            if state != self.state:
                self._set(state, ts)
        else:
            started = None
            if self.state in ("idle", "travelling"):
                self.fight_start, self.held_s, self.release_why = ts, None, None
                inside = mi is not None and mi.get("map") not in CONTINENTS
                engaged = main_tgt and main_tgt in att
                if self.state != "travelling" or mi is None:
                    self._set("fight", ts)
                elif v is None or self.step_v is None or self.step_v < TRAVEL_KEEP_YD_S:
                    self._set("fight", ts, f"{main} had stopped ({self.step_v or 0:.1f} yd/s): fought")
                elif engaged:
                    self._set("fight", ts, f"{main} attacks {att[main_tgt] or main_tgt}: fought")
                elif inside and not cfg.get("travel_hold_in_instances"):
                    self._set("fight", ts, "travelling in an instance (or on an unknown map): no leash there, fought")
                else:
                    self._set("hold", ts, f"{main} attacked while travelling ({v:.1f} yd/s)")
                    self.crew = {n: ts for n in alive}
                    started = {"travel": "hold", "why": self.why, "main": main, "speed_yd_s": round(v, 1),
                               "attackers": len(att), "mobs": _names(att)}
                if self.state == "fight" and self.why:
                    # a fight that began on the way and was not held: one line with its why, for the analysis
                    changes.append({"travel": "fight", "why": self.why, "main": main,
                                    "step_yd_s": round(self.step_v, 1) if self.step_v is not None else None,
                                    "attackers": len(att), "mobs": _names(att)})
            if self.state == "hold":
                if v is not None and v >= TRAVEL_KEEP_YD_S:
                    self.moving_t = ts
                for n in list(self.crew):
                    if (members.get(n) or {}).get("state") == "alive":
                        self.crew[n] = ts
                gone = [f"{n} {members.get(n, {}).get('state', 'missing')}" for n, t in self.crew.items()
                        if (members.get(n) or {}).get("state") in ("dead", "ghost", "missing", None)
                        or ts - t > UNREAD_S]
                # the hold makes all five hold fire: never while one of them fights on another map, where the walk
                # sheds nothing (its mobs do not count here)
                elsewhere = [f"{n} fights on " + (f"map {members[n]['map']}" if members[n].get("map") is not None
                                                  else "map unknown")
                             for n in away if members[n].get("combat") or members[n].get("attacked")]
                unknown = [n for n in attacked if not isinstance(members[n].get("hp_pct"), (int, float))]
                low = [n for n in attacked if n not in unknown and members[n]["hp_pct"] < hp_line]
                elites = [f"{att[k] or k} ({ranks[k]})" for k in att if ranks.get(k) in ELITE_RANKS]
                unseen = [att[k] or k for k in att if k not in ranks]
                why = None
                if mi is None:
                    why = "no main"
                elif gone:
                    why = f"{', '.join(gone)}"
                elif elsewhere:
                    why = ", ".join(elsewhere)
                elif unknown:
                    why = f"{', '.join(unknown)} hp unknown"
                elif low:
                    why = f"{', '.join(low)} below {hp_line:g} %"
                elif len(att) >= most:
                    why = f"{len(att)} mobs on the party (fight at {most})"
                elif elites:
                    why = f"elite: {', '.join(elites[:3])}"
                elif unseen:
                    why = f"not seen, rank unknown: {', '.join(unseen[:3])}"
                elif main_tgt and main_tgt in att:
                    why = f"{main} attacks {att[main_tgt] or main_tgt}"
                elif ts - (self.pos_t or ts) > MAIN_UNKNOWN_S:
                    why = f"{main}'s position unknown {ts - self.pos_t:.0f} s"
                elif v is not None and ts - (self.moving_t if self.moving_t is not None else ts) > stop_s:
                    why = f"{main} stopped ({ts - self.moving_t:.0f} s without walking)"
                if why:
                    self.held_s = round(ts - self.since, 1)
                    self.release_why = why
                    line = {"travel": "release", "why": why, "main": main, "held_s": self.held_s,
                            "attackers": len(att), "mobs": _names(att),
                            "low": {n: members[n].get("hp_pct") for n in low}}
                    if started:
                        line["hold_why"] = started["why"]   # held for no round: one line, not hold + release
                        started = None
                    self._set("released", ts, why)
                    changes.append(line)
            if started:
                changes.insert(0, started)
        out = {"hold": self.state == "hold", "state": self.state, "since": self.since, "why": self.why,
               "main": main, "main_speed_yd_s": round(v, 1) if v is not None else None, "attackers": len(att),
               "hp_pct": hp_line, "max_attackers": most}
        return out, changes
