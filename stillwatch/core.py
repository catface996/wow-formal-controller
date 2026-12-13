"""Stillness watch (wow commander 2026-12-13 msg_fd89cb7e1b81, the user's request): a member whose position has not
changed for still_min minutes without a good reason, or the long move stopped with no new event for
longmove_stopped_min minutes, is an alarm. Read-only: the collector's snapshot, the long move's / loot+'s state, the
party's quest-log readings and the guards' decision records; never a game call, never a character moved. No place is
special-cased.

Good reasons (any one seen during the still time resets it): in combat or attacked, eating / drinking, flying, on a
transport, the long move moving (its own waits and timeouts govern it: a ship, a tram, a rest, a straggler), loot+
running, the member's quest log changed (a quest handed in or taken: talking to an NPC). A dead member is an alarm of
its own (once until he lives again).

Intentional waits (wow commander msg_a61b06b33905): a maintenance window (run/maintenance.json, written by whoever
restarts the services: python3 -m stillwatch.maint on --minutes N --why ...) or the operator's manual hold on a
member (data/manual/<member>.json, python3 -m decide.manual: his guard sends no follow) is no stillness while it lasts,
but only up to WAIT_GRACE times its expected length: past that the still time counts from where he stopped (so the
alarm comes at once) and the alarm says the wait ran over. A maintenance window holds the long move's stopped alarm
the same way. A death is always an alarm.

grind (wow commander msg_ec97549c1082: 10:31 the operator ran python3 -m grind, the long move was not used, and the
"longmove 停下 5 分钟" alarm was false): a grind process running whose log (logs/grind.jsonl) has a new line within
grind_active_s (pulls, fights, loot waits, centres...) is a good reason for everyone and holds the long move's stopped
alarm; the process there but nothing new for grind_active_s (180 s) is no reason: grind is stuck, the alarms go.

Nobody readable (wow commander msg_aa15907a3f19: 11:33 the game gateway answered 502, then every member "not in
world"): no still or long move alarm while no member's reading is ok (the long move's stopped time counts from the
last readable tick); one "unreadable" alarm after unreadable_min with the members' errors, one "readable" note when
they read again.

Watch.judge(now, snap, lm, loot, quests, decisions, waits) -> the alarms of this tick (a list of dicts, maybe empty). One
alarm per member and kind until it moves again / the condition changes; the party's still members in one alarm."""
import math

DRINK_AURAS = ("Drink", "Food", "Refreshment")   # as decide/trees/shared.py
MEMBERS = ("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade")
DEAD_TICKS = 2           # a death alarm once read dead this many ticks in a row (a reading can flicker)
WAIT_GRACE = 2.0         # an intentional wait counts up to this many times its expected length
WAIT_DEFAULT_MIN = 10.0  # a maintenance record without its expected length
WAIT_MAX_MIN = 120.0     # an expected length is capped: a forgotten marker cannot hide a stall for long
DEFAULTS = {"unreadable_min": 2.0, "grind_active_s": 180.0, "still_min": 3.0, "longmove_stopped_min": 5.0, "move_yd": 3.0, "snapshot_max_age_s": 10.0}


def d2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _pos(m):
    p = (m or {}).get("pos")
    return [float(p[0]), float(p[1]), float(p[2] if len(p) > 2 and p[2] is not None else 0.0)] \
        if isinstance(p, (list, tuple)) and len(p) >= 2 and p[0] is not None and p[1] is not None else None


def reasons_of(m):
    """A member's own good reasons now (snapshot record member)."""
    out = []
    if m.get("combat") or m.get("attacked") or m.get("attackers"):
        out.append("战斗")
    if any(isinstance(a, dict) and a.get("name") in DRINK_AURAS for a in m.get("auras") or []):
        out.append("吃喝")
    if m.get("flying"):
        out.append("飞行")
    if m.get("transport"):
        out.append("交通工具")
    return out


