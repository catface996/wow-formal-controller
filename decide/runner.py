"""One guard daemon per character: on every new file module 2 writes for it (data/guards/<member>.json) it runs
that character's decision tree once and carries out the ONE action chosen (execute.py: the guard process itself
calls the game, user 2026-12-04). The decision and its result go to data/decisions/<member>.json.

Guard-wide rule (user 2026-12-03): a character that is not alive (dead, ghost) or not readable only watches: its
tree is not run, nothing is sent to the game, and the decision is no action, by "observe". What the tree remembers:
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
A guard in dry run writes its marks to data/marks-dry, which the live guards do not read (decide/marks.py).
When the guard exits while its character follows somebody (server-side follow), it sends one stop_follow.
The guard calls the game only to act, plus its spellbook; it never reads look / status itself.

Log: logs/decide_<member>.jsonl: start / stop, every action chosen with its result, observe on / off (and forgetting
after a long unreadable spell), rule errors, round errors (rate-limited, with the last three frames), a marks file
that cannot be read (once), new spells found in the spellbook, the stop_follow at exit, a summary a minute (passes,
actions, failures, decide and execute time, latency from the collector's reads to the decision), the positioning
lines ({"spot": ...}, decide/trees/spotlog.py) and the under-water breath lines ({"breath": ...}, decide/trees/
breath.py: 提示 / 重要 / 警告, surfacing, breathing again)."""
import json
import os
import time
from pathlib import Path

from collector import snapshot
from collector.runner import ParentWatch, others_running, stopping, utc, where
from common.runner import guard_file
from . import marks as marks_mod
from . import settings
from . import skills as skills_mod
from .context import Context
from .tree import decide

DECISIONS_DIR = snapshot.ROOT / "data" / "decisions"
LOGS = snapshot.ROOT / "logs"
SCHEMA = 1
CHECK_S = 0.02     # how often the guard file is checked for a new round (a stat call)
SUMMARY_S = 60.0
UNREADABLE_FORGET_S = 6.0      # unreadable this long without a break: forgotten as after a death
LEGACY_CHECK_S = 3.0           # how often the old teamfight pid / lock files are looked at
FORGET_AT_ONCE = ("dead", "ghost")
PAUSED_LEGACY = "paused_legacy"
# on a flight path (status.flying, user 2026-12-04 "在飞行模式，就不要做决策了"): the server refuses every move,
# follow and cast ("you're on a flight path"), so the guard only watches until it lands; memory kept. A refusal that
# names the flight path counts as flying for FLYING_PROBE_S too (the status flag can be a round late).
FLYING = "flying"
FLYING_PROBE_S = 5.0
# aboard a ship, zeppelin, tram or elevator (status.transport.on, user 2026-12-04 "坐船，坐电梯等都不需要决策"; the
# server: "Do not move_to while aboard"): only watch until it gets off; memory kept.
TRANSPORT = "transport"
KEEP_MEMORY = (PAUSED_LEGACY, FLYING, TRANSPORT)   # watch states that never forget the tree's memory


def decision_file(name, out_dir=DECISIONS_DIR):
    return Path(out_dir) / f"{name}.json"


