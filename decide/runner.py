"""One guard daemon per character: on every new file module 2 writes for it (data/guards/<member>.json) it runs
that character's decision tree once and carries out the action chosen (execute.py: the guard process itself
calls the game, user 2026-12-04); when the role allows it, the tree runs once more on the same data and a second
action goes out in the same round if the two fit together (decide/pairing.py, user 2026-12-06). The decision and its
result go to data/decisions/<member>.json.

Every round first goes through the no-action gate (decide/gate.py, user 2026-12-06: one chain of responsibility,
judged first, the first case that holds ends the judging): stale data, an old script running, dead / ghost,
unreadable, flying, aboard a transport, no position. A stop means: the tree is not run, nothing is sent to the game,
and the decision is no action, by "observe" (a stale round is skipped without a record). Guard-wide rule (user
2026-12-03): a character that is not alive or not readable only watches. What the tree remembers:
  - dead / ghost: forgotten at once (timers, follow, its marks are withdrawn): after a death the tree starts fresh;
  - unreadable (one failed look, loading): kept, marks are not rewritten (they expire by themselves). Only when it
    stays unreadable for UNREADABLE_FORGET_S (6 s) is it forgotten like a death (infra review item 2, trees review
    item 2: one timed-out look must not wake a sheep or restart the fight clock);
  - paused_legacy: an old teamfight script runs (a pid file or the team lock of collector/config.json exclusive_with
    has a live holder, checked every LEGACY_CHECK_S): watch only, memory kept (user rule: the old scripts never run
    beside the new guards).
  - flying (on a flight path) and transport (aboard a ship, zeppelin, tram or elevator): the server carries the
    character and refuses moves; watch only, memory kept. Nothing else pauses a guard: a crowd-controlled character
    still decides, and so does one a person or an agent plays (user 2026-12-04: the guards fill in, never yield).
Data older than snapshot.is_stale allows is not acted on: the guard file's own ts and the collector round it came
from (source.ts, the time the collector sent its reads) are both checked.
A guard in dry run writes its marks to data/marks-dry, which the live guards do not read (decide/marks.py); its water
hand-off file goes to data/trade-dry the same way (decide/trade.py: every guard reads every data/trade/<member>.json
each pass, ctx.trades, and writes its own when the tree's memory["trade"] changed, before the action goes out).
When the guard exits while its character follows somebody (server-side follow), it sends one stop_follow; while it
takes part in a water hand-off, one trade_cancel (only that partner's trade) and its trade file says null.
The guard calls the game only to act, plus its spellbook and, after its own accepted casts, its character's `events`
(decide/castwatch.py, Supervisor msg_93b5c09eaa35 / msg_061f33073075: once in the next round, once more in the middle of a
cast bar of 1.5 s or more; never in a dry run or a round the gate stops; the guard is the queue's only reader; one read
that only clears the queue at its start and when a stop of the gate of more than 3 s ends, msg_5cce61623b71 /
msg_b58c6bbc6e8c; no read for a while after a failed one): a cast the server reports failed ("cast failed: <spell>
(<reason>)") gives its waits back, in the executor here and in the tree's prepare (ctx.cast_failed). It never reads
look / status itself.

Log: logs/decide_<member>.jsonl: start / stop, every action chosen with its result, observe on / off (the end with
the last kind's after_s, the whole stop's pause_s and whether it drains events; and forgetting after a long
unreadable spell), rule errors, round errors (rate-limited, with the last three frames), a marks file
that cannot be read (once), new spells found in the spellbook, the stop_follow at exit, a summary a minute (passes,
actions, failures, decide and execute time, latency from the collector's reads to the decision; mcp_conn: the MCP
requests this guard sent and the new connections it opened, by why, collector/mcp.py keep-alive), the positioning
lines ({"spot": ...}, decide/trees/spotlog.py) and the under-water breath lines ({"breath": ...}, decide/trees/
breath.py: 提示 / 重要 / 警告, surfacing, breathing again; "aboard": a gate stop's note, its bar draining aboard a
transport, once an episode, gate_note, small-3 item 3) and the water hand-off lines ({"trade": ...},
decide/trees/handoff.py and mage.py; a trade file that cannot be read: {"trade": "file_error"} once), and the events
reads' lines ({"cast_failed": ...} a matched failure with what it cancelled, or an ignored one; {"events": "drained"} a
clearing read that took lines; {"events": "read_error"} with its back-off; their counts in the summary's "events",
decide/castwatch.py), and the cast bar lines ({"cast_bar": "pushed" / "ended" / "unseen" / "cut" / "dropped" / "adopted"}: its
own bar's wait follows the server's bar as the teammates' looks show it, decide/trees/shared.py follow_cast_bar; "dropped":
the retreat's walk cut it, shared.drop_cast_bar; "adopted": 撤退 b keeps it, healer.b_adopt), and the no-target watch
({"no_target": {...}}: the character in a fight, its tree with nothing to hit for 5 s, at most one line in 10 s;
decide/notarget.py, Supervisor msg_a988fd77cfd8 F2; a log line only, it changes no action)."""
import copy
import json
import os
import time
from pathlib import Path