def wait_of(rec, kind):
    """A maintenance record {"start", "expect_min", "why"} or a manual hold {"set", "until"} -> {"why", "start",
    "expect_s", "end"} (end: start + WAIT_GRACE x expected), or None (no record, a bad one)."""
    if not isinstance(rec, dict):
        return None
    try:
        if kind == "manual":
            start = float(rec["set"])
            expect = float(rec["until"]) - start
            why = "人工接管（decide.manual 暂停跟随）"
        else:
            start = float(rec["start"])
            em = rec.get("expect_min")
            expect = (float(em) if em is not None else WAIT_DEFAULT_MIN) * 60.0
            why = "维护：" + str(rec.get("why") or "重启服务")
    except (KeyError, TypeError, ValueError):
        return None
    if expect <= 0:
        return None
    expect = min(expect, WAIT_MAX_MIN * 60.0)
    return {"why": why, "start": start, "expect_s": expect, "end": start + WAIT_GRACE * expect}


def member_waits(waits, n):
    """The intentional waits that apply to member n: the maintenance window and his own manual hold."""
    w = waits or {}
    out = [wait_of(w.get("maintenance"), "maintenance"), wait_of((w.get("manual") or {}).get(n), "manual")]
    return [x for x in out if x]


def quest_sig(section):
    """A member's quest log reading -> a comparable signature (quest id, status) or None."""
    log = (section or {}).get("log")
    if not isinstance(log, list):
        return None
    return tuple(sorted((str(q.get("quest")), str(q.get("status"))) for q in log if isinstance(q, dict)))


