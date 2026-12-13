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
ZONES = ROOT / "data" / "longmove" / "zones.json"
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
                 lootplus_root=None, post=post_json, sheep=None):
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
        self.lootplus_root = lootplus_root
        self.post = post
        self.ci = 0                # the centre of cfg["centers"] now
        self.empty_t = None        # no mob to pick since
        self.moved_fail = 0        # centre moves in a row that did not arrive
        cs = self.cfg.get("centers") or []
        if cs and self.center is None:
            self.center = [float(cs[0][1]), float(cs[0][2])]
        self.first_go = bool(cs)   # the first ready tick: the main far from centres[0] -> the long move walks there
        self.quest_t, self.quest = -1e9, {}   # quest_targets() of the last read (name -> why)
        self.loot_mark = None    # loot+'s last summary when a fight ended: wait for a newer one (loot_wait_s)
        self.sheep = sheep or live_sheep   # -> {mob id: until} of the live guards' sheep marks

    # ---- io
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
        if rec is None:
            return self._wait("采集记录不新鲜")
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
                t = core.fight_trouble(rec, self.main, self.cfg)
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
            mp = ((self.read_record() or {}).get("members", {}).get(self.main) or {}).get("pos")
            near = mp is not None and core.d2(mp, self.center) <= self.cfg["near_center_yd"]
            if lm.get("phase") == "arrived" or near:   # a stop beside it (a fight 3 yd off: "终点附近有怪") is there
                self.moved_fail = 0
                self.log(center="arrived", center_n=self.ci + 1, at=self.center,
                         **({} if lm.get("phase") == "arrived" else {"stopped_near": lm.get("why")}))
                self.z_check(mp)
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
            mp = (ms.get(self.main) or {}).get("pos")
            if mp and core.d2(mp, self.center) > self.cfg["near_center_yd"]:
                return self.go_center(0, now, f"启动时主力离第一个中心 {core.d2(mp, self.center):.0f} 码")
        self.skip = {k: v for k, v in self.skip.items() if v > now}
        mob, why = core.pick(rec, self.main, self.cfg, self.center, set(self.skip), self.zones)
        if mob is None:
            self.empty_t = now if self.empty_t is None else self.empty_t
            if self.cfg["centers"] and now - self.empty_t >= self.cfg["empty_s"]:
                return self.next_center(now, why)
            return self._wait(why)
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
        self.log(pull="attack", mob=self.mob, why=why)
        self._set("pulling", now)
        return None

    def next_center(self, now, why):
        """This centre ran dry: the long move walks the party to the next one of cfg["centers"] (state moving)."""
        return self.go_center((self.ci + 1) % len(self.cfg["centers"]), now, why)

    def go_center(self, i, now, why):
        """The long move walks the party to cfg["centers"][i] (state moving); grind picks round it from then."""
        cs = self.cfg["centers"]
        self.ci = i
        m, x, y, z = cs[self.ci]
        self.center = [float(x), float(y)]
        to = f"{int(m)}:{x:g},{y:g},{z:g}"
        r = self.post(f"{LONGMOVE}/api/longmove/start", {"to": to, "brief": True}) or {}
        self.log(center="move", center_n=self.ci + 1, to=to, why=why, ok=r.get("ok"), error=r.get("error"))
        if not r.get("ok"):
            self.moved_fail += 1
            if self.moved_fail >= max(2, len(cs)):
                return f"连续 {self.moved_fail} 次去不了下一个中心点（{r.get('error')}）"
            self.empty_t = now                 # try the one after in empty_s
            return None
        self.empty_t = None
        self._set("moving", now)
        return None

    def z_check(self, mp):
        """After a centre move (wow commander 2026-12-13 msg_2980f8a1cbf3): the main more than center_dz_yd above /
        below the centre's z -> a warning line (center z_far, dz), nothing else (the long move's own heading check
        stops a walk that climbs away). A centre z of 0 is a z left out: no check."""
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
        if set(q) != set(self.quest):
            self.log(quest_targets=sorted(q), why=q)
            self.log_drop_modes(root)
        self.quest = q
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

    def mark_pull(self, now):
        """data/grind/pull.json {member, t, until}: lootplus/runner.py _grind_pulls treats the main's walk to the
        mob as grind's own, not someone else moving him (wow commander 2026-12-12)."""
        p = self.pull_mark or (ROOT / "data" / "grind" / "pull.json")
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(p.name + ".tmp")
            tmp.write_text(json.dumps({"member": self.main, "t": round(now, 2),
                                       "until": round(now + self.cfg["pull_s"] + 5.0, 2)}), encoding="utf-8")
            tmp.replace(p)
        except OSError as e:
            self.log(error=f"pull mark: {e}")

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
            self.xp_line(self.clock(), final=True)
        except Exception:  # noqa: BLE001
            pass
        self.log(stopped=why, pulls=self.pulls, fights=self.fights, kills=self.kills)
        self.tell(f"grind 停了：{why}（拉 {self.pulls} 只，打完 {self.kills} 场）")
        return why

    def tell(self, text):
        if not self.notify:
            return
        try:
            subprocess.run([ORCA, "orchestration", "send", "--to", self.notify, "--type", "status",
                            "--subject", "grind 停了", "--body", text], timeout=10, capture_output=True)
        except Exception:  # noqa: BLE001
            pass


def running_pid():
    try:
        pid = int((LOGS / "grind.pid").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return None
    return pid if pid != os.getpid() and pid_alive(pid) else None
