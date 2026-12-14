"""Module 2 pipeline, one pass per collector record:

  1. basic indicators from the collected data           (indicators.compute)
  2. who is the main, from the basic indicators         (lead.lead_states / pick_main)
  3. record each member's trail in its map's queue      (trail.MapTrails.add)
     3b. a member's own map flipping back and forth     (flips.MapFlips.step, Supervisor msg_1a21e54db47f D: a log
         line only, nothing stops)
  4. travelling, hold fire: one judgement for all five   (travel.Travel.step, user 2026-12-06)
  5. the whole party retreats along the way it came      (retreat.Retreat.step, user 2026-12-06)
  6. the processed data for each of the five guards     (for_guard)

The pipeline keeps what must outlive one record: when each member was last seen alive (stage 2), the current main
and since when, the members' queues, one per map (stage 3), the travel state (stage 4) and the retreat (stage 5). No
game calls, no files: runner.py feeds it and writes its output.

A stage that raises (Supervisor msg_9e5b77e04755, deciding for the user: "common 处理记录时，某一步出错只关掉那一步（赶路或
撤退），其余照样写文件，并把出错写进日志和事件，让我们能看到，不要因为一处出错让五个守护整轮停摆"). Before, any error reached
the runner and none of the five guard files was written that round: every guard saw a stale round and did nothing.
Now stages 3-5 are optional: one that raises is switched off for that round and the rest is written as usual:
  3 trail    member by member: that member's queues stay as they were (this round's point not recorded, the walked
             points kept: the guards' spots and the retreat's routes are made of them); the others record
  3b map_flip no map_flip line this round; it starts over (a new MapFlips: the changes it kept are dropped)
  4 travel   no hold this round (travel.off, state "error"); the stage starts over (a new Travel, as at the module's
             start: whatever a failed step left half done is dropped). A fight going on is then fought to its end, never
             held again, the rule after a release (no flip-flop); a walk is a walk again after its next two readings
  5 retreat  no retreat this round (retreat.off, state "error", no routes); it starts over (a new Retreat: the mobs'
             tracks, the retreat and its routes, the danger episode are dropped). While the danger is still there a new
             retreat can start from where the party stands, with a new since (the guards walk its new routes from the
             first point and stop an attack order once more); the dropped one gets no end / assess line. A retreat
             that had already ended ("done") stays done until the episode is over: no second retreat in one episode
Stages 1 and 2 the files cannot do without, so an error there still skips the round (the runner's round_error): every
guard's no-action gate and tree read the basic indicators (state, position, hp, attackers; a file without them would
make every guard "unreadable" and forget its memory after 6 s, while a skipped round is "stale" and keeps it), and
stages 4, 5 and the five trees go by the main (a guessed one would be logged as a main change). Each failure goes to
the log (common.jsonl, report()): {"stage_error": stage, ...} for the first round of a run of failures, then at most
one every REPEAT_S with the count, and {"stage_ok": stage, ...} on the first round it works again."""
import os

from collector.runner import utc, where
from . import flips, indicators, lead, retreat, trail, travel

SCHEMA = 1
STAGES = ("trail", "map_flip", "travel", "retreat")   # the optional stages, in the order they run
REPEAT_S = 60.0   # a stage failing round after round: its stage_error line again at most this often, with the count


def failure(e, **extra):
    """A stage's error for its log line: "Type: message" (as the runner's round_error) and the last frames."""
    return {"error": f"{type(e).__name__}: {str(e)[:200]}", "at": where(e), **extra}