class Watch:
    def __init__(self, cfg=None):
        self.cfg = dict(DEFAULTS, **(cfg or {}))
        self.anchor = {}       # member -> {"pos", "map", "t"}: where he stands since when (moved < move_yd)
        self.reason_t = {}     # member -> the last time a good reason held
        self.reason = {}       # member -> that reason's text
        self.alarmed = set()   # members whose still alarm went out (until they move / a reason)
        self.dead = set()      # members whose death alarm went out
        self.dead_ticks = {}   # member -> ticks in a row read dead (DEAD_TICKS)
        self.qsig, self.qchange_t = {}, {}
        self.lm_seen = None    # (seq, t): the long move's last event seen
        self.lm_alarmed = None
        self.waiting = {}      # member -> the intentional wait holding him now (text), for the log / tests
        self.grind_t = None    # the last tick grind was at work (the long move's stopped time counts from it)
        self.unread_t, self.unread_alarmed = None, False   # nobody readable since / its alarm went out

    def grinding(self, now, grind):
        """grind = {"alive": bool, "last_t": epoch of its log's last line} -> it is at work now."""
        g = grind or {}
        t = g.get("last_t")
        return bool(g.get("alive")) and isinstance(t, (int, float)) and now - t <= self.cfg["grind_active_s"]

    def judge(self, now, snap, lm=None, loot=None, quests=None, decisions=None, waits=None, grind=None):
        c = self.cfg
        alarms = []
        if not isinstance(snap, dict) or not isinstance(snap.get("ts"), (int, float)) \
                or now - snap["ts"] > c["snapshot_max_age_s"]:
            return alarms                                   # no fresh view: nothing judged (the collector's business)
        mem = snap.get("members") or {}
        oks = [n for n in MEMBERS if isinstance(mem.get(n), dict) and mem[n].get("ok", True)]
        if not oks:
            if self.unread_t is None:
                self.unread_t = now
            if not self.unread_alarmed and now - self.unread_t >= c["unreadable_min"] * 60.0:
                self.unread_alarmed = True
                errs = {n: str((mem.get(n) or {}).get("error") or "没有读数")[:120] for n in MEMBERS}
                return [{"kind": "unreadable", "members": list(MEMBERS), "since_s": round(now - self.unread_t),
                         "errors": errs}]
            return alarms
        if self.unread_t is not None:
            back = self.unread_alarmed
            gone = now - self.unread_t
            self.unread_t, self.unread_alarmed = None, False
            self.grind_t = now if self.grind_t is None else max(self.grind_t, now)   # lm stopped time restarts
            for n in MEMBERS:                                   # positions start again: no stillness from before
                self.anchor.pop(n, None)
            if back:
                alarms.append({"kind": "readable", "members": oks, "after_s": round(gone)})
        party = []
        lm_phase = (lm or {}).get("phase")
        if lm_phase == "moving":
            party.append("长途移动进行中")
        if (loot or {}).get("status") in ("running", "waiting"):
            party.append("loot+ 拾取中")
        grinding = self.grinding(now, grind)
        if grinding:
            party.append("grind 刷怪中")
        for n, sec in (quests or {}).items():
            sig = quest_sig(sec)
            if sig is None:
                continue
            if n in self.qsig and self.qsig[n] != sig:
                self.qchange_t[n] = now
            self.qsig[n] = sig
        still = []
        for n in MEMBERS:
            m = mem.get(n)
            if not isinstance(m, dict) or not m.get("ok", True):
                continue
            life = m.get("life")
            if life in ("dead", "ghost"):
                self.dead_ticks[n] = self.dead_ticks.get(n, 0) + 1
                if n not in self.dead and self.dead_ticks[n] >= DEAD_TICKS:   # one reading can flicker
                    self.dead.add(n)
                    alarms.append({"kind": "dead", "members": [n], "life": life, "where": _where(m)})
                self.anchor.pop(n, None)
                continue
            self.dead.discard(n)
            self.dead_ticks.pop(n, None)
            p = _pos(m)
            if p is None:
                continue
            a = self.anchor.get(n)
            if a is None or a["map"] != m.get("map") or d2(a["pos"], p) >= c["move_yd"]:
                self.anchor[n] = {"pos": p, "map": m.get("map"), "t": now}
                self.alarmed.discard(n)
                continue
            why = reasons_of(m) + party
            qt = self.qchange_t.get(n)
            if qt is not None and qt > self.reason_t.get(n, -math.inf):
                # a quest handed in / taken (talking to an NPC): activity at that moment, the still time counts from it
                self.reason_t[n], self.reason[n] = qt, "任务日志有变化（交 / 接任务）"
                self.alarmed.discard(n)
            if why:
                self.reason_t[n], self.reason[n] = now, "、".join(why)
                self.alarmed.discard(n)
                self.waiting.pop(n, None)
                continue
            mw = member_waits(waits, n)
            live = [x for x in mw if x["start"] <= now <= x["end"]]
            if live:
                self.waiting[n] = "、".join(x["why"] for x in live)   # no stillness; the still time is not reset
                continue
            self.waiting.pop(n, None)
            since = max(a["t"], self.reason_t.get(n, -math.inf))
            if now - since >= c["still_min"] * 60.0 and n not in self.alarmed:
                over = [x for x in mw if x["end"] < now and x["end"] > since]   # a wait that covered this stop ran over
                still.append((n, now - since, m, over))
        if still:
            for n, *_ in still:
                self.alarmed.add(n)
            alarms.append({"kind": "still", "members": [n for n, *_ in still],
                           "detail": {n: {"still_s": round(s), "where": _where(m),
                                          "last_reason": self.reason.get(n),
                                          "wait_over": [{"why": x["why"], "expect_min": round(x["expect_s"] / 60.0, 1)}
                                                        for x in over],
                                          "last_action": _action((decisions or {}).get(n))} for n, s, m, over in still},
                           "all": len(still) == len([x for x in MEMBERS if isinstance(mem.get(x), dict)])})
        mt = wait_of((waits or {}).get("maintenance"), "maintenance")
        if grinding:
            self.grind_t = now                  # the long move's stopped time counts from grind's last work
        elif not (mt and mt["start"] <= now <= mt["end"]):   # services restarting: the long move stopped on purpose
            alarms += self._longmove(now, lm)
        return alarms

    def _longmove(self, now, lm):
        """The long move stopped (phase stopped) and no new event for longmove_stopped_min -> one alarm a stop."""
        if not isinstance(lm, dict):
            return []
        ev = (lm.get("events") or [None])[-1] or {}
        seq, t = ev.get("seq"), ev.get("t")
        if lm.get("phase") != "stopped" or not isinstance(t, (int, float)):
            self.lm_alarmed = None
            return []
        if self.lm_alarmed == seq:
            return []
        if self.grind_t is not None:
            t = max(t, self.grind_t)
        if now - t >= self.cfg["longmove_stopped_min"] * 60.0:
            self.lm_alarmed = seq
            return [{"kind": "longmove_stopped", "stopped_s": round(now - t), "why": lm.get("why") or ev.get("why"),
                     "event": ev.get("event")}]
        return []


