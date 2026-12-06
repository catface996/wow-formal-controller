"""Module 2 pipeline, one pass per collector record:

  1. basic indicators from the collected data           (indicators.compute)
  2. who is the main, from the basic indicators         (lead.lead_states / pick_main)
  3. record each member's trail in its map's queue      (trail.MapTrails.add)
  4. travelling, hold fire: one judgement for all five   (travel.Travel.step, user 2026-12-06)
  5. the whole party retreats along the way it came      (retreat.Retreat.step, user 2026-12-06)
  6. the processed data for each of the five guards     (for_guard)

The pipeline keeps what must outlive one record: when each member was last seen alive (stage 2), the current main
and since when, the members' queues, one per map (stage 3), the travel state (stage 4) and the retreat (stage 5). No
game calls, no files: runner.py feeds it and writes its output."""
import os

from collector.runner import utc
from . import indicators, lead, retreat, trail, travel

SCHEMA = 1


class Pipeline:
    def __init__(self, cfg):
        self.cfg = cfg
        self.last_alive = {}    # member -> ts of the last record that read it alive
        self.trails = {}        # member -> trail.Trail
        self.hp_seen = {}       # member -> [(ts, hp_pct)] of the last hp_rate_window_s seconds
        self.main, self.main_since = None, None
        self.travel = travel.Travel()
        self.retreat = retreat.Retreat()
        self.seq = 0

    def hp_loss(self, name, ts, pct):
        """Hp % lost per second over the last hp_rate_window_s seconds, drops only (a heal does not offset a hit):
        the sum of the drops between readings / the seconds those readings span. 0.0 with fewer than two readings,
        None while hp is unknown."""
        if pct is None:
            return None
        window = self.cfg["hp_rate_window_s"]
        seen = [(t, p) for t, p in self.hp_seen.get(name, []) if ts - t <= window and t < ts] + [(ts, pct)]
        self.hp_seen[name] = seen
        span = seen[-1][0] - seen[0][0]
        if span <= 0:
            return 0.0
        drops = sum(max(0.0, a[1] - b[1]) for a, b in zip(seen, seen[1:]))
        return round(drops / span, 1)

    def queue(self, name):
        """This member's queues, one per map (trail.MapTrails)."""
        c = self.cfg
        q = self.trails.get(name)
        if q is None:
            q = self.trails[name] = trail.MapTrails(c["trail_same_yd"], c["trail_max_points"], c["trail_jump_yd"],
                                                    c["trail_climb_yd"], c["trail_return_yd"])
        else:  # a config change applies to the existing queues
            q.settings(c["trail_same_yd"], c["trail_max_points"], c["trail_jump_yd"], c["trail_climb_yd"],
                       c["trail_return_yd"])
        return q

    def process(self, rec, now):
        """One collector record -> {"main_change": {...} or None, "travel_changes": [log lines of stage 4],
        "outputs": {member: data for its guard}}."""
        ts = float(rec.get("ts") or now)
        # 1. basic indicators (plus the hp loss rate, which needs the last few seconds)
        ind = indicators.compute(rec)
        for name, i in ind["members"].items():
            i["hp_loss_per_s"] = self.hp_loss(name, ts, i["hp_pct"])
        # 2. main
        for name, i in ind["members"].items():
            if i["state"] == "alive":
                self.last_alive[name] = ts
        states = lead.lead_states(ind["members"], self.cfg["lead_order"], self.last_alive, ts, self.cfg["main_hold_s"])
        main = lead.pick_main(states)
        change = None
        if main != self.main:
            why = next((f"{s['name']} {s['state']}" for s in states if s["name"] == self.main), None)
            change = {"main": main, "was": self.main, "why": why, "lead": states}
            self.main, self.main_since = main, ts
        # 3. trails (an out-and-back is dropped: only the way forward; trail.py, user 2026-12-06)
        cuts = []
        for name, i in ind["members"].items():
            q = self.queue(name)
            # only where it walked alive: not a corpse, not a ghost's run; and not while the server carries it (a
            # flight path, a ship / zeppelin / tram / elevator: those points are no walked ground, user 2026-12-04
            # "真实的点位是走过的")
            if i["state"] == "alive" and not i.get("flying") and not i.get("transport"):
                q.add(i["pos"], ts, i["map"])
                cut = q.take_cut()
                if cut:
                    cuts.append({"trail_cut": name, "map": cut["map"], "dropped": cut["dropped"],
                                 "back_to": [round(v, 1) for v in cut["back_to"] if v is not None],
                                 "at": [round(v, 1) for v in (i["pos"] or []) if v is not None],
                                 "left": len(q.queue())})
        # 4. travelling, hold fire (the main's walk before the fight, the attacked members' hp, the mobs on the party)
        trav, trav_changes = self.travel.step(ind, rec, main, ts, self.cfg)
        # 5. the retreat (the threat against the party's strength; each member's way back from its trail)
        ret, ret_lines = self.retreat.step(ind, rec, main, ts, self.cfg, self.trails)
        # 6. one output per guard
        self.seq += 1
        mi = ind["members"].get(main) if main else None
        base = {"schema": SCHEMA, "seq": self.seq, "time": utc(now), "ts": round(now, 3), "pid": os.getpid(),
                # the collector's round: its ts is when the reads were sent (the data's age), the guards check it too
                "source": {"seq": rec.get("seq"), "ts": rec.get("ts"), "time": rec.get("time"), "pid": rec.get("pid"),
                           "poll_s": rec.get("poll_s"), "failed": rec.get("failed") or []},
                "main": {"name": main, "id": mi["id"], "pos": mi["pos"], "since": self.main_since} if mi else None,
                "lead": states, "indicators": ind, "travel": trav, "retreat": ret,
                "trail_settings": {"same_yd": self.cfg["trail_same_yd"], "max_points": self.cfg["trail_max_points"],
                                   "jump_yd": self.cfg["trail_jump_yd"], "climb_yd": self.cfg["trail_climb_yd"],
                                   "return_yd": self.cfg["trail_return_yd"]},
                "collected": {"members": rec.get("members") or {}, "mobs": rec.get("mobs") or []}}
        outputs = {}
        for name, i in ind["members"].items():
            # its own queue and the others' on the map it is on (where it is read, else where it last walked)
            mine = self.trails[name]
            here = i.get("map") if i.get("map") is not None else mine.map
            others = {n: self.trails[n].queues[here].to_json()["points"] if here in self.trails[n].queues else []
                      for n in ind["members"] if n != name}
            outputs[name] = for_guard(name, base, mine.queue(here), others)
        return {"main_change": change, "travel_changes": trav_changes, "trail_cuts": cuts, "retreat_lines": ret_lines,
                "outputs": outputs}


def for_guard(name, base, queue, trails=None):
    """The data one guard reads: everything of this round, plus which member it is, that member's own trail on the
    map it is on, and the other members' trails on that map (party_trails: real points they walked,
    decide/trees/realspots.py)."""
    return {**base, "self": name, "trail": queue.to_json(),
            "party_trails": {n: pts for n, pts in (trails or {}).items() if n != name}}
