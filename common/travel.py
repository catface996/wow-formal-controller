"""Stage 5: travelling, hold fire (赶路不还手), one judgement for all five guards.

User 2026-12-06: "如果是在做任务，需要跑到目的地，但是经常会被怪物打断，是否可以设置受到攻击的血量上限的检查，比如50%，
只要没有低于50%且，且在运动中，就不发起攻击，这个是可以做统一判断的 ... 是计算完所有数据，交个5个守护进程时就可以做的判断",
then agreed to the refinements ("可以，按照这个来优化"):
  - "moving" is the agent's walk, not a guard's own step: the main was already walking (TRAVEL_START_YD_S or more)
    out of combat when the fight began. Out of combat the tank, paladin and rogue guards never move and the healer /
    mage only follow the main, so the main's walk then comes from outside (an agent's move_to);
  - any ATTACKED member below travel_hold_hp_pct (default 50 %) -> the whole party fights (only the low one stopping
    would leave him alone);
  - travel_max_attackers (default 3) different mobs on the party, or an elite / rare elite / boss among them -> fight
    now (classic Dazed lets chasers keep up: a train dragged to the destination is worse);
  - the main stands still longer than TRAVEL_STOP_S -> arrived (or the agent stopped): fight;
  - once released, the party fights until that fight is over (no flip-flop between holding and fighting);
  - not in an instance (travel_hold_in_instances 0, the default): the server's leash is off in dungeons (cmangos
    CombatManager::Update, "disabled in instances"), so running never sheds the mobs there, it only drags them into
    the next pack. In the open world a mob gives up once it has not hit anyone for its pursuit time (15 s by default,
    every hit either way starts it again) and its target is more than LeashRadius (30 yd by default) from where that
    last hit was (upstream cmangos-classic defaults; this server is a fork, not measured here).

States: idle (no fight, the main stands) / travelling (no fight, the main walks) / hold (a fight that began while
travelling, every condition still holds: the guards do not fight back) / released (that fight, fought normally) /
fight (a fight that began while the main stood: normal). A fight is over after CALM_S without a sign of one (a
member in combat or attacked, a mob on a member).

Pure apart from its own short memory (the main's positions of the last seconds, the state): no game calls, no files.
The pipeline hands the output to every guard (data/guards/<member>.json "travel") and logs the changes
(common.jsonl {"travel": "hold" / "release" / "end", ...})."""
import math

TRAVEL_WINDOW_S = 2.0      # the main's speed: straight-line yards over the readings of the last 2 s
TRAVEL_START_YD_S = 3.0    # out of combat at this speed or more: travelling (a run is ~7 yd/s)
TRAVEL_KEEP_YD_S = 1.5     # in the hold: still moving at this speed (Dazed halves a run to ~3.5 yd/s)
TRAVEL_STOP_S = 3.0        # standing longer than this: arrived / stopped (a short pause between two move_to is not)
CALM_S = 3.0               # no sign of a fight this long: it is over (as decide/trees/shared.py FIGHT_CALM_S)
JUMP_YD_S = 40.0           # faster than this between two readings: a teleport, not a walk
ELITE_RANKS = ("elite", "rare_elite", "boss")
CONTINENTS = (0, 1)        # Eastern Kingdoms, Kalimdor; every other map of 1.12 is an instance (dungeon, raid, BG)


def _dist2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _names(att):
    return sorted(str(n or k) for k, n in att.items())[:5]