from collector import logfile, mcp, snapshot
from collector.runner import ParentWatch, others_running, stopping, utc, where
from common.runner import guard_file
from . import castwatch
from . import gate
from . import marks as marks_mod
from . import notarget
from . import trade as trade_mod
from . import pairing
from . import settings
from . import skills as skills_mod
from .context import Context
from .tree import decide
from .trees import shared as shared_trees

DECISIONS_DIR = snapshot.ROOT / "data" / "decisions"
LOGS = snapshot.ROOT / "logs"
SCHEMA = 1
CHECK_S = 0.02     # how often the guard file is checked for a new round (a stat call)
BLIND_S = 3.0      # msg_0e06f5859ea9: a round with the whole party unseen longer than this counts as blind
SUMMARY_S = 60.0
UNREADABLE_FORGET_S = gate.UNREADABLE_FORGET_S   # unreadable this long without a break: forgotten as after a death
LEGACY_CHECK_S = 3.0           # how often the old teamfight pid / lock files are looked at
PAUSED_LEGACY = "paused_legacy"
# on a flight path / aboard a transport: the server refuses every move, follow and cast; the gate (decide/gate.py)
# stops those rounds and the memory is kept
FLYING_PROBE_S = gate.FLYING_PROBE_S


def decision_file(name, out_dir=DECISIONS_DIR):
    return Path(out_dir) / f"{name}.json"


