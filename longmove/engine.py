"""The long move's decisions: one tick a second, at most one order per character per tick.

A move = the route module's plan (route/service.py RouteService.route, from the main to the destination) walked
segment by segment:
  walk   the main (the party's main from module 2, normally Owentank) walks; the other living members are told to
         follow it (server follow, again when one is farther than follow_yd, at most every follow_every_s). The
         main's own walk: path_plan from where it stands to the segment's end, then move_to a point step_yd ahead
         along those checkpoints (swim_step_yd while it swims), the next one when it is within reach_yd of the last.
         One move_to walks at most ~150 yd (server rule), so a short step also bounds how far the main runs on
         after a fight starts. truncated: walk to its end and plan again; partial short of the end, portal, too_long,
         no_path, shortcut: stop and hand back (user principle: unknown terrain goes to the model).
  fly    a flight master seen near the main (collector sightings, role flightmaster) -> every member walks to it
         -> flight_map for each (the destination must be listed: each character discovers its own nodes) -> fly for
         each -> wait until all have taken off and landed. One hop per segment (the plan gives one per flight path).
  boat / link / hearth   not in v1: stop with the segment's how, the agent does that one and starts again.

Pauses (the main gets no new step; the guards decide as usual):
  - the party fights: module 2's travel state released / fight, or a member in combat / attacked while that state
    is not hold. In a hold (user rule 赶路不还手: attacked while travelling, every hp >= 50 %, few normal mobs) the walk
    goes on, that is what the hold is for. On entering the pause the main is stopped once (move_to where it
    stands), so it does not walk its step on into the fight;
  - the big retreat (module 2) runs; a member on a flight / transport outside a fly segment;
  - a member farther than group_yd from the main (the main waits; straggle_max_s -> stop);
  - after a fight: calm_s without one, then rest while a living member is below rest_hp_pct or the healer below
    rest_mana_pct, at most rest_max_s; then the walk is planned again from where the main stands.
Stops: a member not alive, the main changed, a stuck main (moved < stuck_yd in stuck_s, max_strikes times, each
strike plans again), a straggler, a failed call, a step the v1 does not do, or a stop request.

Everything outside comes through `deps` (live.py in the app, fakes in the tests): view(), call(member, tool, **a),
plan(req), flight_masters(member), clock(), log(event)."""
import math

ALIVE = "alive"


def d3(a, b):
    return math.dist(a[:3], b[:3])


def d2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def pt(p):
    """{x, y, z} or [x, y, z] -> [x, y, z] floats, else None."""
    if isinstance(p, dict) and all(isinstance(p.get(k), (int, float)) for k in ("x", "y", "z")):
        return [float(p["x"]), float(p["y"]), float(p["z"])]
    if isinstance(p, (list, tuple)) and len(p) >= 3 and all(isinstance(v, (int, float)) for v in p[:3]):
        return [float(v) for v in p[:3]]
    return None


def lerp(a, b, f):
    return [a[i] + (b[i] - a[i]) * f for i in range(3)]


def r1(p):
    return [round(v, 1) for v in p] if p else None


def node_ids(answer):
    """The node ids in a flight_map answer (every int under a key node / node_id / id, any depth)."""
    out = set()

    def walk(x):
        if isinstance(x, dict):
            for k in ("node", "node_id", "id"):
                v = x.get(k)
                if isinstance(v, int) and not isinstance(v, bool):
                    out.add(v)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(answer)
    return out