class Travel:
    def __init__(self):
        self.seen = []          # [(ts, pos, map)] of the main over the last TRAVEL_WINDOW_S seconds
        self.seen_of = None     # whose positions those are
        self.state, self.since, self.why = "idle", None, None
        self.moving_t = None    # the last time the main walked (travelling: >= start speed; hold: >= keep speed)
        self.fight_t = None     # the last time there was a sign of a fight
        self.fight_start = None
        self.held_s = None      # how long the hold of this fight lasted

    def speed(self, main, ts, pos, map_):
        """The main's speed in yd/s over the last TRAVEL_WINDOW_S seconds; None with one reading or no position."""
        if main != self.seen_of:
            self.seen, self.seen_of = [], main
        if not pos or len(pos) < 2 or pos[0] is None or pos[1] is None:
            self.seen = []
            return None
        if self.seen:
            t0, p0, m0 = self.seen[-1]
            if (m0 is not None and map_ is not None and m0 != map_) or \
                    (ts > t0 and _dist2(p0, pos) / (ts - t0) > JUMP_YD_S):
                self.seen = []   # another map, a teleport: a new path
        self.seen = [(t, p, m) for t, p, m in self.seen if ts - t <= TRAVEL_WINDOW_S + 0.5 and t < ts]
        self.seen.append((ts, list(pos), map_))
        t0, p0, _m = self.seen[0]
        if ts - t0 < 0.5:
            return None
        return _dist2(p0, pos) / (ts - t0)

    def _set(self, state, ts, why=None):
        self.state, self.since, self.why = state, ts, why

    def step(self, ind, rec, main, ts, cfg):
        """One round. ind: the basic indicators; rec: the collector record (attackers, mob ranks); main: the main's
        name or None. -> (the output for the guards, [changes to log])."""
        members = ind.get("members") or {}
        raw = rec.get("members") or {}
        mi = members.get(main) if main else None
        v = self.speed(main, ts, mi.get("pos"), mi.get("map")) if mi else None
        alive = [n for n, i in members.items() if isinstance(i, dict) and i.get("state") == "alive"]
        ranks = {str(x.get("id")): x.get("rank") for x in rec.get("mobs") or [] if isinstance(x, dict)}
        att = {}   # mob id -> name, every mob on a living member (its look target is him, or his status lists it)
        for n in alive:
            for a in (raw.get(n) or {}).get("attackers") or []:
                if isinstance(a, dict) and a.get("id") is not None:
                    att.setdefault(str(a["id"]), a.get("name"))
        attacked = [n for n in alive if members[n].get("attacked")]
        if att or any(members[n].get("combat") or members[n].get("attacked") for n in alive):
            self.fight_t = ts
        in_fight = self.fight_t is not None and ts - self.fight_t < CALM_S
        hp_line, most = cfg["travel_hold_hp_pct"], cfg["travel_max_attackers"]
        changes = []
        if not in_fight:
            if self.state in ("hold", "released"):
                held = round(ts - self.since, 1) if self.state == "hold" else self.held_s
                changes.append({"travel": "end", "how": "outran" if self.state == "hold" else "fought",
                                "fight_s": round(ts - (self.fight_start or ts), 1), "held_s": held})
            if v is not None and v >= TRAVEL_START_YD_S:
                self.moving_t = ts
            walking = mi is not None and self.moving_t is not None and ts - self.moving_t <= TRAVEL_STOP_S
            state = "travelling" if walking else "idle"
            if state != self.state:
                self._set(state, ts)
        else:
            if self.state in ("idle", "travelling"):
                self.fight_start, self.held_s = ts, None
                inside = mi is not None and mi.get("map") is not None and mi.get("map") not in CONTINENTS
                if self.state == "travelling" and mi is not None and ts - (self.moving_t or -1e9) <= TRAVEL_STOP_S \
                        and (not inside or cfg.get("travel_hold_in_instances")):
                    self._set("hold", ts, f"{main} attacked while travelling ({v or 0:.1f} yd/s)")
                    changes.append({"travel": "hold", "why": self.why, "main": main,
                                    "speed_yd_s": round(v or 0, 1), "attackers": len(att), "mobs": _names(att)})
                else:
                    self._set("fight", ts, "travelling in an instance: no leash there, fought"
                              if self.state == "travelling" and inside else None)
            if self.state == "hold":
                if v is not None and v >= TRAVEL_KEEP_YD_S:
                    self.moving_t = ts
                low = [n for n in attacked if isinstance(members[n].get("hp_pct"), (int, float))
                       and members[n]["hp_pct"] < hp_line]
                elites = [f"{att[k] or k} ({ranks[k]})" for k in att if ranks.get(k) in ELITE_RANKS]
                why = None
                if mi is None:
                    why = "no main"
                elif low:
                    why = f"{', '.join(low)} below {hp_line:g} %"
                elif len(att) >= most:
                    why = f"{len(att)} mobs on the party (fight at {most})"
                elif elites:
                    why = f"elite: {', '.join(elites[:3])}"
                elif ts - (self.moving_t if self.moving_t is not None else ts) > TRAVEL_STOP_S:
                    why = f"{main} stopped ({ts - self.moving_t:.0f} s without walking)"
                if why:
                    self.held_s = round(ts - self.since, 1)
                    self._set("released", ts, why)
                    changes.append({"travel": "release", "why": why, "held_s": self.held_s, "attackers": len(att),
                                    "mobs": _names(att), "low": {n: members[n].get("hp_pct") for n in low}})
        out = {"hold": self.state == "hold", "state": self.state, "since": self.since, "why": self.why,
               "main": main, "main_speed_yd_s": round(v, 1) if v is not None else None, "attackers": len(att),
               "hp_pct": hp_line, "max_attackers": most}
        return out, changes