def _where(m):
    p = _pos(m)
    return {"map": m.get("map"), "zone": m.get("zone"), "pos": [round(x, 1) for x in p] if p else None}


def _action(d):
    """A guard's decision record -> {"time", "by", "do", "why"} of its last action (None: none)."""
    if not isinstance(d, dict):
        return None
    a = d.get("action") or {}
    return {"time": d.get("time"), "by": d.get("by"), "do": a.get("do") if isinstance(a, dict) else None,
            "why": (a.get("why") if isinstance(a, dict) else None)}


def text(alarm, lm=None):
    """An alarm -> the message body (Chinese, for the commander)."""
    lmtxt = f"longmove：{(lm or {}).get('phase')}" + (f"（{(lm or {}).get('why')}）" if (lm or {}).get("why") else "")
    k = alarm["kind"]
    if k == "dead":
        n, w = alarm["members"][0], alarm["where"]
        return f"{n} {alarm['life']}：在地图 {w['map']} {w['zone']} {w['pos']}。{lmtxt}"
    if k == "unreadable":
        es = alarm["errors"]
        same = len(set(es.values())) == 1
        detail = f"都是：{next(iter(es.values()))}" if same else "；".join(f"{n}：{e}" for n, e in es.items())
        hint = "（not in world：游戏服务器重启过，要 enter_world，python3 -m collector.reenter）" \
            if any("not in world" in e for e in es.values()) else ""
        return f"五人都读不到已 {alarm['since_s'] // 60} 分 {alarm['since_s'] % 60} 秒，{detail}{hint}。这段时间不报静止和 longmove 停滞"
    if k == "readable":
        return f"五人恢复读数（读不到持续了 {alarm['after_s'] // 60} 分 {alarm['after_s'] % 60} 秒），静止检测重新开始计时"
    if k == "longmove_stopped":
        return (f"longmove 停下 {alarm['stopped_s'] // 60} 分钟没有新动作（最后一条事件 {alarm['event']}）："
                f"{alarm['why']}")
    head = "全队静止" if alarm.get("all") else "、".join(alarm["members"]) + " 静止"
    lines = [f"{head}（没有战斗、吃喝、飞行、交通工具、长途移动、拾取、grind 刷怪、任务日志变化、有意等待这些原因）。{lmtxt}"]
    for n, d in alarm["detail"].items():
        w, a = d["where"], d.get("last_action") or {}
        lines.append(f"- {n}：静止 {d['still_s'] // 60} 分 {d['still_s'] % 60} 秒，地图 {w['map']} {w['zone']} {w['pos']}；"
                     f"守护最近：{a.get('time') or '?'} {a.get('by') or '-'} {a.get('do') or '无动作'}"
                     + (f"；之前的原因：{d['last_reason']}" if d.get("last_reason") else "")
                     + "".join(f"；有意等待超时：{x['why']}，预计 {x['expect_min']:g} 分钟，已超过 {WAIT_GRACE:g} 倍"
                               for x in d.get("wait_over") or []))
    return "\n".join(lines)