class Guard:
    def __init__(self, name, tree, executor=None, in_path=None, out_path=None, log_dir=LOGS, clock=time.time,
                 sleep=time.sleep, out=print, skills=None, skills_error=None, marks_dir=None, legacy_files=None):
        self.name, self.tree = name, tree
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
        self.observe_since = None
        self.forgot = False      # this observe spell already forgot the tree's memory
        self.legacy_files = list(legacy_files or [])   # collector/config.json exclusive_with ([]: not checked)
        self.legacy_check_s = LEGACY_CHECK_S
        self._legacy_t = None
        self._legacy = None      # [{"file", "pid"}] of the old scripts found running at the last check
        self.held = None         # the node that decided "no action" last, logged when it changes
        self.error_count = 0
        self.round_errors = 0
        self.stats = self._new_stats()
        self.parent = ParentWatch()   # __main__ sets the app's pid (--parent-pid)

    def log(self, rec):
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"t": utc(), **rec}, ensure_ascii=False, default=str) + "\n")
        except OSError:
            pass

    @staticmethod
    def _new_stats():
        return {"t0": time.time(), "passes": 0, "actions": 0, "failed": 0, "observe": 0, "stale": 0, "ms": [],
                "latency": [], "exec_ms": []}

    def new_info(self):
        """Module 2's file for this character when a new, fresh round is there, else None. Fresh: the file itself
        and the collector round it was made from (source.ts) are both within snapshot.is_stale."""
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
        now = self.clock()
        if snapshot.is_stale(info, now) or source_stale(info, now):
            self.stats["stale"] += 1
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

    def observe(self, watch, now, legacy=None):
        """A pass that only watches: log a new watch state once; forget the tree's memory at once for dead / ghost,
        after UNREADABLE_FORGET_S for unreadable, never for paused_legacy, flying or transport."""
        if watch != self.observing:
            rec = {"observe": watch}
            if legacy:
                rec.update(why="旧 teamfight 脚本在运行：只观察，不发任何动作", legacy=legacy)
            self.log(rec)
            self.observing, self.observe_since, self.forgot = watch, now, False
        if self.forgot or watch in KEEP_MEMORY:
            return
        if watch in FORGET_AT_ONCE or now - self.observe_since >= UNREADABLE_FORGET_S:
            had = self.forget(now)
            self.forgot = True
            if watch not in FORGET_AT_ONCE and had:
                self.log({"observe": watch, "forgot": True, "after_s": round(now - self.observe_since, 1),
                          "text": f"连续 {round(now - self.observe_since)} 秒读不到，清空决策树记忆和标记"})

    def flying(self, info, now):
        """On a flight path: the collector's status flag, or the server refused the last action for it lately."""
        if (info["indicators"]["members"].get(self.name) or {}).get("flying"):
            return True
        last = self.last or {}
        err = str(((last.get("result") or {}).get("error")) or "")
        return "flight path" in err and now - (last.get("t") or 0.0) < FLYING_PROBE_S

    def forget(self, now):
        """The tree starts fresh: memory, the last action and this guard's marks. -> True when there was anything."""
        had = any(v for k, v in self.memory.items()) or self.last is not None
        self.memory.clear()
        self.last = None
        self.publish_marks(now)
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
        """One decision pass -> the decision record (also written to the decision file)."""
        state = (info["indicators"]["members"].get(self.name) or {}).get("state", "unreadable")
        now0 = self.clock()
        legacy = self.legacy_running(now0)
        watch = PAUSED_LEGACY if legacy else (None if state == "alive" else state)
        if watch is None and self.flying(info, now0):
            watch = FLYING
        if watch is None and (info["indicators"]["members"].get(self.name) or {}).get("transport"):
            watch = TRANSPORT
        spot_lines = []
        if watch:
            res = {"action": None, "by": "observe", "errors": [], "ms": 0.0}
            self.observe(watch, now0, legacy)
        else:
            if self.observing is not None:
                self.log({"observe": "end", "was": self.observing, "after_s": round(now0 - self.observe_since, 1)})
            self.observing = None
            ex = self.executor
            if ex is not None:
                ex.load_spellbook()  # no call once it is read; retried while empty, re-read every 10 min
                if getattr(ex, "book_news", None):
                    self.log({"spellbook": "updated", "new": ex.book_news, "spells": len(ex.spells)})
                    ex.book_news = []
            problems = {}
            ctx = Context(info, self.memory, ex, last=self.last, now=now0,
                          settings=settings.of(self.name), skills=self.skills,
                          marks=marks_mod.read_all(now0, self.marks_read, problems))
            self.note_marks_problems(problems)
            res = decide(self.tree, ctx)
            self.publish_marks(now0)
            # the positioning log (decide/trees/spotlog.py), the under-water breath log (decide/trees/breath.py),
            # the rotation log (shared.self_buff_check: did a buff on itself land) and the fleeing-mob log
            # (shared.fleeing)
            spot_lines = (ctx.flags.get("spot_log") or []) + (ctx.flags.get("breath_log") or []) + \
                (ctx.flags.get("rotation_log") or []) + (ctx.flags.get("flee_log") or []) + \
                (ctx.flags.get("retreat_log") or [])
        now = self.clock()
        src = info.get("source") or {}
        latency = round((now - float(src["ts"])) * 1000) if src.get("ts") else None
        result = None
        if res["action"] and self.executor is not None:
            result = self.executor.execute(res["action"])  # the one action of this pass
            self.last = {"action": res["action"], "result": result, "t": now}
        self.seq += 1
        rec = {"schema": SCHEMA, "seq": self.seq, "time": utc(now), "ts": round(now, 3), "pid": os.getpid(),
               "self": self.name, "source": {"seq": info.get("seq"), "snapshot_seq": src.get("seq"),
                                            "snapshot_ts": src.get("ts")},
               "state": state, "observe": watch, "action": res["action"], "by": res["by"], "result": result,
               "errors": res["errors"], "decide_ms": res["ms"], "latency_ms": latency}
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
        for line_ in spot_lines:  # positioning, breath, rotation and fleeing lines, after the action they came with
            self.log({**line_, "src": src.get("seq"), **({"dry_run": True} if self.dry_run else {})})
        if res["errors"]:
            self.error_count += 1
            if self.error_count in (1, 10) or self.error_count % 60 == 0:
                self.log({"rule_errors": res["errors"], "count": self.error_count})
        return rec

    def note_marks_problems(self, problems):
        """Log a marks file that cannot be read once (again only when the reason changes or after it was fine)."""
        for f, why in problems.items():
            if self.marks_problems.get(f) != why:
                self.log({"marks_error": why, "file": f, "text": "这个标记文件读不了，跳过它，其他标记照常读"})
        self.marks_problems = problems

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
        self.log({"summary": {"seconds": round(secs), "passes": st["passes"], "actions": st["actions"],
                              "failed": st["failed"], "observe": st["observe"], "stale": st["stale"],
                              "decide_ms_max": max(st["ms"]), "exec_ms_max": max(st["exec_ms"] or [0]),
                              "latency_ms_avg": round(sum(lat) / len(lat)), "latency_ms_max": max(lat)}})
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


def source_stale(info, now):
    """True when the collector round a guard file was made from is too old (or has no time): its source.ts is when
    the collector sent that round's reads."""
    src = info.get("source") or {}
    return snapshot.is_stale({"ts": src.get("ts"), "poll_s": src.get("poll_s") or info.get("poll_s")}, now)


def line(rec):
    a, r = rec["action"], rec.get("result")
    what = json.dumps(a, ensure_ascii=False) if a else ("observe" if rec["by"] == "observe" else "-")
    done = ""
    if r is not None:
        done = " -> dry run" if r.get("ok") is None else (" -> ok" if r["ok"] else f" -> failed: {r.get('error')}")
    return (f"#{rec['seq']} src#{rec['source']['snapshot_seq']} {rec['self']} {rec['state']} | {what}"
            f"{' by ' + rec['by'] if a else ''}{done} | {rec['decide_ms']} ms, {rec['latency_ms']} ms after the reads")