class Guard:
    def __init__(self, name, tree, executor=None, in_path=None, out_path=None, log_dir=LOGS, clock=time.time,
                 sleep=time.sleep, out=print, skills=None, skills_error=None, marks_dir=None, legacy_files=None,
                 cast_time=None, trade_dir=None):
        self.name, self.tree = name, tree
        # (ctx, spellbook entry) -> cast seconds: which spells have a cast bar, for the second action of a round
        # (decide/pairing.py). The tree's own table (decide/trees CAST_TIME), else the skill file's cast_s
        self.cast_time = cast_time or (lambda c, e: shared_trees.rank_table(c, e, "cast_s") or 0.0)
        self.skills, self.skills_error = skills or {}, skills_error   # decide/skills/<name>.json
        self.executor = executor  # None: decide only (tests); else it carries out the chosen action
        self.dry_run = bool(getattr(executor, "dry_run", False))
        # data/marks (decide/marks.py); a guard reading a file of its own (tests) keeps its marks next to it. A dry
        # run writes to <dir>-dry and reads both: the live guards never see what a dry run only decided.
        live = (Path(marks_dir) if marks_dir is not None
                else (marks_mod.MARKS_DIR if in_path is None else Path(in_path).parent / "marks"))
        self.marks_dir = marks_mod.dry_dir_for(live) if self.dry_run else live   # where this guard writes
        self.marks_read = [live, self.marks_dir] if self.dry_run else [live]
        self.marks_written = None
        self.marks_problems = {}  # marks file -> why it cannot be read (logged when it first goes bad)
        # the water hand-off files (decide/trade.py), kept like the marks: data/trade, a dry run writes <dir>-dry
        tlive = (Path(trade_dir) if trade_dir is not None
                 else (trade_mod.TRADE_DIR if in_path is None else Path(in_path).parent / "trade"))
        self.trade_dir = trade_mod.dry_dir_for(tlive) if self.dry_run else tlive
        self.trade_read = [tlive, self.trade_dir] if self.dry_run else [tlive]
        self.trade_written = ()   # never a real part: the first publish writes (null clears a file left by a crash)
        self.trade_problems = {}
        self.in_path = Path(in_path) if in_path else guard_file(name)
        self.out_path = Path(out_path) if out_path else decision_file(name)
        self.log_dir = Path(log_dir)
        self.log_path = self.log_dir / f"decide_{name}.jsonl"
        self.pid_file = self.log_dir / f"decide_{name}.pid"
        self.stop_file = self.log_dir / f"decide_{name}.stop"
        self.clock, self.sleep, self.out = clock, sleep, out
        self.memory = {}         # the tree's own memory between passes
        self.last = None         # the previous action sent and its result: {"action", "result", "t"}
        self.seq = 0
        self.last_src = None
        self._key = None
        self.observing = None    # what it only watches for (dead, ghost, unreadable, paused_legacy), else None
        self.observe_since = None   # since when it watches for that (a new kind starts it again)
        self.pause_since = None  # the first stopped round of this stop, whatever kinds it went through
        self.forgot = False      # this observe spell already forgot the tree's memory
        self.noted = None        # the gate stop's note logged in this episode (gate_note), else None
        self.legacy_files = list(legacy_files or [])   # collector/config.json exclusive_with ([]: not checked)
        self.legacy_check_s = LEGACY_CHECK_S
        self._legacy_t = None
        self._legacy = None      # [{"file", "pid"}] of the old scripts found running at the last check
        self.held = None         # the node that decided "no action" last, logged when it changes
        self.error_count = 0
        self.round_errors = 0
        self.stats = self._new_stats()
        self.conn_mark = mcp.conn_counts()   # the MCP connection counts at the last summary (collector/mcp.py)
        self.parent = ParentWatch()   # __main__ sets the app's pid (--parent-pid)
        # its own accepted casts: when to read events, which reported failure is whose (decide/castwatch.py)
        self.watch = castwatch.CastWatch(self.log, clock)
        # in a fight with nothing to hit for 5 s: one log line (decide/notarget.py, Supervisor msg_a988fd77cfd8 F2)
        self.notarget = notarget.Watch(name)

    def log(self, rec):
        try:   # archived at a day change or past 20 MB, archives kept 30 days (collector/logfile.py)
            logfile.append(self.log_path, json.dumps({"t": utc(), **rec}, ensure_ascii=False, default=str))
        except OSError:
            pass

    @staticmethod
    def _new_stats():
        return {"t0": time.time(), "passes": 0, "actions": 0, "failed": 0, "observe": 0, "stale": 0, "ms": [],
                "latency": [], "exec_ms": [], "second": 0, "second_skip": {}, "blind": 0, "blind_max_s": 0.0}

    def new_info(self):
        """Module 2's file for this character when a new round is there, else None. Whether it is fresh enough to
        act on is the gate's first check (decide/gate.py stale)."""
        try:
            st = self.in_path.stat()
        except OSError:
            return None
        key = (st.st_mtime_ns, st.st_size)
        if key == self._key:
            return None
        info = snapshot.read(self.in_path)
        if not isinstance(info, dict) or info.get("self") != self.name or "indicators" not in info:
            return None  # caught mid-replace: read again on the next check
        self._key = key
        src = (info.get("pid"), info.get("seq"))
        if src == self.last_src:
            return None
        self.last_src = src
        return info

    # ---- only watching -------------------------------------------------------------------------------------------
    def legacy_running(self, now):
        """[{"file", "pid"}] while an old teamfight script runs (a pid / lock file of exclusive_with with a live
        holder), else None. The files are looked at every legacy_check_s seconds."""
        if not self.legacy_files:
            return None
        if self._legacy_t is None or now - self._legacy_t >= self.legacy_check_s or now < self._legacy_t:
            self._legacy_t = now
            found = others_running(self.legacy_files)
            self._legacy = [{"file": p, "pid": pid} for p, pid in found] or None
        return self._legacy

    def observe(self, stop, now):
        """A pass the gate stopped: log a new stop once; the tree's memory as the stop says (decide/gate.py): "now"
        forgotten at once (dead / ghost), "after" once the stop lasted UNREADABLE_FORGET_S (unreadable), "keep"
        never (an old script, flying, aboard, no position)."""
        if stop.why != self.observing:
            self.log({"observe": stop.why, **stop.extra})
            if self.observing is None:
                self.pause_since = now
            self.observing, self.observe_since, self.forgot = stop.why, now, False
        if self.forgot or stop.memory == "keep":
            return
        if stop.memory == "now" or now - self.observe_since >= UNREADABLE_FORGET_S:
            had = self.forget(now)
            self.forgot = True
            if stop.memory != "now" and had:
                self.log({"observe": stop.why, "forgot": True, "after_s": round(now - self.observe_since, 1),
                          "text": f"连续 {round(now - self.observe_since)} 秒读不到，清空决策树记忆和标记"})

    def gate_note(self, stop, info):
        """A gate stop's note (decide/gate.py Stop.note; small-3 item 3: the transport stop's breath draining aboard):
        written once an episode, keyed by the stop and the note's kind; a round of the same stop without it, another
        stop or a round the tree runs (stop None) ends the episode. It never changes what is done (nothing)."""
        note = stop.note if stop is not None else None
        key = (stop.why, next(iter(note.items()))) if note else None
        if key is not None and key != self.noted:
            self.log({**note, "src": (info.get("source") or {}).get("seq"),
                      **({"dry_run": True} if self.dry_run else {})})
        self.noted = key

    def forget(self, now):
        """The tree starts fresh: memory, the last action and this guard's marks. -> True when there was anything."""
        had = any(v for k, v in self.memory.items()) or self.last is not None
        self.memory.clear()
        self.last = None
        self.watch.drop()         # no more events reads for a cast of before
        self.publish_marks(now)
        self.publish_trade(now)   # a hand-off this guard ran is over: its file says so (null)
        return had

    def following(self):
        """True when the character follows somebody on the server's side, as far as this guard knows: the tree's
        memory["follow"], or a follow accepted on the last pass that the tree has not learnt yet."""
        a = (self.last or {}).get("action") or {}
        r = (self.last or {}).get("result") or {}
        if r.get("ok") and a.get("do") == "follow":
            return True
        if r.get("ok") and a.get("do") in ("stop_follow", "move"):
            return False
        return bool(self.memory.get("follow"))

    def end_follow(self):
        """At exit: one stop_follow (short timeout) when the character follows; a failure is only logged. Not in a
        dry run, and not while an old script has the character (it may be the one following)."""
        ex = self.executor
        if ex is None or self.dry_run or not self.following():
            return None
        if self.observing == PAUSED_LEGACY:
            self.log({"follow": "kept", "why": "旧 teamfight 脚本在运行，退出时不发 stop_follow"})
            return None
        try:
            res = ex.stop_follow_now()
        except Exception as e:  # noqa: BLE001  exiting anyway
            res = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}
        self.log({"follow": "stop", "why": "guard_stopped", "result": res})
        return res

    # ---- one pass ----------------------------------------------------------------------------------------------
    def step(self, info):
        """One decision pass -> the decision record (also written to the decision file); None for a stale round."""
        now0 = self.clock()
        # the no-action gate first (decide/gate.py): the first case that holds ends the judging and the round
        stop = gate.first_stop(self, info, now0)
        # wow commander msg_0e06f5859ea9: a round in which the collector had seen none of the party for more than
        # BLIND_S (the record is fresh, only every member unread: not "stale") counts in the minute's "blind"
        b = (info.get("collected") or {}).get("blind_s")
        if isinstance(b, (int, float)) and not isinstance(b, bool) and b > BLIND_S:
            self.stats["blind"] += 1
            self.stats["blind_max_s"] = max(self.stats["blind_max_s"], float(b))
        if stop is not None and stop.why == "stale":
            self.stats["stale"] += 1
            return None
        state = (info["indicators"]["members"].get(self.name) or {}).get("state", "unreadable")
        watch = stop.why if stop is not None else None
        spot_lines = []
        clean = None
        ctx = None
        if stop is not None:
            res = {"action": None, "by": "observe", "errors": [], "ms": 0.0}
            self.observe(stop, now0)
            self.gate_note(stop, info)
        else:
            self.gate_note(None, info)
            if self.observing is not None:
                # this round's events read clears the lines of a stop that lasted more than castwatch.STOP_DRAIN_MIN_S
                paused = now0 - self.pause_since
                drain = self.watch.stop_ended(paused)
                self.log({"observe": "end", "was": self.observing, "after_s": round(now0 - self.observe_since, 1),
                          "pause_s": round(paused, 1), "drain": drain})
            self.observing = None
            ex = self.executor
            if ex is not None:
                ex.load_spellbook()  # no call once it is read; retried while empty, re-read every 10 min
                if getattr(ex, "book_news", None):
                    self.log({"spellbook": "updated", "new": ex.book_news, "spells": len(ex.spells)})
                    ex.book_news = []
                see = getattr(ex, "see_mobs", None)
                if see is not None:   # the type-restricted spells' "invalid target" learning (decide/execute.py)
                    see((info.get("collected") or {}).get("mobs") or [])
            # did its last accepted cast fail after all? one events read when one is due (decide/castwatch.py): a
            # failure found gives the executor's marks back now, the tree's waits in its prepare (ctx.cast_failed)
            try:
                failed = self.watch.check(ex, now0) if ex is not None and not self.dry_run else None
            except Exception as e:  # noqa: BLE001  the round goes on as without the read
                failed = None
                self.log({"events": "read_error", "error": f"{type(e).__name__}: {str(e)[:160]}", "at": where(e)})
            problems = {}
            # the second pass of this round (decide/pairing.py) needs the data as it came: the first pass edits it
            # (shared.drop_dead takes the dead mobs out of info)
            clean = copy.deepcopy(info) if ex is not None and pairing.enabled(settings.of(self.name)) else None
            tproblems = {}
            ctx = Context(info, self.memory, ex, last=self.last, now=now0,
                          settings=settings.of(self.name), skills=self.skills,
                          marks=marks_mod.read_all(now0, self.marks_read, problems),
                          trades=trade_mod.read_all(self.trade_read, tproblems), peer=self.peer, cast_failed=failed)
            self.note_marks_problems(problems)
            self.note_trade_problems(tproblems)
            res = decide(self.tree, ctx)
            drain = getattr(self, "aboard_drain", None)
            if drain and res.get("action") and not str(res.get("by") or "").startswith(
                    (f"{self.name}/A_breath", f"{self.name}/self_save")):
                # aboard, its bar draining (gate.transport): only surfacing may act there, nothing else moves it
                self.log({"aboard_drain": "held", "by": res.get("by"), "do": (res.get("action") or {}).get("do"),
                          "left_s": drain.get("left_s")})
                res = dict(res, action=None, by=f"{self.name}/aboard_drain")
            if failed:   # one line per matched failure: what the executor and the tree's prepare cancelled
                undo = ctx.flags.get("cast_undo") or {}
                waited = list(ctx.flags.get("cast_waited") or [])
                self.log({"cast_failed": failed["spell"], "reason": failed["reason"], "kind": failed["kind"],
                          "key": failed["key"], "after_s": failed["after_s"], "read": failed["read"],
                          "cancelled": failed["cancelled"] + list(ctx.flags.get("cast_undone") or []),
                          # the second failure in a row of this spell on this target (shared.undo_failed_cast) and
                          # what a tree made wait shared.REPEAT_WAIT_S instead of taking it back (Supervisor
                          # msg_b58c6bbc6e8c item 2)
                          **({"repeat": True} if undo.get("repeat") else {}),
                          **({"wait_s": shared_trees.REPEAT_WAIT_S, "waited": waited} if waited else {}),
                          "src": (info.get("source") or {}).get("seq")})
            self.publish_marks(now0)
            self.publish_trade(now0)   # before the action: a receiver sees the hand-off's step from its next pass
            spot_lines = self._flag_lines(ctx)
        now = self.clock()
        src = info.get("source") or {}
        latency = round((now - float(src["ts"])) * 1000) if src.get("ts") else None
        result = None
        second, errors2 = None, []
        if res["action"] and self.executor is not None:
            result = self.executor.execute(res["action"])  # the round's first action
            self.last = {"action": res["action"], "result": result, "t": now}
            self.note_cast(result, now, ctx)
            if stop is None and clean is not None:   # a second one when the role and the spells allow it
                second, errors2 = self.second_pass(clean, res["action"], result, now0)
        self.seq += 1
        rec = {"schema": SCHEMA, "seq": self.seq, "time": utc(now), "ts": round(now, 3), "pid": os.getpid(),
               "self": self.name, "source": {"seq": info.get("seq"), "snapshot_seq": src.get("seq"),
                                            "snapshot_ts": src.get("ts")},
               "state": state, "observe": watch, "action": res["action"], "by": res["by"], "result": result,
               "second": ({k: second[k] for k in ("action", "by", "result")} if second else None),
               "errors": res["errors"] + errors2, "decide_ms": res["ms"], "latency_ms": latency,
               "dry_run": self.dry_run}   # read by the other guards (the mage hands water only to a live guard)
        if ctx is not None and isinstance(ctx.flags.get("shore_wait"), dict):
            # shared.b_follow's wait for the main to leave the water (small-4 B, breath.publish_shore_wait: the healer
            # and the mage only); longmove reads it (live.Live.shore_waits; review-small4-20261210 medium 2,
            # review-small4-followup-20261210 medium 1)
            rec["shore_wait"] = ctx.flags["shore_wait"]
        if self.dry_run:
            rec["marks"] = self.marks_written or {}   # what a live guard would have published
        snapshot.write(rec, self.out_path)
        st = self.stats
        st["passes"] += 1
        st["ms"].append(res["ms"])
        if latency is not None:
            st["latency"].append(latency)
        if watch:
            st["observe"] += 1
        if res["action"]:
            st["actions"] += 1
            if result is not None:
                st["exec_ms"].append(result["ms"])
                if result.get("ok") is False:
                    st["failed"] += 1
            self.log({"action": res["action"], "by": res["by"], "src": src.get("seq"), "result": result})
            self.held = None
        elif not watch and res["by"] != self.held:  # which node holds, logged when it changes
            self.held = res["by"]
            self.log({"hold": res["by"], "src": src.get("seq")})
        if second is not None:   # the round's second action, its own line right after the first
            st["actions"] += 1
            st["second"] += 1
            r2 = second["result"] or {}
            if r2.get("ms") is not None:
                st["exec_ms"].append(r2["ms"])
            if r2.get("ok") is False:
                st["failed"] += 1
            self.log({"action": second["action"], "by": second["by"], "src": src.get("seq"), "result": second["result"],
                      "second": True, "after": res["by"]})
            spot_lines = spot_lines + second["lines"]
        idle = self.no_target(ctx if stop is None else None, res, second, now0)
        if idle:
            spot_lines = spot_lines + [idle]
        for line_ in spot_lines:  # positioning, breath, rotation and fleeing lines, after the action they came with
            self.log({**line_, "src": src.get("seq"), **({"dry_run": True} if self.dry_run else {})})
        errors = res["errors"] + errors2
        if errors:
            self.error_count += 1
            if self.error_count in (1, 10) or self.error_count % 60 == 0:
                self.log({"rule_errors": errors, "count": self.error_count})
        return rec

    def no_target(self, ctx, res, second, now):
        """The no-target watch's line for this round, or None (decide/notarget.py). ctx None: a stop of the gate, the
        clock is cleared. Never raises: a watch error clears the clock and logs nothing (no action depends on it)."""
        try:
            if ctx is None:
                self.notarget.reset()
                return None
            return self.notarget.round(ctx, res["by"], [res["action"], (second or {}).get("action")], now)
        except Exception:  # noqa: BLE001
            self.notarget.reset()
            return None

    @staticmethod
    def _flag_lines(ctx):
        """The positioning log (decide/trees/spotlog.py), the under-water breath log (decide/trees/breath.py), the
        rotation log (shared.self_buff_check: did a buff on itself land), the fleeing-mob log (shared.fleeing) and the
        retreat log of one pass, the water hand-off lines (decide/trees/handoff.py) and the cast bar lines
        (shared.follow_cast_bar / cut_cast_bar: the server's bar moved the wait)."""
        f = ctx.flags
        return (f.get("spot_log") or []) + (f.get("breath_log") or []) + (f.get("rotation_log") or []) + \
            (f.get("flee_log") or []) + (f.get("retreat_log") or []) + (f.get("trade_log") or []) + \
            (f.get("cast_bar_log") or [])

    def second_pass(self, info, first, result, now):
        """The round's second action (decide/pairing.py, user 2026-12-06): the tree once more on the same data (a clean
        copy: the first pass edits its own), at the same decision time (the per-round samplers, e.g. walk_state, see
        one reading, not two), after it learned the first action (so the global cooldown, the follow that ended, the
        attack that started are known to its rules); sent only when the role allows it and the pair works. A second
        decision that is not sent, or that raises, leaves no trace: the memory is put back and the next round learns
        the first action as before. -> ({"action", "by", "result", "lines"} or None, rule errors of this pass)"""
        ex = self.executor
        skip = self.stats["second_skip"]
        if not pairing._accepted(result):
            skip["first_failed"] = skip.get("first_failed", 0) + 1
            return None, []
        saved = copy.deepcopy(self.memory)
        try:
            ctx = Context(info, self.memory, ex, last=self.last, now=now, settings=settings.of(self.name),
                          skills=self.skills, marks=marks_mod.read_all(now, self.marks_read, {}),
                          trades=trade_mod.read_all(self.trade_read, {}), peer=self.peer)
            res = decide(self.tree, ctx)
            ok, why = pairing.allowed(first, result, res["action"], ctx, book=ex.spell, cast_time=self.cast_time,
                                      gcd_s=shared_trees.gcd_s(ctx))
            errors = [dict(e, second=True) for e in res["errors"]]
            if not ok:
                self.memory.clear()
                self.memory.update(saved)
                skip[why] = skip.get(why, 0) + 1
                return None, errors
            self.publish_marks(now)   # before the call, as the first pass (the mage's pending sheep mark)
            self.publish_trade(now)
            t2 = max(self.clock(), self.last["t"] + 0.001)   # later than the first's: a tree learns an action once
            r2 = ex.execute(res["action"])
        except Exception as e:  # noqa: BLE001  the first action stands; this pass leaves nothing behind
            self.memory.clear()
            self.memory.update(saved)
            skip["error"] = skip.get("error", 0) + 1
            try:
                self.publish_marks(now)
                self.publish_trade(now)
            except Exception:  # noqa: BLE001
                pass
            return None, [{"node": "second_pass", "error": f"{type(e).__name__}: {str(e)[:160]}", "second": True}]
        self.last = {"action": res["action"], "result": r2, "t": t2}
        self.note_cast(r2, t2, ctx)   # a cast in the second slot is watched like a first one
        return {"action": res["action"], "by": res["by"], "result": r2, "lines": self._flag_lines(ctx)}, errors

    def note_cast(self, result, t, ctx):
        """After an executed action (first or second, sent at t): a cast the server accepted is watched for a failure
        it reports later in events (decide/castwatch.py); a cast lost in transport only joins the casts whose line may
        still come. Its cast bar from the tree's cast-time table (self.cast_time, as decide/pairing.py)."""
        ex, r = self.executor, result or {}
        if ex is None or self.dry_run or r.get("tool") != "cast" or r.get("ok") is None:
            return
        name = r.get("spell") or next((x.get("spell") for x in reversed(r.get("tried") or [])
                                       if x.get("why") == "transport"), None)
        entry = ex.spell(r.get("spell_id")) or (ex.spell(name) if name else None) or {}
        try:
            bar = float(self.cast_time(ctx, entry) or 0.0) if entry and ctx is not None else 0.0
        except Exception:  # noqa: BLE001  a table that cannot answer: an instant (one read)
            bar = 0.0
        acc = ex.last_accept if r.get("ok") is True else None
        self.watch.note(r, t, bar, accept=acc if (acc or {}).get("spell") == name else None)

    def note_marks_problems(self, problems):
        """Log a marks file that cannot be read once (again only when the reason changes or after it was fine)."""
        for f, why in problems.items():
            if self.marks_problems.get(f) != why:
                self.log({"marks_error": why, "file": f, "text": "这个标记文件读不了，跳过它，其他标记照常读"})
        self.marks_problems = problems

    def note_trade_problems(self, problems):
        """Log a water hand-off file that cannot be read once (again only when the reason changes or after it was fine)."""
        for f, why in problems.items():
            if self.trade_problems.get(f) != why:
                self.log({"trade": "file_error", "error": why, "file": f,
                          "text": "这个交接文件读不了，跳过它（当作没有交接）"})
        self.trade_problems = problems

    def peer(self, name):
        """Another guard's last decision record (data/decisions/<name>.json next to this guard's own), or None."""
        rec = snapshot.read(self.out_path.parent / f"{name}.json")
        return rec if isinstance(rec, dict) else None

    def end_trade(self):
        """At exit: a hand-off this guard takes part in (memory trade, giver or receiver, still running) is cancelled
        once (trade_cancel reads the window first: only that partner's trade) and its file says null, so nobody waits
        for it and no window stays open (review-water-handoff-20261208 item 7). Not sent in a dry run. -> the result."""
        t = self.memory.get("trade") if isinstance(self.memory.get("trade"), dict) else {}
        if t.get("state") not in trade_mod.GIVE_ACTIVE + trade_mod.TAKE_ACTIVE:
            return None
        pid, res = t.get("to_id") or t.get("from_id"), None
        if self.executor is not None and not self.dry_run and pid:
            try:
                res = self.executor.execute({"do": "trade_cancel", "partner": pid})
            except Exception as e:  # noqa: BLE001  exiting anyway
                res = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}
        self.log({"trade": "stopped", "id": t.get("id"), "step": t.get("state"),
                  "with": t.get("to") or t.get("from"), "result": res})
        self.memory.pop("trade", None)
        try:
            self.publish_trade(self.clock())
        except Exception:  # noqa: BLE001
            pass
        return res

    def publish_trade(self, now):
        """The tree's water hand-off part (memory["trade"], decide/trees/handoff.py) to data/trade/<name>.json (a dry run:
        data/trade-dry), when it changed; None (nothing going on) writes null."""
        mine = trade_mod.clean(self.memory.get("trade"))
        if mine != self.trade_written:
            if trade_mod.write(self.name, mine, now, self.trade_dir):
                self.trade_written = mine

    def publish_marks(self, now):
        """The tree's own marks (memory["marks"]) to data/marks/<name>.json (a dry run: data/marks-dry), when they
        changed."""
        mine = marks_mod.clean(self.memory.get("marks"), now)
        self.memory["marks"] = mine
        if mine != self.marks_written:
            if marks_mod.write(self.name, mine, now, self.marks_dir):
                self.marks_written = {k: dict(v) for k, v in mine.items()}  # a copy: the tree edits its own in place

    def skills_report(self):
        """For the started log: the skill file and how it compares with the spellbook."""
        rec = {"file": str(skills_mod.path_for(self.name))}
        if self.skills_error:
            return {**rec, "error": self.skills_error, "fallback": "every spell allowed, built-in tables"}
        rec["enabled"] = len(skills_mod.enabled(self.skills))
        if self.executor is not None and self.executor.spells:
            rec.update(skills_mod.compare(self.skills, self.executor.book()))
        return rec

    def summary(self, force=False):
        st = self.stats
        secs = time.time() - st["t0"]
        if not st["passes"] or (not force and secs < SUMMARY_S):
            return
        lat = st["latency"] or [0]
        ev = self.watch.take_stats()   # the events reads (decide/castwatch.py): calls, failed calls, failures found
        conn_now = mcp.conn_counts()   # this process's MCP requests and new connections (one guard per process)
        conn, self.conn_mark = mcp.conn_summary(conn_now, self.conn_mark), conn_now
        self.log({"summary": {"seconds": round(secs), "passes": st["passes"], "actions": st["actions"],
                              "failed": st["failed"], "observe": st["observe"], "stale": st["stale"],
                              **({"blind": st["blind"], "blind_max_s": round(st["blind_max_s"], 1)}
                                 if st["blind"] else {}),
                              "decide_ms_max": max(st["ms"]), "exec_ms_max": max(st["exec_ms"] or [0]),
                              "latency_ms_avg": round(sum(lat) / len(lat)), "latency_ms_max": max(lat),
                              **({"second": st["second"], "second_skip": st["second_skip"]}
                                 if st["second"] or st["second_skip"] else {}),
                              **({"events": ev} if ev else {}),
                              **({"mcp_conn": conn} if conn else {})}})
        self.stats = self._new_stats()

    def run(self, rounds=0, quiet=False):
        """Run until the stop file appears, the parent (--parent-pid) is gone, Ctrl+C, or `rounds` passes
        (0 = no limit)."""
        self.stop_file.unlink(missing_ok=True)
        ex = self.executor
        self.log({"started": True, "self": self.name, "in": str(self.in_path), "out": str(self.out_path),
                  "pid": os.getpid(), "parent_pid": self.parent.pid or None,
                  "execute": None if ex is None else ("dry_run" if ex.dry_run else "live"),
                  "server": ex.server if ex else None, "spells": ex.load_spellbook() if ex else None,
                  "skills": self.skills_report(), "marks_dir": str(self.marks_dir),
                  "legacy_files": len(self.legacy_files)})
        if (self.skills_report().get("unconfigured")):
            self.log({"skills": "unconfigured", "names": self.skills_report()["unconfigured"],
                      "text": f"{self.name} 学会了技能文件里没有的技能，运行 python -m decide.skills_sync --write 加进去"})
        n = 0
        try:
            while not stopping(self):
                info = self.new_info()
                if info is None:
                    self.summary()
                    self.sleep(CHECK_S)
                    continue
                try:
                    rec = self.step(info)
                    if rec is None:      # a stale round: the gate skipped it
                        self.summary()
                        continue
                    if not quiet:
                        self._print(line(rec))
                except Exception as e:  # noqa: BLE001  a bad round must not stop the guard
                    self.round_errors += 1
                    if self.round_errors in (1, 10) or self.round_errors % 60 == 0:
                        self.log({"round_error": f"{type(e).__name__}: {str(e)[:200]}", "count": self.round_errors,
                                  "at": where(e)})
                n += 1
                self.summary()
                if rounds and n >= rounds:
                    break
        except KeyboardInterrupt:
            self.log({"interrupted": True})
        finally:
            self.summary(force=True)
            self.end_trade()
            if ex is not None:
                self.end_follow()
                ex.close()
            self.log({"stopped": True, "passes": n})
        return 0

    def _print(self, text):
        try:
            self.out(text)
        except (UnicodeEncodeError, OSError):
            pass


source_stale = gate.source_stale   # the collector round behind a guard file is too old (decide/gate.py)


def line(rec):
    a, r = rec["action"], rec.get("result")
    what = json.dumps(a, ensure_ascii=False) if a else ("observe" if rec["by"] == "observe" else "-")
    done = ""
    if r is not None:
        done = " -> dry run" if r.get("ok") is None else (" -> ok" if r["ok"] else f" -> failed: {r.get('error')}")
    return (f"#{rec['seq']} src#{rec['source']['snapshot_seq']} {rec['self']} {rec['state']} | {what}"
            f"{' by ' + rec['by'] if a else ''}{done} | {rec['decide_ms']} ms, {rec['latency_ms']} ms after the reads")