class Walker:
    def __init__(self, deps, cfg):
        self.deps, self.cfg = deps, cfg
        self.phase = "idle"          # idle / moving / arrived / stopped
        self.why = None              # the last stop / arrival / wait reason, for the page
        self.wait = None             # None or (key, text): fight / retreat / transport / rest / group / stale / ...
        self.req = None
        self.plan = None
        self.segments = []
        self.seg_i = 0
        self.main = None
        self.events = []
        self.w = None                # the walk segment's state
        self.f = None                # the fly segment's state
        self.follow_t = {}
        self.calm_since = None
        self.rest_since = None
        self.far_since = None
        self.hit_since = None        # a member hit while module 2 still says travelling: since when (hold_grace_s)
        self.t0 = None

    # --- outside -------------------------------------------------------------------------------------------------
    def log(self, event, **kw):
        e = {"event": event, "t": round(self.deps.clock(), 2), **kw}
        self.events.append(e)
        del self.events[:-int(self.cfg["events_kept"])]
        try:
            self.deps.log(e)
        except Exception:  # noqa: BLE001  a log line never changes a move
            pass

    def state(self):
        seg = self.segments[self.seg_i] if self.phase == "moving" and self.seg_i < len(self.segments) else None
        return {"phase": self.phase, "why": self.why, "wait": self.wait[1] if self.wait else None,
                "wait_key": self.wait[0] if self.wait else None, "to": (self.req or {}).get("to"),
                "main": self.main, "segment": seg_brief(seg, self.seg_i) if seg else None,
                "segments": [seg_brief(s, i) for i, s in enumerate(self.segments)],
                "fly_stage": (self.f or {}).get("stage"), "strikes": (self.w or {}).get("strikes"),
                "since": self.t0, "events": list(self.events[-20:]),
                "warnings": (self.plan or {}).get("warnings") or []}

    # --- requests ------------------------------------------------------------------------------------------------
    def make_plan(self, to, frm=None):
        """The route plan from the main (or frm) to `to`, nothing moves. -> the route answer (ok false on errors)."""
        v = self.deps.view()
        main = (v or {}).get("main")
        if not frm and not main:
            return {"ok": False, "error": "没有主力（module 2 的 main 为空）：不知道从谁出发"}
        req = {"from": frm or f"char:{main}", "to": to, "char": main}
        try:
            return self.deps.plan(req)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"规划失败：{str(e)[:200]}"}

    def start(self, to):
        if self.phase == "moving":
            return {"ok": False, "error": "已经在长途移动中，先停止"}
        v = self.deps.view()
        if not v or not v.get("main"):
            return {"ok": False, "error": "没有主力（module 2 的 main 为空），不能出发"}
        main = v["main"]
        mm = (v.get("members") or {}).get(main) or {}
        if mm.get("map") not in (0, 1):
            return {"ok": False, "error": f"{main} 不在大陆地图上（map {mm.get('map')}）：v1 不在副本里长途移动"}
        plan = self.make_plan(to)
        if not plan.get("ok"):
            return plan
        self.req, self.plan, self.main = {"to": to}, plan, main
        self.segments = list(plan.get("segments") or [])
        self.seg_i, self.phase, self.why, self.wait = 0, "moving", None, None
        self.w = self.f = None
        self.follow_t, self.calm_since, self.rest_since, self.far_since = {}, None, None, None
        self.t0 = self.deps.clock()
        self.log("start", to=to, main=main, segments=[seg_brief(s, i) for i, s in enumerate(self.segments)],
                 total_s=plan.get("total_s"), warnings=plan.get("warnings"))
        self._begin_segment()
        return {"ok": True, "plan": plan}

    def stop(self, why="停止（请求）"):
        if self.phase != "moving":
            return {"ok": True, "phase": self.phase}
        self._halt_main()
        self._end("stopped", why)
        return {"ok": True, "phase": self.phase}

    # --- the tick ------------------------------------------------------------------------------------------------
    def tick(self):
        if self.phase != "moving":
            return
        c, now = self.cfg, self.deps.clock()
        v = self.deps.view()
        if not v or now - float(v.get("ts") or 0) > c["snapshot_max_age_s"]:
            return self._wait("stale", "采集的快照不新鲜，等待")
        mem = v.get("members") or {}
        gone = [n for n, m in mem.items() if m.get("life") != ALIVE]
        if gone:
            return self._stop("、".join(f"{n}（{mem[n].get('life')}）" for n in gone) + " 不是活着的状态")
        if v.get("main") != self.main:
            return self._stop(f"主力从 {self.main} 变成了 {v.get('main')}")
        mp = pt((mem.get(self.main) or {}).get("pos"))
        if mp is None:
            return self._wait("stale", f"{self.main} 的位置不知道")
        seg = self.segments[self.seg_i]
        if seg.get("kind") == "fly" and self.f and self.f["stage"] in ("fly", "air"):
            return self._fly(v, mem, mp, seg, now)    # in the air nothing pauses it
        why = self._pause_reason(v, mem, seg)
        if why:
            if not self.wait or self.wait[0] != why[0]:
                self.log("pause", key=why[0], why=why[1])
                if why[0] == "fight":
                    self._halt_main(mp)
            self.wait, self.calm_since = why, None
            if self.w:
                self.w["hist"] = []
            return
        if self.wait and self.wait[0] in ("fight", "retreat", "transport"):
            if self.calm_since is None:
                self.calm_since = now
                return
            if now - self.calm_since < c["calm_s"]:
                return
            self.wait, self.rest_since = ("rest", "战斗结束，休息"), now
            self.log("calm")
        if self.wait and self.wait[0] == "rest":
            low = self._low(mem)
            if low and now - self.rest_since < c["rest_max_s"]:
                self.wait = ("rest", "休息：" + "、".join(low))
                return
            self.log("resume", rested_s=round(now - self.rest_since, 1), still_low=low or None)
            self.wait = None
            if self.w:
                self.w["path"] = None          # it moved during the fight: plan the walk again from here
                self.w["hist"] = []
        if seg.get("kind") == "walk":
            return self._walk(v, mem, mp, seg, now)
        if seg.get("kind") == "fly":
            return self._fly(v, mem, mp, seg, now)
        return self._stop(f"第 {seg.get('n')} 段是{KIND_ZH.get(seg.get('kind'), seg.get('kind'))}，v1 不会做："
                          f"{seg.get('how') or ''}。手动完成这一段后，从新位置再出发")

    # --- pieces --------------------------------------------------------------------------------------------------
    def _pause_reason(self, v, mem, seg):
        if v.get("retreat"):
            return ("retreat", "队伍在大撤退")
        if seg.get("kind") == "walk" or (self.f or {}).get("stage") in (None, "find", "gather"):
            up = [n for n, m in mem.items() if m.get("flying") or m.get("transport")]
            if up:
                return ("transport", "、".join(up) + " 在飞行 / 交通工具上")
        travel = v.get("travel")
        if travel in ("released", "fight"):
            return ("fight", f"队伍在战斗（{travel}）")
        hit = [n for n, m in mem.items() if m.get("combat") or m.get("attacked")]
        if not hit or travel == "hold":
            self.hit_since = None
            return None
        now = self.deps.clock()
        if travel == "travelling":
            # module 2 reads the same round a second later: give it hold_grace_s to call it a hold before stopping
            # the main (stopping it would itself end the hold: the main stands -> released -> fight)
            if self.hit_since is None:
                self.hit_since = now
            if now - self.hit_since < self.cfg["hold_grace_s"]:
                return None
        return ("fight", "、".join(hit) + " 在战斗")

    def _low(self, mem):
        c = self.cfg
        low = [f"{n} 血 {m.get('hp_pct')}%" for n, m in mem.items()
               if isinstance(m.get("hp_pct"), (int, float)) and m["hp_pct"] < c["rest_hp_pct"]]
        h = mem.get(c["healer"]) or {}
        if isinstance(h.get("mana_pct"), (int, float)) and h["mana_pct"] < c["rest_mana_pct"]:
            low.append(f"{c['healer']} 蓝 {h['mana_pct']}%")
        return low

    def _wait(self, key, text):
        if not self.wait or self.wait[0] != key:
            self.log("wait", key=key, why=text)
        self.wait = (key, text)
        if self.w:
            self.w["hist"] = []        # standing while it waits is no sign of being stuck

    def _call(self, member, tool, **args):
        try:
            return self.deps.call(member, tool, **args)
        except Exception as e:  # noqa: BLE001
            self.log("call_failed", member=member, tool=tool, args=args, error=str(e)[:200])
            raise

    def _halt_main(self, mp=None):
        """Stop the main where it stands (a new move_to supersedes the current one)."""
        try:
            if mp is None:
                v = self.deps.view() or {}
                mp = pt(((v.get("members") or {}).get(self.main) or {}).get("pos"))
            if mp is not None and self.main:
                self._call(self.main, "move_to", x=mp[0], y=mp[1], z=mp[2])
                self.log("halt", at=r1(mp))
        except Exception:  # noqa: BLE001  logged in _call
            pass

    def _stop(self, why):
        self._end("stopped", why)

    def _end(self, phase, why):
        self.phase, self.why, self.wait = phase, why, None
        self.log("end" if phase == "arrived" else "stop", why=why, segment=self.seg_i + 1,
                 after_s=round(self.deps.clock() - (self.t0 or self.deps.clock()), 1))

    def _begin_segment(self):
        if self.seg_i >= len(self.segments):
            return self._end("arrived", "到达目的地")
        seg = self.segments[self.seg_i]
        self.w = self.f = None
        self.far_since = None
        if seg.get("kind") == "walk":
            chk = seg.get("check") or {}
            target = pt(chk.get("actual_end")) if chk.get("state") == "verified" else None
            target = target or pt((seg.get("to") or {}).get("pos"))
            tol = float((seg.get("to") or {}).get("tol") or self._tol(seg))
            self.w = {"target": target, "tol": tol, "path": None, "i": 0, "final": False, "partial": None,
                      "sent": None, "sent_t": None, "sent_pos": None, "strikes": 0, "hist": []}
        elif seg.get("kind") == "fly":
            self.f = {"stage": "find", "fm": None, "t0": None, "sent": {}, "flew_t": None, "air": set()}
        self.log("segment", **seg_brief(seg, self.seg_i))

    def _tol(self, seg):
        nxt = self.segments[self.seg_i + 1] if self.seg_i + 1 < len(self.segments) else None
        if nxt and nxt.get("kind") == "fly":
            return 10.0     # route's flight tolerance: near the flight master is enough
        if nxt and nxt.get("kind") == "boat":
            return 40.0     # route's dock tolerance: the jetty, the boat segment then stops the v1 anyway
        return 5.0

    def _next(self):
        self.log("segment_done", n=self.seg_i + 1)
        self.seg_i += 1
        self._begin_segment()

    def _arrived(self, mp, w):
        t = w["target"]
        if d3(mp, t) <= w["tol"]:
            return True
        done = w["path"] is not None and w["final"] and w["i"] >= len(w["path"]) - 1
        return done and d2(mp, t) <= min(w["tol"], 5.0) and abs(mp[2] - t[2]) <= self.cfg["arrive_dz"]

    def _follow(self, mem, mp, now):
        c = self.cfg
        mid = (mem.get(self.main) or {}).get("id")
        far = []
        for n, m in mem.items():
            p = pt(m.get("pos"))
            if n == self.main or p is None:
                continue
            d = d3(p, mp)
            if d > c["follow_yd"] and mid and now - self.follow_t.get(n, -1e9) >= c["follow_every_s"]:
                self.follow_t[n] = now
                try:
                    self._call(n, "follow", target=str(mid))
                except Exception:  # noqa: BLE001  logged; next time again
                    pass
            if d > c["group_yd"]:
                far.append((n, d, p))
        return far

    def _walk(self, v, mem, mp, seg, now):
        c, w = self.cfg, self.w
        if w["target"] is None:
            return self._stop(f"第 {seg.get('n')} 段步行没有终点坐标")
        if self._arrived(mp, w):
            return self._next()
        far = self._follow(mem, mp, now)
        if far:
            if self.far_since is None:
                self.far_since = now
            n, d, p = max(far, key=lambda x: x[1])
            if now - self.far_since > c["straggle_max_s"]:
                return self._stop(f"{n} 掉队 {d:.0f} 码，等了 {c['straggle_max_s']:.0f} 秒没跟上，停在 {r1(p)}")
            return self._wait("group", f"等 {n}（离主力 {d:.0f} 码）")
        self.far_since = None
        if self.wait and self.wait[0] in ("group", "stale"):
            self.log("resume", key=self.wait[0])
            self.wait = None
        if w["path"] is None:
            return self._plan_walk(mp, seg)
        w["hist"] = [h for h in w["hist"] if now - h[0] <= c["stuck_s"] + 1.5] + [(now, mp)]
        if w["sent"] is not None and now - w["hist"][0][0] >= c["stuck_s"] and \
                max(d3(h[1], mp) for h in w["hist"]) < c["stuck_yd"]:
            w["strikes"] += 1
            self.log("stuck", at=r1(mp), strike=w["strikes"], sent=r1(w["sent"]))
            if w["strikes"] >= c["max_strikes"]:
                return self._stop(f"{self.main} 卡住了：{c['stuck_s']:.0f} 秒走不到 {c['stuck_yd']:.0f} 码，"
                                  f"已经重新规划 {w['strikes'] - 1} 次，停在 {r1(mp)}")
            w["path"], w["hist"] = None, []
            return self._plan_walk(mp, seg)
        step = c["swim_step_yd"] if (mem.get(self.main) or {}).get("swimming") else c["step_yd"]
        carrot, at_end = self._carrot(mp, w, step)
        if at_end and not w["final"] and d3(mp, w["path"][-1]) <= c["reach_yd"]:
            if w["partial"]:
                return self._stop(w["partial"])
            w["path"] = None                       # a truncated plan's end: plan the rest from here
            return self._plan_walk(mp, seg)
        new = w["sent"] is None or (d3(mp, w["sent"]) <= c["reach_yd"] and d3(carrot, w["sent"]) > 1.0)
        again = (w["sent"] is not None and now - w["sent_t"] >= c["resend_s"]
                 and d3(mp, w["sent_pos"]) < 1.0 and d3(mp, w["sent"]) > c["reach_yd"])
        if new or again:
            try:
                self._call(self.main, "move_to", x=round(carrot[0], 2), y=round(carrot[1], 2), z=round(carrot[2], 2))
            except Exception as e:  # noqa: BLE001
                return self._stop(f"move_to 失败：{str(e)[:160]}")
            w["sent"], w["sent_t"], w["sent_pos"] = carrot, now, mp
            self.log("step", to=r1(carrot), at=r1(mp), again=bool(again and not new),
                     left_yd=round(d3(mp, w["target"])))

    def _plan_walk(self, mp, seg):
        w, t = self.w, self.w["target"]
        try:
            r = self._call(self.main, "path_plan", x=t[0], y=t[1], z=t[2])
        except Exception as e:  # noqa: BLE001
            return self._stop(f"path_plan 失败：{str(e)[:160]}")
        if not isinstance(r, dict):
            return self._stop(f"path_plan 回答看不懂：{str(r)[:160]}")
        st = r.get("status")
        pts = [p for p in (pt(c) for c in r.get("checkpoints") or []) if p]
        end = pt(r.get("actual_end"))
        near = end is not None and d2(end, t) <= max(w["tol"], 5.0) and abs(end[2] - t[2]) <= self.cfg["arrive_dz"]
        self.log("path", status=st, checkpoints=len(pts), total_yd=r.get("total_yd"), actual_end=r1(end), at=r1(mp))
        if r.get("portal") and st != "complete":
            return self._stop(f"路上要穿过传送门 {r.get('portal')}：v1 不会做，交回给执行者")
        if st == "complete" or (st == "partial" and near):
            path, final, partial = pts or [t], True, None
            if d3(path[-1], t) > 1.0 and st == "complete":
                path = path + [t]
        elif st == "truncated":
            path, final, partial = pts or ([end] if end else []), False, None
        elif st == "partial":
            path, final = pts or ([end] if end else []), False
            partial = (f"path_plan 只能走到 {r1(end)}，离第 {seg.get('n')} 段终点还有 "
                       f"{d3(end, t) if end else 0:.0f} 码（地形走不通）：走到这里停下，交回给执行者")
        else:
            return self._stop(f"path_plan 回答 {st}：第 {seg.get('n')} 段走不了，交回给执行者")
        if not path:
            return self._stop(f"path_plan 回答 {st} 但没有路点")
        w.update(path=path, i=0, final=final, partial=partial, sent=None, sent_t=None, sent_pos=None, hist=[])
        return self._walk_step_now(mp)

    def _walk_step_now(self, mp):
        """Right after a plan: the first step goes out in the same tick (one order for the main)."""
        c, w, now = self.cfg, self.w, self.deps.clock()
        v = self.deps.view() or {}
        step = c["swim_step_yd"] if ((v.get("members") or {}).get(self.main) or {}).get("swimming") else c["step_yd"]
        carrot, _ = self._carrot(mp, w, step)
        try:
            self._call(self.main, "move_to", x=round(carrot[0], 2), y=round(carrot[1], 2), z=round(carrot[2], 2))
        except Exception as e:  # noqa: BLE001
            return self._stop(f"move_to 失败：{str(e)[:160]}")
        w["sent"], w["sent_t"], w["sent_pos"] = carrot, now, mp
        self.log("step", to=r1(carrot), at=r1(mp), again=False, left_yd=round(d3(mp, w["target"])))

    def _carrot(self, mp, w, step):
        """The point `step` yd ahead of the main along the path (checkpoints it already reached skipped).
        -> (point, whether it is the path's last point)."""
        path, reach = w["path"], self.cfg["reach_yd"]
        i = w["i"]
        while i < len(path) - 1 and (d3(mp, path[i]) <= reach or d3(mp, path[i + 1]) < d3(path[i], path[i + 1])):
            i += 1
        w["i"] = i
        pos, left = mp, step
        for j in range(i, len(path)):
            d = d3(pos, path[j])
            if d >= left:
                return lerp(pos, path[j], left / d), False
            left -= d
            pos = path[j]
        return path[-1], True

    def _fly(self, v, mem, mp, seg, now):
        c, f = self.cfg, self.f
        node = (seg.get("info") or {}).get("node")
        dest = (seg.get("to") or {}).get("name")
        if not isinstance(node, int):
            return self._stop(f"第 {seg.get('n')} 段飞行没有目的地航点编号")
        alive = [n for n, m in mem.items() if m.get("life") == ALIVE]
        if f["stage"] == "find":
            try:
                fms = self.deps.flight_masters(self.main) or []
            except Exception as e:  # noqa: BLE001
                return self._stop(f"查不到飞行管理员：{str(e)[:160]}")
            fms = [x for x in fms if pt(x.get("pos")) and x.get("id") and d3(pt(x["pos"]), mp) <= c["fm_near_yd"]]
            if not fms:
                return self._stop(f"{self.main} 附近 {c['fm_near_yd']:.0f} 码内没看到飞行管理员（采集的视野里没有）")
            fm = min(fms, key=lambda x: d3(pt(x["pos"]), mp))
            f.update(stage="gather", fm={"id": str(fm["id"]), "pos": pt(fm["pos"]), "name": fm.get("name")}, t0=now)
            self.log("fly_master", id=f["fm"]["id"], name=f["fm"]["name"], pos=r1(f["fm"]["pos"]))
        fm = f["fm"]
        if f["stage"] == "gather":
            out = []
            for n in alive:
                p = pt(mem[n].get("pos"))
                if p is None or d3(p, fm["pos"]) > c["fm_gather_yd"] + 0.5:
                    out.append(n)
                    if now - f["sent"].get(n, -1e9) >= c["resend_s"] + 1:
                        f["sent"][n] = now
                        try:
                            self._call(n, "move_to", x=fm["pos"][0], y=fm["pos"][1], z=fm["pos"][2])
                        except Exception:  # noqa: BLE001  logged; again later
                            pass
            if out:
                if now - f["t0"] > c["gather_max_s"]:
                    return self._stop(f"{'、'.join(out)} {c['gather_max_s']:.0f} 秒没走到飞行管理员旁边")
                return self._wait("gather", "走到飞行管理员旁边：" + "、".join(out))
            if self.wait and self.wait[0] == "gather":
                self.wait = None
            missing = []
            for n in alive:
                try:
                    r = self._call(n, "flight_map", target=fm["id"])
                except Exception as e:  # noqa: BLE001
                    return self._stop(f"{n} 的 flight_map 失败：{str(e)[:160]}")
                if node not in node_ids(r):
                    missing.append(n)
            if missing:
                return self._stop(f"{'、'.join(missing)} 不能从这里飞到 {dest}（flight_map 里没有航点 {node}：没开过，"
                                  f"或者没有直飞航线）")
            flown = []
            for n in alive:
                try:
                    self._call(n, "fly", target=fm["id"], destination=node)
                except Exception as e:  # noqa: BLE001
                    return self._stop(f"{n} 起飞失败：{str(e)[:160]}"
                                      + (f"（{'、'.join(flown)} 已经起飞了，队伍分开了）" if flown else ""))
                flown.append(n)
            f.update(stage="air", flew_t=now)
            self.log("fly", to=dest, node=node, members=flown)
            return
        if f["stage"] == "air":
            up = {n for n in alive if mem[n].get("flying")}
            f["air"] |= up
            if now - f["flew_t"] > c["takeoff_max_s"] and set(alive) - f["air"]:
                return self._stop(f"{'、'.join(sorted(set(alive) - f['air']))} 没有起飞")
            if set(alive) <= f["air"] and not up:
                self.log("landed", at=r1(mp), after_s=round(now - f["flew_t"], 1))
                return self._next()
            if now - f["flew_t"] > c["flight_max_s"]:
                return self._stop(f"飞了 {c['flight_max_s']:.0f} 秒还没落地")
            return self._wait("air", f"飞往 {dest}")


KIND_ZH = {"walk": "步行", "fly": "飞行", "boat": "坐船", "link": "连接（电梯 / 地铁 / 传送门）", "hearth": "炉石"}


def seg_brief(s, i):
    if not s:
        return None
    return {"n": s.get("n", i + 1), "kind": s.get("kind"), "kind_zh": KIND_ZH.get(s.get("kind"), s.get("kind")),
            "from": (s.get("from") or {}).get("name"), "to": (s.get("to") or {}).get("name"),
            "to_pos": (s.get("to") or {}).get("pos"), "yd": s.get("yd"), "seconds": s.get("seconds"),
            "check": (s.get("check") or {}).get("state")}
