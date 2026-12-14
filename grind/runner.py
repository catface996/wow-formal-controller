"""grind v1's loop (core.py has the rules). Once a second:
  - the collector's record (data/snapshot.json, at most 5 s old), the long move's state (GET /api/longmove?brief=1:
    not moving) and loot+'s (GET /api/loot: idle, no hold);
  - idle: party ready (core.ready) and calm_s out of combat -> pick a mob (core.pick) -> attack it with the main
    (the server's attack walks the tank there), state pulling;
  - pulling: a fight starts -> fight; pull_s without one -> stop_attack, the mob skipped skip_s, idle;
  - fight: core.fight_trouble noted (an abnormal fight); the fight ends (calm) -> idle; abnormal_max abnormal
    fights in a row, or a death -> grind stops;
  - every xp_every_s the five's xp (status) -> a line with the gain and xp per hour.
Stops on its stop file (logs/grind.stop), --minutes, its parent gone (--parent-pid) or abnormal fights; the last
line says why. It never moves anyone but by that one attack (the guards fight, loot+ loots)."""
import json
import math
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from collector import config as ccfg
from collector import logfile, mcp
from collector.runner import ParentWatch, pid_alive
from decide import marks

from . import core

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "logs"
SNAPSHOT = ROOT / "data" / "snapshot.json"
# wow commander 2026-12-13 msg_c80c16075d5c (1): its moves to a centre stop for a fight only this close to the end
# (longmove's own 100 for other moves); farther, at its calm, only a crowd at the end stops it (longmove _crowd_at_end)
NEAR_FIGHT_YD = 40.0
ZONES = ROOT / "data" / "longmove" / "zones.json"
# msg_1b34a830e981: the zones each mob name was seen in (learnt from the records while grind runs; seeded once from
# logs/grind.jsonl's pulls, their points' zone by data/coords-1.12.1's zone rectangles)
MOB_ZONES = ROOT / "data" / "grind" / "mob_zones.json"
MOB_ZONES_SAVE_S = 60.0
WATER = ROOT / "data" / "longmove" / "water.json"
EMPTY_LOG_S = 30.0       # no mob to pull: its reason logged at most this often (unless the missing targets change)
MARK_TAIL_S = 5.0     # the pull mark holds this long past a fight's last tick (keep_mark)
WATER_YD = 15.0          # a centre this close (2-D) to a remembered water place lies in the water
# msg_0b6b1de2af6c: the under-water points (core.under_water) are read again this often, from the guards' breath lines
# of the last WET_LOG_S (their tails, WET_TAIL_BYTES each), the long move's dives and the record's members holding
# their breath; at most WET_MAX points kept (the newest)
WET_EVERY_S, WET_LOG_S, WET_TAIL_BYTES, WET_MAX = 60.0, 7200.0, 2_000_000, 2000
WET_BREATH = ("notice", "important", "warning", "stuck", "unstuck", "unfollow")   # lines whose "at" is under water
# review-grind-water: the points are kept across runs (data/grind/wet.json, {map: [[x, y, z, t], ...]}, the newest
# WET_MAX a map); points of the guards' logs (no map there) only within WET_NEAR_CENTER_YD of a centre of this run
WET = ROOT / "data" / "grind" / "wet.json"
WET_NEAR_CENTER_YD = 300.0
WET_DEDUPE_YD = 3.0      # one point a 3 yd cell of the map (review-grind-water2 nit 3)
WET_STATUS_FRESH_S = 2.0   # a breath bar from a status older than this is not trusted (review-grind-water2 item 1)
LONGMOVE = "http://127.0.0.1:8772"
ORCA = os.environ.get("ORCA_CLI") or shutil.which("orca") or "orca"   # --notify: the Orca CLI


def utc(t=None):
    t = time.time() if t is None else t
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + f".{int((t % 1) * 100):02d}Z"


def post_json(url, body, timeout=10.0):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read())
        except ValueError:
            return {"ok": False, "error": f"HTTP {e.code}"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:160]}"}


def get_json(url, timeout=1.5):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read())
    except Exception:  # noqa: BLE001
        return None


def live_sheep():
    """The live guards' sheep marks still running ({mob id: until}; data/marks, a woken one left out: decide/marks.py)."""
    return dict(marks.read_all(time.time()).get("sheep") or {})