class Pipeline:
    def __init__(self, cfg):
        self.cfg = cfg
        self.last_alive = {}    # member -> ts of the last record that read it alive
        self.trails = {}        # member -> trail.Trail
        self.hp_seen = {}       # member -> [(ts, hp_pct)] of the last hp_rate_window_s seconds
        self.main, self.main_since = None, None
        self.travel = travel.Travel()
        self.retreat = retreat.Retreat()
        self.flips = flips.MapFlips()
        self.seq = 0
        self.failing = {}       # optional stage -> its run of failed rounds: {"since", "count", "logged"}
        self.stage_lines = []   # the stage_error / stage_ok lines of the last round (report())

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
        "trail_cuts", "flip_lines" (stage 3b), "retreat_lines", "stage_lines": [stage_error / stage_ok lines],
        "outputs": {member: data for its
        guard}}. An error in stage 1 or 2 (or in writing the outputs) raises: that round has no outputs; the stage lines
        of a round that raises after stage 5 stay in self.stage_lines for the runner to log."""
        self.stage_lines = []
        ts = float(rec.get("ts") or now)
        failed = {}     # optional stage -> failure() of this round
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
            try:
                q = self.queue(name)
                # only where it walked alive: not a corpse, not a ghost's run; and not while the server carries it (a
                # flight path, a ship / zeppelin / tram / elevator: those points are no walked ground, user 2026-12-04
                # "真实的点位是走过的")
                if i["state"] == "alive" and not i.get("flying") and not i.get("transport"):
                    q.add(i["pos"], ts, i["map"], bool(i.get("swimming")))
                    cut = q.take_cut()
                    if cut:
                        cuts.append({"trail_cut": name, "map": cut["map"], "dropped": cut["dropped"],
                                     "back_to": [round(v, 1) for v in cut["back_to"] if v is not None],
                                     "at": [round(v, 1) for v in (i["pos"] or []) if v is not None],
                                     "left": len(q.queue())})
            except Exception as e:  # noqa: BLE001  its queues stay as they were; the others record (docstring)
                failed.setdefault("trail", failure(e, members={}))["members"][name] = failure(e)["error"]
        # 3b. a member's own map flipping back and forth: one line an episode, nothing else changes (flips.py);
        # raising: no line this round, and it starts over (module docstring)
        try:
            flip_lines = self.flips.step(ind, ts)
        except Exception as e:  # noqa: BLE001
            failed["map_flip"] = failure(e)
            self.flips = flips.MapFlips()
            flip_lines = []
        # 4. travelling, hold fire (the main's walk before the fight, the attacked members' hp, the mobs on the party);
        # raising: no hold this round, and it starts over (module docstring)
        was = self.travel.state
        try:
            trav, trav_changes = self.travel.step(ind, rec, main, ts, self.cfg)
        except Exception as e:  # noqa: BLE001
            failed["travel"] = failure(e, state=was)
            self.travel = travel.Travel()
            trav, trav_changes = travel.off(main, self.cfg, failed["travel"]["error"]), []
        # 5. the retreat (the threat against the party's strength; each member's way back from its trail); raising: no
        # retreat this round, and it starts over (module docstring)
        was = self.retreat.state
        try:
            ret, ret_lines = self.retreat.step(ind, rec, main, ts, self.cfg, self.trails)
        except Exception as e:  # noqa: BLE001
            failed["retreat"] = failure(e, state=was)
            self.retreat = retreat.Retreat()
            if was == "done":
                # this danger episode had its retreat: still no second one until the episode is over (README ⑤;
                # review-common-stage-errors-20261208 item 1: the new Retreat retreated again, stuck again)
                r = self.retreat
                r.state, r.sign_t, r.ep_start, r.retreated = "done", ts, ts, True
            ret, ret_lines = retreat.off(failed["retreat"]["error"]), []
        # the stage lines now: a round that breaks off below still logs them (runner.step)
        self.stage_lines = self.report(failed, now, ts, rec.get("seq"))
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
                "collected": {"members": rec.get("members") or {}, "mobs": rec.get("mobs") or [],
                              # wow commander msg_0e06f5859ea9: how long the collector has seen none of the party
                              # (collector/blind.py); None from a collector before it
                              "blind_s": rec.get("blind_s")}}
        outputs = {}
        none = trail.MapTrails()   # for a member whose queues were never made (stage 3 failed in its first round)
        for name, i in ind["members"].items():
            # its own queue and the others' on the map it is on (where it is read, else where it last walked)
            mine = self.trails.get(name, none)
            here = i.get("map") if i.get("map") is not None else mine.map
            others = {n: self.trails.get(n, none).queues[here].to_json()["points"]
                      if here in self.trails.get(n, none).queues else [] for n in ind["members"] if n != name}
            outputs[name] = for_guard(name, base, mine.queue(here), others)
        return {"main_change": change, "travel_changes": trav_changes, "trail_cuts": cuts, "retreat_lines": ret_lines,
                "flip_lines": flip_lines, "stage_lines": self.stage_lines, "outputs": outputs}

    def report(self, failed, now, ts, seq):
        """The optional stages' log lines of this round (failed: stage -> failure()): {"stage_error": stage, "error",
        "at", "state" (travel, retreat: the state it was in, dropped) or "members" (trail: {member: its error}; error
        and at are the first one's), "ts", "seq" (the collector record's), "count" (the rounds it failed in a row so
        far), "failing_s" (by the module's clock)} on the first failed round of a run, then at most one every REPEAT_S;
        {"stage_ok": stage, "count", "failing_s", "ts", "seq"} on the first round it works again. Called right after
        stage 5, before the outputs are put together: a round that breaks off there has run its stages, and its lines
        are logged with its round_error (runner.step)."""
        lines = []
        for stage in STAGES:
            run = self.failing.get(stage)
            if stage in failed:
                if run is None:
                    run = self.failing[stage] = {"since": now, "count": 0, "logged": None}
                run["count"] += 1
                if run["logged"] is None or now - run["logged"] >= REPEAT_S:
                    run["logged"] = now
                    lines.append({"stage_error": stage, **failed[stage], "ts": ts, "seq": seq, "count": run["count"],
                                  "failing_s": round(now - run["since"], 1)})
            elif run is not None:
                del self.failing[stage]
                lines.append({"stage_ok": stage, "count": run["count"], "failing_s": round(now - run["since"], 1),
                              "ts": ts, "seq": seq})
        return lines


def for_guard(name, base, queue, trails=None):
    """The data one guard reads: everything of this round, plus which member it is, that member's own trail on the
    map it is on, and the other members' trails on that map (party_trails: real points they walked,
    decide/trees/realspots.py)."""
    return {**base, "self": name, "trail": queue.to_json(),
            "party_trails": {n: pts for n, pts in (trails or {}).items() if n != name}}