class Grind:
    def __init__(self, cfg, center=None, notify=None, parent_pid=0, clock=time.time, sleep=time.sleep,
                 client=None, http=get_json, record=None, log_path=None, zones=None, pull_mark=None,
                 lootplus_root=None, post=post_json, sheep=None, water=None, mob_zones_path=None, seed_logs=None,
                 wet_path=None,
                 notify_roles=(), notify_http=None):
        self.cfg = dict(core.DEFAULTS, **(cfg or {}))
        self.clock, self.sleep, self.http = clock, sleep, http
        c = ccfg.load()
        self.members = c["members"]
        self.main = "Owentank"
        self.client = client or (lambda n: mcp.Client(self.members[n]["server"], c["mcp_config"]))
        self.clients = {}
        self.read_record = record or self._read_record
        self.log_path = log_path or LOGS / "grind.jsonl"
        self.center = center
        self.notify = notify
        self.parent = ParentWatch(parent_pid)
        self.zones = zones if zones is not None else self._zones()
        self.state, self.mob, self.t_state = "idle", None, clock()
        self.skip = {}           # mob id -> until
        self.trouble, self.abnormal = [], 0
        self.calm_t = clock()    # out of combat since
        self.pulls = self.kills = self.fights = 0
        self.xp0 = self.xp_last = None
        self.xp_t = 0.0
        self.t0 = clock()
        self.why_wait = None
        self.pull_mark = pull_mark
        self.mark_t = self.mark_until = None   # the pull mark's t (the pull) and its until (mark_pull / keep_mark)
        self.lootplus_root = lootplus_root
        self.post = post
        self.ci = 0                # the centre of cfg["centers"] now
        self.empty_t = None        # no mob to pick since
        self.moved_fail = 0        # centre moves in a row that did not arrive
        self.empty_key, self.empty_log_t = None, -1e18   # the no-target reason last logged (EMPTY_LOG_S)
        cs = self.cfg.get("centers") or []
        if cs and self.center is None:
            self.center = [float(cs[0][1]), float(cs[0][2])]
        # the first ready tick: the main farther than radius_yd from the centre (centres[0], or --center) -> the long
        # move walks the party there first (wow commander msg_acadce7ef10c: 11:25 Swamp of Sorrows, the five 145 yd
        # off the centre, grind idled 2 minutes)
        self.first_go = True
        self.start_move = False    # the move now is that first one: not getting there ends grind
        self.my_move = None        # msg_99ecea5d7eac: the "to" of the long move grind itself started last
        self.water = water or self._water
        self.wet, self.wet_t = [], -1e18      # msg_0b6b1de2af6c: under-water points (wet_points)
        self.wet_path = WET if wet_path is None else Path(wet_path)
        self.wet_kept = self._load_wet()       # {map: [[x, y, z, t], ...]} kept across runs (review-grind-water 4)
        self.wet_cells = {m: {self._cell(x) for x in v} for m, v in self.wet_kept.items()}   # dedupe a map
        self.wet_dirty, self.wet_save_t = False, -1e18
        self.wet_err = None                    # the last learn / save error logged (once each)
        self.quest_t, self.quest = -1e9, {}   # quest_targets() of the last read (name -> why)
        self.quest_dropped = {}                # msg_1b34a830e981: targets of other zones (name -> their zones)
        # msg_67bb4cbac3b0: --notify-role: the sessions of these roles, through the collector (collector/orca.py)
        self.notify_roles = list(notify_roles or [])
        if notify_http is None:
            from collector.orca import notify_http
        self.notify_http = notify_http
        self.here_zone = None                  # the main's zone in the last record
        self.mob_zones_path = MOB_ZONES if mob_zones_path is None else mob_zones_path
        self.seed_logs = LOGS if seed_logs is None else Path(seed_logs)
        self.mob_zones, self.mob_zones_dirty, self.mob_zones_t = self._load_mob_zones(), False, -1e18
        self.loot_mark = None    # loot+'s last summary when a fight ended: wait for a newer one (loot_wait_s)
        self.sheep = sheep or live_sheep   # -> {mob id: until} of the live guards' sheep marks

    # ---- io
    def _load_mob_zones(self):
        """{name: [zones]} from mob_zones_path; missing: seeded from logs/grind.jsonl (seed_mob_zones), written."""
        p = Path(self.mob_zones_path)
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            return {str(k): list(v) for k, v in (d.get("mobs") or {}).items() if isinstance(v, list)}
        except (OSError, ValueError, AttributeError):
            pass
        d = seed_mob_zones(self.seed_logs / "grind.jsonl")
        self._save_mob_zones(d)
        return d

    def _save_mob_zones(self, d=None):
        try:
            p = Path(self.mob_zones_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps({"schema": 1, "mobs": d if d is not None else self.mob_zones},
                                      ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
            tmp.replace(p)
        except OSError as e:
            self.log(error=f"mob_zones: {type(e).__name__}: {str(e)[:120]}")

    def learn_zones(self, rec, now):
        """msg_1b34a830e981: every living mob name in the record is seen in the main's zone; saved at most every
        MOB_ZONES_SAVE_S when something new was learnt."""
        mm = (rec.get("members") or {}).get(self.main) or {}
        here = mm.get("zone") if isinstance(mm.get("zone"), str) and mm.get("zone") else None
        self.here_zone = here
        if here:
            for m in rec.get("mobs") or []:
                n = str((m or {}).get("name") or "").strip().lower()
                if n and here not in self.mob_zones.setdefault(n, []):
                    self.mob_zones[n].append(here)
                    self.mob_zones_dirty = True
        if self.mob_zones_dirty and now - self.mob_zones_t >= MOB_ZONES_SAVE_S:
            self._save_mob_zones()
            self.mob_zones_dirty, self.mob_zones_t = False, now

    def _water(self):
        """The long move's water memory places [{id, map, dives}] (data/longmove/water.json; none when unreadable)."""
        try:
            return [p for p in (json.loads(WATER.read_text(encoding="utf-8")).get("places") or [])
                    if isinstance(p, dict)]
        except (OSError, ValueError, AttributeError):
            return []

    @staticmethod
    def _pt3(q):
        """[x, y, z] floats of q, or None (review-grind-water 10: a bad number never breaks the tick)."""
        try:
            out = [float(q[0]), float(q[1]), float(q[2])] if isinstance(q, (list, tuple)) and len(q) >= 3 else None
        except (TypeError, ValueError):
            return None
        return out if out is not None and all(math.isfinite(v) for v in out) else None   # no NaN / inf (review 3)

    @staticmethod
    def _cell(q):
        return (round(float(q[0]) / WET_DEDUPE_YD), round(float(q[1]) / WET_DEDUPE_YD), round(float(q[2]) / WET_DEDUPE_YD))

    def _load_wet(self):
        """{map: [[x, y, z, t], ...]} as numbers (review-grind-water2 nit 4: a string coordinate kept as read made
        under_water fail for every mob)."""
        try:
            d = json.loads(self.wet_path.read_text(encoding="utf-8"))
            out = {}
            for k, v in (d or {}).items():
                if not isinstance(v, list):
                    continue
                pts = []
                for x in v:
                    q = self._pt3(x)
                    if q:
                        try:
                            t = float(x[3]) if len(x) > 3 else 0.0
                        except (TypeError, ValueError):
                            t = 0.0
                        pts.append(q + [t])
                out[str(k)] = pts[-WET_MAX:]
            return out
        except (OSError, ValueError, AttributeError):
            return {}

    def _wet_error(self, what, e):
        text = f"{what}: {type(e).__name__}: {str(e)[:160]}"
        if text != self.wet_err:
            self.wet_err = text
            self.log(error=f"under-water points {text}")

    def _save_wet(self, now, force=False):
        """data/grind/wet.json at most every MOB_ZONES_SAVE_S; force (the stop, review-grind-water2 item 2): now."""
        if not self.wet_dirty or (not force and now - self.wet_save_t < MOB_ZONES_SAVE_S):
            return
        self.wet_dirty, self.wet_save_t = False, now
        try:
            self.wet_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.wet_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.wet_kept), encoding="utf-8")
            tmp.replace(self.wet_path)
        except OSError as e:
            self.wet_dirty = True                       # tried again (at the stop too; review-grind-water3 nit 1)
            self._wet_error("save", e)

    def learn_wet(self, rec, now):
        """Every tick (review-grind-water 3: also while pulling / fighting / moving): a member whose breath bar drains
        (status breath state "draining", swimming: review-grind-water 2, not a bar refilling ashore) is under water at
        its position: kept for its map (deduped against that member's last point, review-grind-water 7)."""
        for n, m in ((rec or {}).get("members") or {}).items():
            if not isinstance(m, dict):
                continue
            b = m.get("breath")
            if not isinstance(b, dict) or b.get("state") != "draining" or m.get("swimming") is False:
                continue
            age = m.get("status_age_s")                 # the bar is the last status's, the pos this round's look
            if not isinstance(age, (int, float)) or age > WET_STATUS_FRESH_S:
                continue                                # review-grind-water2 item 1: not a stale bar ashore
            q, mp = self._pt3(m.get("pos")), m.get("map")
            if q is None or mp is None:
                continue
            cells = self.wet_cells.setdefault(str(mp), set())
            if self._cell(q) in cells:
                continue
            cells.add(self._cell(q))
            pts = self.wet_kept.setdefault(str(mp), [])
            pts.append([round(q[0], 1), round(q[1], 1), round(q[2], 1), round(now, 1)])
            if len(pts) > WET_MAX:
                del pts[:-WET_MAX]
                self.wet_cells[str(mp)] = {self._cell(x) for x in pts}
            self.wet_dirty = True
        self._save_wet(now)

    def wet_points(self, now, rec):
        """Under-water points [[x, y, z], ...] near here (msg_0b6b1de2af6c): the long move's dives on the main's map,
        the guards' breath lines of the last WET_LOG_S ("at" of WET_BREATH, "from" of a surface line; no map in them:
        only within WET_NEAR_CENTER_YD of this run's centres), read again every WET_EVERY_S, and the points kept for
        the main's map (learn_wet, across runs). Never raises."""
        mp = (((rec or {}).get("members") or {}).get(self.main) or {}).get("map")
        if now - self.wet_t >= WET_EVERY_S:
            self.wet_t = now
            pts = []
            try:
                for p in self.water() or []:
                    if mp is None or p.get("map") == mp:
                        pts += [q for q in (self._pt3(d) for d in p.get("dives") or []) if q]
            except Exception:  # noqa: BLE001  the memory unreadable: the other sources
                pass
            centres = [self.center] if self.center else []
            centres += [[float(c[1]), float(c[2])] for c in self.cfg.get("centers") or [] if len(c) >= 3
                        and (mp is None or int(c[0]) == int(mp))]
            cut = utc(self.clock() - WET_LOG_S)
            found = []
            for f in sorted(self.seed_logs.glob("decide_*.jsonl")) if self.seed_logs.exists() else []:
                try:
                    with open(f, "rb") as fh:
                        fh.seek(max(0, f.stat().st_size - WET_TAIL_BYTES))
                        text = fh.read().decode("utf-8", "replace")
                except OSError:
                    continue
                for line in text.splitlines():
                    if '"breath"' not in line:
                        continue
                    try:
                        x = json.loads(line)
                    except ValueError:
                        continue                         # the cut first line too
                    if not isinstance(x, dict) or str(x.get("t") or "") < cut:
                        continue
                    q = self._pt3(x.get("at") if x.get("breath") in WET_BREATH else
                                  x.get("from") if x.get("breath") == "surface" else None)
                    if q and (not centres or any(core.d2(q, c) <= WET_NEAR_CENTER_YD for c in centres)):
                        found.append((str(x.get("t")), q))
            found.sort(key=lambda tq: tq[0])             # review-grind-water 6: the newest kept, not by file name
            self.wet = pts + [q for _, q in found[-WET_MAX:]]
        kept = [x[:3] for x in self.wet_kept.get(str(mp), [])] if mp is not None else []
        return self.wet + kept

    def in_water(self, map_, c):
        """The remembered water place within WATER_YD of centre c on map_ -> its id, else None."""
        try:
            places = self.water() or []
        except Exception:  # noqa: BLE001  unreadable: not known
            return None
        for p in places:
            if p.get("map") != map_:
                continue
            for d in p.get("dives") or []:
                if isinstance(d, (list, tuple)) and len(d) >= 2 and core.d2(d, c) <= WATER_YD:
                    return p.get("id")
        return None

    def log(self, **rec):
        logfile.append(self.log_path, json.dumps(dict({"t": utc(self.clock())}, **rec), ensure_ascii=False))

    def _zones(self):
        try:
            return [z for z in json.loads(ZONES.read_text(encoding="utf-8")).get("zones") or [] if z.get("map") == 0
                    or isinstance(z.get("map"), int)]
        except (OSError, ValueError, AttributeError):
            return []

    def _read_record(self):
        try:
            d = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return d if time.time() - (d.get("ts") or 0) <= 5.0 else None

    def call(self, member, tool, **args):
        cl = self.clients.get(member)
        if cl is None:
            cl = self.clients[member] = self.client(member)
        try:
            return cl.call(tool, **args)
        except Exception:
            self.clients.pop(member, None)
            try:
                mcp.discard(cl)
            except Exception:  # noqa: BLE001
                pass
            raise

    # ---- xp
    def read_xp(self):
        out = {}
        for n in self.members:
            try:
                out[n] = core.xp_of(self.call(n, "status"))
            except Exception as e:  # noqa: BLE001
                out[n] = None
                self.log(error=f"status {n}: {type(e).__name__}: {str(e)[:120]}")
        return out

    def xp_line(self, now, final=False):
        xp = self.read_xp()
        if self.xp0 is None:
            self.xp0, self.xp_last, self.xp_t = xp, xp, now
            self.log(xp="start", now={n: x for n, x in xp.items()})
            return
        hours = max(1e-6, (now - self.t0) / 3600.0)
        span = max(1e-6, (now - self.xp_t) / 3600.0)
        per = {}
        for n, x in xp.items():
            g_all = core.xp_gain(self.xp0.get(n), x) if x and self.xp0.get(n) else None
            g = core.xp_gain(self.xp_last.get(n), x) if x and self.xp_last.get(n) else None
            per[n] = {"gain": g, "per_hour": round(g / span) if g is not None else None, "total": g_all,
                      "total_per_hour": round(g_all / hours) if g_all is not None else None,
                      "level": x["level"] if x else None, "cur": x["cur"] if x else None, "max": x["max"] if x else None}
        self.log(xp="final" if final else "every", minutes=round((now - self.xp_t) / 60, 1), members=per,
                 pulls=self.pulls, fights=self.fights, kills=self.kills)
        self.xp_last, self.xp_t = xp, now

    # ---- the tick
    def blocked(self):
        """None when nobody else leads now, else why: the long move walking, loot+ running / held, a live sheep (the
        user's rule via msg_15b81ba90095 "还有被变羊后的怪没有击杀的时候，不能向下一个目标移动"; commander msg_0efb8c86afe9:
        no other mob fights the party, so the tank opens on it, decide/trees/tank.py sheep_left)."""
        try:
            sh = self.sheep()
        except Exception:  # noqa: BLE001  the marks unreadable: not known, as before this check
            sh = None
        if sh:
            left = max(sh.values()) - self.clock()
            return f"还有 {len(sh)} 只被变羊的怪没杀（变羊最多还剩 {left:.0f} 秒）：等坦克打掉它再拉下一只"
        lm = self.http(f"{LONGMOVE}/api/longmove?brief=1")
        if lm is None:
            return "长途移动读不到"
        if lm.get("phase") == "moving":
            return "长途移动在走"
        lp = self.http(f"{LONGMOVE}/api/loot")
        if lp is None:
            return "loot+ 读不到"
        if lp.get("hold"):
            return "loot+ 加锁中（舵手手动操作）"
        if lp.get("status") not in ("idle", "off", "yielded", None):   # yielded: it sends nothing meanwhile
            return f"loot+ {lp.get('status')}"
        if self.loot_mark is not None and (lp.get("summaries") or [None])[-1] == self.loot_mark and \
                self.clock() - self.calm_t < self.cfg["loot_wait_s"]:
            return "等 loot+ 拾完这场的尸体"
        return None

    def tick(self):
        """One step -> None to go on, or why grind stops."""
        now = self.clock()
        if (LOGS / "grind.stop").exists():
            return "停止文件"
        if self.parent.check():
            return "父进程已退出"
        if self.cfg["minutes"] and now - self.t0 >= self.cfg["minutes"] * 60:
            return f"运行满 {self.cfg['minutes']:g} 分钟"
        if now - self.xp_t >= self.cfg["xp_every_s"]:
            self.xp_line(now)
        if self.cfg["quest_targets"] and now - self.quest_t >= self.cfg["quest_s"]:
            self.read_quests(now)
        rec = self.read_record()
        self.last_rec = rec
        if rec is None:
            return self._wait("采集记录不新鲜")
        self.learn_zones(rec, now)
        try:
            self.learn_wet(rec, now)               # every tick (review-grind-water 3)
        except Exception as e:  # noqa: BLE001  never breaks the loop; said once
            self._wet_error("learn", e)
        ms = rec.get("members") or {}
        if self.center is None:
            p = (ms.get(self.main) or {}).get("pos")
            if not p:
                return self._wait("主力位置读不到")
            self.center = [float(p[0]), float(p[1])]
            self.log(center=self.center, why="启动时主力的位置")
        fight = core.fighting(rec)
        if self.state == "pulling":
            if fight:
                self._set("fight", now)
                self.calm_t = now
                self.fights += 1
                self.trouble = []
                self.log(fight="start", mob=self.mob)
                return None
            if now - self.t_state >= self.cfg["pull_s"]:
                try:
                    self.call(self.main, "stop_attack")
                except Exception as e:  # noqa: BLE001
                    self.log(error=f"stop_attack: {type(e).__name__}: {str(e)[:120]}")
                self.skip[self.mob["id"]] = now + self.cfg["skip_s"]
                self.log(pull="gave_up", mob=self.mob, after_s=round(now - self.t_state, 1))
                self._set("idle", now)
            return None
        if self.state == "fight":
            if fight:
                self.keep_mark(now)
                pr = (self.mob or {}).get("pair")
                t = core.fight_trouble(rec, self.main, self.cfg,
                                       expect=1 + (len(pr.get("pack") or [pr]) if pr else 0))   # what was pulled
                for x in t:
                    if x not in self.trouble:
                        self.trouble.append(x)
                        self.log(fight="trouble", what=x)
                if any(x.endswith("死了") for x in t):
                    return "有人死了：" + "、".join(x for x in t if x.endswith("死了"))
                self.calm_t = now
                return None
            if now - self.calm_t < 1.0:
                return None
            self.kills += 1
            if self.mark_t is not None and (self.mark_until or 0.0) < now + MARK_TAIL_S:
                self.mark_pull(now, until=now + MARK_TAIL_S)   # the regroup right after the fight is grind's too
            self.calm_t = now                # out of combat from here (calm_s, loot_wait_s count from it)
            lp = self.http(f"{LONGMOVE}/api/loot") or {}
            self.loot_mark = (lp.get("summaries") or [None])[-1]
            self.abnormal = self.abnormal + 1 if self.trouble else 0
            self.log(fight="end", mob=self.mob, s=round(now - self.t_state, 1), trouble=self.trouble or None,
                     abnormal_in_a_row=self.abnormal)
            self._set("idle", now)
            if self.abnormal >= self.cfg["abnormal_max"]:
                return f"连续 {self.abnormal} 场异常战斗（最近一场：{'、'.join(self.trouble)}）"
            return None
        if self.state == "moving":       # the long move takes the party to the next centre
            lm = self.http(f"{LONGMOVE}/api/longmove?brief=1") or {}
            if lm.get("phase") == "moving" or now - self.t_state < 3.0:
                return None
            mine, self.my_move = self.my_move, None   # its move is over: a later one to the same "to" is not ours
            mp = ((self.read_record() or {}).get("members", {}).get(self.main) or {}).get("pos")
            near = mp is not None and core.d2(mp, self.center) <= self.cfg["near_center_yd"]
            first, self.start_move = self.start_move, False
            nt = lm.get("near_target")
            # review-grind-centre-here 2, 3: grind's own move only (its "to"), and not a retreat's stop
            if (lm.get("phase") != "arrived" and not near and isinstance(nt, dict) and mp is not None
                    and len(mp) >= 2 and mine is not None and lm.get("to") in (None, mine)
                    and not lm.get("retreated")):
                # wow commander msg_38fe9cacc14f (17:03 Alterac, the 4th time today: the move stopped 85 yd short for
                # a fight / a crowd at the centre, "终点附近有怪(堆)", and grind ended): the main's spot is this
                # centre from now on; grind pulls from the edge there (alone_yd / pack-max as ever; rest first is
                # core.ready's as ever). review-grind-centre-here 1: this visit only; cfg["centers"] keeps the
                # configured spot, so a later visit walks to the camp again (no drift)
                old = list(self.center)
                self.center = [float(mp[0]), float(mp[1])]
                self.log(center="moved_here", center_n=self.ci + 1, old=old, new=self.center,
                         left_yd=nt.get("left_yd"), why=lm.get("why"),
                         text=f"中心改为当前位置 ({self.center[0]:.0f}, {self.center[1]:.0f})：{lm.get('why')}")
                near = True
            if lm.get("phase") == "arrived" or near:   # a stop beside it (a fight 3 yd off: "终点附近有怪") is there
                mm = (self.read_record() or {}).get("members", {}).get(self.main) or {}
                if first:
                    self.log(move_to_center="arrived", at=self.center, main=mp)
                    if mm.get("swimming"):
                        return f"走到中心 ({self.center[0]:g}, {self.center[1]:g}) 时主力在游泳：中心在水里，换一个岸上的中心"
                self.moved_fail = 0
                self.log(center="arrived", center_n=self.ci + 1, at=self.center,
                         **({} if lm.get("phase") == "arrived" else {"stopped_near": lm.get("why")}))
                self.z_check(mp)
            elif first:
                self.log(move_to_center="not_arrived", why=lm.get("why"), phase=lm.get("phase"))
                return f"没走到中心 ({self.center[0]:g}, {self.center[1]:g})：{lm.get('why') or lm.get('phase')}"
            else:
                self.moved_fail += 1
                self.log(center="not_arrived", center_n=self.ci + 1, why=lm.get("why"), phase=lm.get("phase"))
                if self.moved_fail >= max(2, len(self.cfg["centers"])):
                    return f"连续 {self.moved_fail} 次没走到下一个中心点（{lm.get('why')}）"
            self.empty_t = None
            self._set("idle", now)
            return None
        # idle
        if fight:
            self.calm_t = now                # someone else's fight (a mob came): the guards fight it
            return self._wait("在战斗（不是 grind 拉的）")
        if now - self.calm_t < self.cfg["calm_s"]:
            return self._wait("战后等一下（loot+ 先拾取）")
        b = self.blocked()
        if b:
            return self._wait(b)
        r = core.ready(rec, self.main, self.cfg)
        if r:
            return self._wait(r)
        if self.first_go:
            self.first_go = False
            mm = ms.get(self.main) or {}
            mp = mm.get("pos")
            if mp and core.d2(mp, self.center) > self.cfg["radius_yd"]:
                return self.move_to_center(now, mm, mp)
        self.skip = {k: v for k, v in self.skip.items() if v > now}
        pairs = self.empty_t is not None and now - self.empty_t >= core.PAIR_AFTER_S   # msg_79054a65455f
        wet = () if self.cfg.get("water_ok") else self.wet_points(now, rec)   # msg_0b6b1de2af6c
        mob, why = core.pick(rec, self.main, self.cfg, self.center, set(self.skip), self.zones, pairs=pairs, wet=wet)
        if mob is None:
            self.empty_t = now if self.empty_t is None else self.empty_t
            if self.cfg["centers"] and now - self.empty_t >= self.cfg["empty_s"]:
                return self.next_center(now, why)
            # why names the missing targets and counts the mobs each rule left out: the counts change every tick, so
            # a line when the rest changes, else every EMPTY_LOG_S (with how long nothing was found)
            key = why.split("；视野里的怪")[0].split("：视野里的怪")[0]
            if key != self.empty_key or now - self.empty_log_t >= EMPTY_LOG_S:
                self.empty_key, self.empty_log_t, self.why_wait = key, now, why
                self.log(wait=why, no_target_s=round(now - self.empty_t))
            return None
        waited = round(now - self.empty_t, 1) if self.empty_t is not None else None
        self.empty_t = None
        self.mark_pull(now)                 # loot+ reads it: the main walking there is grind's (no yield)
        try:
            self.call(self.main, "attack", target=str(mob["id"]))
        except Exception as e:  # noqa: BLE001
            self.skip[mob["id"]] = now + 30.0
            self.log(error=f"attack: {type(e).__name__}: {str(e)[:160]}", mob=mob.get("name"))
            return None
        self.pulls += 1
        self.mob = {"id": mob["id"], "name": mob.get("name"), "level": mob.get("level"),
                    "pos": [round(c, 1) for c in mob["pos"][:3]]}
        self.why_wait = None
        if mob.get("pair"):
            pr = mob["pair"]
            self.mob["pair"] = pr
            mp_ = (rec.get("members", {}).get(self.main) or {}).get("pos")
            self.log(pull_pair=[{"name": mob.get("name"), "level": mob.get("level"),
                                 "yd": round(core.d2(mp_, mob["pos"]), 1) if mp_ else None}]
                     + [{"name": x["name"], "level": x["level"],
                         "yd": round(core.d2(mp_, x["pos"]), 1) if mp_ else None} for x in (pr.get("pack") or [pr])],
                     apart_yd=pr["yd"], waited_s=waited)
        self.log(pull="attack", mob=self.mob, why=why)
        self._set("pulling", now)
        return None

    def move_to_center(self, now, mm, mp):
        """grind's start with the main farther than radius_yd from the centre: in the water (the long move's memory)
        -> grind ends; else the long move walks the party there (one move_to_center line), not getting there ends
        grind too (state moving, start_move)."""
        d = core.d2(mp, self.center)
        cs = self.cfg.get("centers") or []
        if cs:
            m, x, y, z = cs[0]
        else:
            m, (x, y), z = mm.get("map", 0), self.center, float(mp[2]) if len(mp) > 2 and mp[2] is not None else 0.0
        wid = self.in_water(int(m), [x, y])
        if wid is not None:
            self.log(move_to_center="refused", center=[x, y], map=m, why=f"中心在水里（水下记忆第 {wid} 处）")
            return f"中心 ({x:g}, {y:g}) 在水里（长途移动的水下记忆第 {wid} 处 {WATER_YD:g} 码内）：换一个岸上的中心"
        to = f"{int(m)}:{x:g},{y:g},{z:g}"
        body = self.start_body(to)
        r = self.post(f"{LONGMOVE}/api/longmove/start", body) or {}
        self.log(move_to_center="start", to=to, from_yd=round(d), radius_yd=self.cfg["radius_yd"], ok=r.get("ok"),
                 error=r.get("error"))
        if not r.get("ok"):
            return f"主力离中心 {d:.0f} 码（半径 {self.cfg['radius_yd']:g}），长途移动去不了中心：{r.get('error')}"
        self.my_move = to
        self.ci, self.start_move, self.empty_t = 0, True, None
        self._set("moving", now)
        return None

    def own_targets_ignored(self):
        """wow commander msg_baf7804a09c9 (10:12-10:13 Badlands: the long move refused the centre move twice for grind's
        own targets, the Shadowforge Tunnelers L36 in a group, and grind stopped): the target names (--targets, the
        quest targets) whose every mob in view is a normal creature at most the main's level + 1 -> the long move's
        ignore_danger for grind's own moves; elites, rares, other mobs: its danger check as before. A target name not
        in view (msg_0b88be0bd567) is judged from the long move's danger memory on the main's map: every entry a normal,
        non-NPC, non-guard creature at most the main's level + 1. In-view names first, then memory names, at most 10."""
        rec = getattr(self, "last_rec", None) or {}
        names = {str(x).strip().lower() for x in self.cfg.get("targets") or [] if str(x).strip()} \
            | set(self.cfg.get("_quest") or ())
        lv = ((rec.get("members") or {}).get(self.main) or {}).get("level")
        if not names or not isinstance(lv, (int, float)):
            return [str(x).strip() for x in self.cfg.get("elite_ok") or [] if str(x).strip()][:10]
        seen, shown = {}, {}
        for m in core.alive_mobs(rec.get("mobs")):
            n = str(m.get("name") or "").lower()
            if n in names:
                ok = (str(m.get("rank") or "normal").lower() not in core.BIG and m.get("kind") in (None, "creature")
                      and isinstance(m.get("level"), (int, float)) and m["level"] <= lv + 1)
                seen[n] = seen.get(n, True) and ok
                shown.setdefault(n, str(m.get("name")))
        out = sorted(shown[n] for n, v in seen.items() if v)
        # wow commander msg_0b88be0bd567 (16:36 Alterac: grind's centre move 187 yd out had no Argus Shadow Mage in
        # view, passed no ignore_danger, and the long move stopped 68 yd from them): a target name not in view
        # counts from the long move's danger memory instead (review-ignore-memory 1, 4, 5: the main's map only, names
        # lower-cased, a list only). The ones in view decide as before and come first under the cap (review 2).
        rest = names - set(seen)
        if rest:
            mp = ((rec.get("members") or {}).get(self.main) or {}).get("map")
            mem = self.http(f"{LONGMOVE}/api/longmove/danger")
            mobs = mem.get("mobs") if isinstance(mem, dict) else None
            known, shown = {}, {}
            for e in mobs if isinstance(mobs, list) else []:
                if not isinstance(e, dict):
                    continue
                n = str(e.get("name") or "").lower()
                if n not in rest or (mp is not None and e.get("map") is not None and e.get("map") != mp):
                    continue
                ok = (str(e.get("rank") or "normal").lower() not in core.BIG and not e.get("npc")
                      and not e.get("guard") and isinstance(e.get("level"), (int, float)) and e["level"] <= lv + 1)
                known[n] = known.get(n, True) and ok
                shown.setdefault(n, str(e.get("name")))
            out += sorted(shown[n] for n, v in known.items() if v)
        # msg_9e4a4e5dc2e3: the --elite-ok names, chosen by the executor, pass too (after the others under the cap)
        for x in self.cfg.get("elite_ok") or []:
            if str(x).strip() and str(x).strip().lower() not in {o.lower() for o in out}:
                out.append(str(x).strip())
        return out[:10]   # longmove's MAX_IGNORE

    def start_body(self, to):
        """The long move's start for grind's own walk: brief, near_fight_yd, its own targets as ignore_danger."""
        body = {"to": to, "brief": True, "near_fight_yd": NEAR_FIGHT_YD}
        ign = self.own_targets_ignored()
        if ign:
            # review-ignore 1: the mobs in view too (09:55:18 its centre move stopped mid-walk for a crowd of its own
            # Darkweavers in view; ignore_danger alone covers the long move's danger memory only)
            body["ignore_danger"], body["ignore_danger_in_view"] = ign, True
        return body

    def next_center(self, now, why):
        """This centre ran dry: the long move walks the party to the next one of cfg["centers"] (state moving)."""
        return self.go_center((self.ci + 1) % len(self.cfg["centers"]), now, why)

    def go_center(self, i, now, why):
        """The long move walks the party to cfg["centers"][i] (state moving); grind picks round it from then."""
        cs = self.cfg["centers"]
        if len(cs) == 1:
            # review-ignore 4: the only centre ran dry and the party stands at it: no walk back to it; twice -> stop
            # (before: the long move's refusal stopped grind there as a side effect)
            mp = core._pos(((getattr(self, "last_rec", None) or {}).get("members") or {}).get(self.main) or {})
            if mp is not None and core.d2(mp, [float(cs[0][1]), float(cs[0][2])]) <= self.cfg["radius_yd"]:
                self.moved_fail += 1
                self.log(center="stay", center_n=1, why=why, empty_rounds=self.moved_fail)
                if self.moved_fail >= 2:
                    return f"唯一的中心点连续 {self.moved_fail} 次没有能拉的怪（{why}）"
                self.empty_t = now
                return None
        self.ci = i
        m, x, y, z = cs[self.ci]
        self.center = [float(x), float(y)]
        to = f"{int(m)}:{x:g},{y:g},{z:g}"
        body = self.start_body(to)
        r = self.post(f"{LONGMOVE}/api/longmove/start", body) or {}
        self.log(center="move", center_n=self.ci + 1, to=to, why=why, ok=r.get("ok"), error=r.get("error"),
                 ignore_danger=body.get("ignore_danger"))
        if not r.get("ok"):
            self.moved_fail += 1
            if self.moved_fail >= max(2, len(cs)):
                return f"连续 {self.moved_fail} 次去不了下一个中心点（{r.get('error')}）"
            self.empty_t = now                 # try the one after in empty_s
            return None
        self.my_move = to
        self.empty_t = None
        self._set("moving", now)
        return None

    def stop_my_move(self):
        """grind's end (wow commander msg_99ecea5d7eac: 2026-12-14 02:46:36 grind stopped, the move it had started at
        02:46:11 walked on and gathered members who had hearthed to Booty Bay, 2,765 yd off): the long move moving to
        the "to" grind itself started -> one POST /api/longmove/stop (a stop_move line); another's move, or none
        moving: nothing. -> True when it sent the stop."""
        if not self.my_move:
            return False
        try:
            lm = self.http(f"{LONGMOVE}/api/longmove?brief=1") or {}
        except Exception as e:  # noqa: BLE001  not known: not stopped
            self.log(stop_move="unknown", to=self.my_move, error=f"{type(e).__name__}: {str(e)[:120]}")
            return False
        if lm.get("phase") != "moving" or lm.get("to") != self.my_move:
            return False
        r = self.post(f"{LONGMOVE}/api/longmove/stop", {}) or {}
        self.log(stop_move="sent", to=self.my_move, ok=r.get("ok"), phase=r.get("phase"), error=r.get("error"))
        return True

    def z_check(self, mp):
        """After a centre move (wow commander 2026-12-13 msg_2980f8a1cbf3): the main more than center_dz_yd above /
        below the centre's z -> a warning line (center z_far, dz), nothing else (the long move's own heading check
        stops a walk that climbs away). A centre z of 0 is a z left out: no check."""
        if not self.cfg.get("centers"):
            return None                         # --center x,y: no z given
        z = float(self.cfg["centers"][self.ci][3])
        if mp is None or len(mp) < 3 or mp[2] is None or z == 0:
            return None
        dz = float(mp[2]) - z
        if abs(dz) > self.cfg["center_dz_yd"]:
            self.log(center="z_far", center_n=self.ci + 1, center_z=z, main_z=round(float(mp[2]), 1),
                     dz=round(dz, 1), warning=f"到了第 {self.ci + 1} 个中心点附近，但主力 z {float(mp[2]):.0f}，中心点 z "
                                              f"{z:.0f}，差 {abs(dz):.0f} 码（超过 {self.cfg['center_dz_yd']:g}）：可能走到了"
                                              f"{'上面' if dz > 0 else '下面'}的一层")
        return dz

    def read_quests(self, now):
        """The five's quest logs (quest_log) -> self.quest (core.quest_targets), cfg["_quest"] for pick; a line when the
        names change. A member whose read fails keeps nothing (the next read in quest_s)."""
        self.quest_t = now
        logs = {}
        for n in self.members:
            try:
                logs[n] = self.call(n, "quest_log")
            except Exception as e:  # noqa: BLE001
                self.log(error=f"quest_log {n}: {type(e).__name__}: {str(e)[:120]}")
        root = self.lootplus_root or ROOT
        try:
            drops = json.loads((root / "data" / "lootplus" / "drops.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            drops = {}
        names = {}
        try:
            for line in (root / "logs" / "lootplus.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
                if '"entry"' not in line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                for c in [r] + list(r.get("corpses") or []):
                    nm, en = c.get("corpse") or c.get("name"), c.get("entry")
                    if isinstance(nm, str) and en is not None:
                        names[str(en)] = nm
        except OSError:
            pass
        q = core.quest_targets(logs, drops, names)
        if self.here_zone is None:            # the first read comes before any record: the zone from one now
            rec = self.read_record() or {}
            z = ((rec.get("members") or {}).get(self.main) or {}).get("zone")
            self.here_zone = z if isinstance(z, str) and z else None
        q, dropped = core.zone_filter(q, self.mob_zones, self.here_zone)   # msg_1b34a830e981
        if set(q) != set(self.quest) or dropped != self.quest_dropped:
            self.log(quest_targets=sorted(q), why=q, **({"other_zones": dropped, "zone": self.here_zone}
                                                         if dropped else {}))
            self.log_drop_modes(root)
        self.quest, self.quest_dropped = q, dropped
        self.cfg["_quest"] = sorted(q)

    def log_drop_modes(self, root):
        """One drop_mode line: each open collect objective's drop mode as loot+ saw it (lootplus.dropmode; wow
        commander 2026-12-12: one per corpse items only for 1-2 members)."""
        try:
            from lootplus import dropmode
            rows = dropmode.report(root)
        except Exception as e:  # noqa: BLE001
            self.log(error=f"drop_mode: {type(e).__name__}: {str(e)[:120]}")
            return
        self.log(drop_mode=[{"item": r["item"], "name": r["name"], "mode": r["mode"], "need": len(r["need"]),
                             "why": r["why"]} for r in rows if r["kinds"]])

    def mark_pull(self, now, until=None):
        """data/grind/pull.json {member, t, until}: lootplus/runner.py _grind_pulls treats the main's walk to the
        mob as grind's own, not someone else moving him (wow commander 2026-12-12). until: the pull's pull_s + 5 s;
        a fight going on keeps it MARK_TAIL_S ahead (keep_mark; its t stays the pull's)."""
        p = self.pull_mark or (ROOT / "data" / "grind" / "pull.json")
        if until is None:
            self.mark_t, until = now, now + self.cfg["pull_s"] + 5.0
        self.mark_until = until
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(p.name + ".tmp")
            tmp.write_text(json.dumps({"member": self.main, "t": round(self.mark_t, 2),
                                       "until": round(until, 2)}), encoding="utf-8")
            tmp.replace(p)
        except OSError as e:
            self.log(error=f"pull mark: {e}")

    def keep_mark(self, now):
        """The fight goes on (or just ended): the mark holds MARK_TAIL_S past now (wow commander 2026-12-13
        msg_7fd0c11ec4a3: 13:50:48 a pull, an add at 13:51:04, a 22 s fight; at 13:51:11 Owenblade's guard went for the
        add, 4.4 s after the fixed 20 s ran out loot+ saw him moved by someone else, Y3 for 30 s). Written only when
        less than MARK_TAIL_S / 2 is left, a fight keeps it alive without a write every tick."""
        if self.mark_t is None or (self.mark_until or 0.0) - now >= MARK_TAIL_S / 2:
            return
        self.mark_pull(now, until=now + MARK_TAIL_S)

    def _set(self, state, now):
        self.state, self.t_state = state, now

    def _wait(self, why):
        if why != self.why_wait:      # a line only when the reason changes
            self.why_wait = why
            self.log(wait=why)
        return None

    def run(self):
        self.log(started=True, cfg=self.cfg, center=self.center, pid=os.getpid())
        self.xp_line(self.clock())
        why = None
        try:
            while why is None:
                try:
                    why = self.tick()
                except Exception as e:  # noqa: BLE001  one bad tick never kills the loop
                    self.log(error=f"tick: {type(e).__name__}: {str(e)[:200]}")
                if why is None:
                    self.sleep(1.0)
        except KeyboardInterrupt:
            why = "Ctrl+C"
        if self.state == "pulling":
            try:
                self.call(self.main, "stop_attack")
            except Exception:  # noqa: BLE001
                pass
        try:
            self.stop_my_move()      # first: the xp line below makes five game calls (review-grind-stopmove 2)
        except Exception:  # noqa: BLE001
            pass
        try:
            self.xp_line(self.clock(), final=True)
        except Exception:  # noqa: BLE001
            pass
        try:
            self._save_wet(self.clock(), force=True)   # review-grind-water2 item 2: the newest points too
        except Exception:  # noqa: BLE001
            pass
        self.log(stopped=why, pulls=self.pulls, fights=self.fights, kills=self.kills)
        self.tell(f"grind 停了：{why}（拉 {self.pulls} 只，打完 {self.kills} 场）")
        return why

    def tell(self, text):
        for role in self.notify_roles:
            try:
                r = self.notify_http("grind", text, role=role, subject="grind 停了")
                self.log(notify=role, ok=bool((r or {}).get("ok")), to=(r or {}).get("to"), error=(r or {}).get("error"))
            except Exception as e:  # noqa: BLE001
                self.log(notify=role, ok=False, error=f"{type(e).__name__}: {str(e)[:120]}")
        if not self.notify:
            return
        try:
            subprocess.run([ORCA, "orchestration", "send", "--to", self.notify, "--type", "status",
                            "--subject", "grind 停了", "--body", text], timeout=10, capture_output=True)
        except Exception:  # noqa: BLE001
            pass


def seed_mob_zones(path, zones=None):
    """msg_1b34a830e981: {mob name (lower case): [zones]} from a grind log's pull / fight lines (the mob's point; the
    map: the session's, from its centre moves "M:x,y,z", else 0), each point's zone by the zone rectangles
    (collector.mapcoord, the smallest rectangle first). Nothing readable: {}."""
    try:
        if zones is None:
            from collector.mapcoord import Zones
            zones = Zones()
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, ValueError, ImportError):
        return {}
    out, map_ = {}, 0
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        to = r.get("to") if isinstance(r.get("to"), str) else None
        if r.get("started"):
            cs = (r.get("cfg") or {}).get("centers") or []
            map_ = int(cs[0][0]) if cs and isinstance(cs[0], list) and cs[0] else 0
        elif to and ":" in to and (r.get("center") == "move" or r.get("move_to_center") == "start"):
            try:
                map_ = int(to.split(":", 1)[0])
            except ValueError:
                pass
        m = r.get("mob") if isinstance(r.get("mob"), dict) else None
        if not m or not m.get("name") or not isinstance(m.get("pos"), list) or len(m["pos"]) < 2:
            continue
        try:
            hit = zones.to_pct(map_, float(m["pos"][0]), float(m["pos"][1]))
        except (TypeError, ValueError):
            continue
        if hit:
            z = hit[0]["zone"]
            lst = out.setdefault(str(m["name"]).strip().lower(), [])
            if z not in lst:
                lst.append(z)
    _seed_corpses(out, zones, Path(path).parent)
    return out


def _iso(t):
    try:
        import datetime
        return datetime.datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def _seed_corpses(out, zones, logs, near_s=120.0):
    """seed_mob_zones' second source: loot+'s corpse lines (name, time) placed where the long move's main stood
    nearest in time (its lines' "at", within near_s; the map of its last start "M:..."), that point's zone."""
    import bisect
    pts = []
    map_ = 0
    try:
        for line in (logs / "longmove.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            to = r.get("to") if isinstance(r.get("to"), str) else None
            if r.get("event") == "start" and to and ":" in to and to.split(":", 1)[0].isdigit():
                map_ = int(to.split(":", 1)[0])
            at, t = r.get("at"), _iso(r.get("t"))
            if t is not None and isinstance(at, list) and len(at) >= 2:
                pts.append((t, map_, float(at[0]), float(at[1])))
        corpses = [json.loads(x) for x in (logs / "lootplus.jsonl").read_text(encoding="utf-8", errors="replace")
                   .splitlines() if '"corpse"' in x]
    except (OSError, ValueError):
        return
    pts.sort()
    ts = [p[0] for p in pts]
    for r in corpses:
        name, t = r.get("corpse"), _iso(r.get("t"))
        if r.get("loot") != "corpse" or not isinstance(name, str) or t is None or not pts:
            continue
        k = bisect.bisect_left(ts, t)
        best = min((pts[i] for i in (k - 1, k) if 0 <= i < len(pts)), key=lambda p: abs(p[0] - t))
        if abs(best[0] - t) > near_s:
            continue
        hit = zones.to_pct(best[1], best[2], best[3])
        if hit:
            lst = out.setdefault(name.strip().lower(), [])
            if hit[0]["zone"] not in lst:
                lst.append(hit[0]["zone"])


def running_pid():
    try:
        pid = int((LOGS / "grind.pid").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return None
    return pid if pid != os.getpid() and pid_alive(pid) else None
