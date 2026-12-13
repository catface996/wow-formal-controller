"""A member standing still too long (wow commander 2026-12-13 msg_67bb4cbac3b0 / msg_de7aeecb0fca): each of the five
moving less than distance_yd (3) from where it stood for after_s (180) or more is reported once to the Orca sessions
that take "idle" (collector/orca.py), in Chinese, with its state then; moved again (distance_yd from that point), it
can be reported again. Several at once: one message; at most one message every min_gap_s (60). Not counted (the
clock starts again): dead (unless report_dead), in combat or attacked (unless report_combat), aboard a transport or
on a flight (the ride moves it), not read this round.

Config (all optional): collector config.local.json "idle": {"enabled", "distance_yd", "after_s", "min_gap_s",
"report_dead", "report_combat", "members": {name: {"distance_yd", "after_s"}}}; GET /api/idle/config, POST
/api/idle/config (the same fields, applied at once, kept in data/idle_config.json over config.local.json)."""
import json
import math
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OVERRIDE = ROOT / "data" / "idle_config.json"
DEFAULTS = {"enabled": True, "distance_yd": 3.0, "after_s": 180.0, "min_gap_s": 60.0, "report_dead": False,
            "report_combat": False, "members": {}}
RANGES = {"distance_yd": (1.0, 50.0), "after_s": (30.0, 3600.0), "min_gap_s": (10.0, 3600.0)}
HINT = "请领航员确认是否卡住，必要时 unstuck 或重新 longmove。"


def check(cfg, members=None):
    """A config dict (any of DEFAULTS' fields) -> (the checked fields, None) or (None, why not)."""
    if not isinstance(cfg, dict):
        return None, "要一个 JSON 对象"
    out = {}
    for k, v in cfg.items():
        if k in ("enabled", "report_dead", "report_combat"):
            if not isinstance(v, bool):
                return None, f"{k} 要 true 或 false"
            out[k] = v
        elif k in RANGES:
            lo, hi = RANGES[k]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
                return None, f"{k} 要 {lo:g}–{hi:g} 的数"
            out[k] = float(v)
        elif k == "members":
            if not isinstance(v, dict):
                return None, "members 要 {角色名: {distance_yd?, after_s?}}"
            mm = {}
            for n, o in v.items():
                if members is not None and n not in members:
                    return None, f"没有角色 {n}"
                if not isinstance(o, dict):
                    return None, f"members.{n} 要一个 JSON 对象"
                one = {}
                for kk, vv in o.items():
                    if kk not in ("distance_yd", "after_s"):
                        return None, f"members.{n} 只能设 distance_yd、after_s"
                    lo, hi = RANGES[kk]
                    if isinstance(vv, bool) or not isinstance(vv, (int, float)) or not lo <= vv <= hi:
                        return None, f"members.{n}.{kk} 要 {lo:g}–{hi:g} 的数"
                    one[kk] = float(vv)
                mm[n] = one
            out[k] = mm
        else:
            return None, f"不认识的字段 {k}"
    return out, None


def _merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        if k == "members":
            mm = {n: dict(o) for n, o in (out.get("members") or {}).items()}
            for n, o in v.items():
                mm[n] = dict(mm.get(n) or {}, **o)
            out["members"] = mm
        else:
            out[k] = v
    return out


def _fmt_s(s):
    s = int(round(s))
    return f"{s // 60} 分 {s % 60} 秒" if s >= 60 else f"{s} 秒"


class Gate:
    """The send time the standing-still and the bag watches share (commander msg_32e795e65d63): two Orca alerts of
    either kind at least min_gap_s apart; one due meanwhile waits for the next free moment, never dropped."""

    def __init__(self):
        self.last = -1e18

    def ready(self, now, gap):
        return now - self.last >= gap

    def mark(self, now):
        """-> the time it held before (release() it when nothing was sent after all)."""
        prev, self.last = self.last, now
        return prev

    def release(self, prev):
        """An alert that reached no session does not hold the next one back (review-bagwatch item 3)."""
        self.last = prev


class IdleWatch:
    """feed(record, now, state=lambda: {...}) once a round -> the alert dict when one was due now (None otherwise);
    the caller sends its "text". state() (asked only for an alert): {"travel", "longmove", "grind"}."""

    def __init__(self, local=None, override_path=OVERRIDE, members=None, log=lambda rec: None, gate=None):
        self.members = list(members) if members is not None else None
        self.override_path = Path(override_path)
        self.log = log
        base, why = check(local or {}, self.members)
        if why:
            log({"idle_error": f"config.local.json 的 idle：{why}，用默认值"})
            base = {}
        self.local = base
        self.override = {}
        try:
            o, why = check(json.loads(self.override_path.read_text(encoding="utf-8")), self.members)
            if why:
                log({"idle_error": f"{self.override_path.name}：{why}，不用它"})
            else:
                self.override = o
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            log({"idle_error": f"{self.override_path.name} 读不了：{type(e).__name__}"})
        self.track = {}         # name -> {"pos", "since", "reported"}
        self.pending = {}       # name -> facts of one due but not sent yet (min_gap_s)
        self.gate = gate or Gate()
        self.cfg_lock = threading.Lock()

    @property
    def last_sent(self):
        return self.gate.last

    def config(self):
        return _merge(_merge(DEFAULTS, self.local), self.override)

    def set_config(self, cfg):
        """POST /api/idle/config: -> {ok, config} or {ok: False, error}; kept in override_path. One writer at a time,
        applied only once saved (review-bagwatch item 7)."""
        c, why = check(cfg, self.members)
        if why:
            return {"ok": False, "error": why}
        with self.cfg_lock:
            new = _merge(self.override, c)
            try:
                self.override_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.override_path.with_suffix(".tmp")
                tmp.write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
                tmp.replace(self.override_path)
            except OSError as e:
                return {"ok": False, "error": f"保存失败，没有改：{e}"}
            self.override = new
        self.log({"idle": "config", "config": self.config()})
        return {"ok": True, "config": self.config()}

    def _limits(self, cfg, name):
        own = (cfg.get("members") or {}).get(name) or {}
        return float(own.get("distance_yd", cfg["distance_yd"])), float(own.get("after_s", cfg["after_s"]))

    def _counts(self, cfg, m):
        """This round counts toward standing still (else the clock starts again)."""
        if not m.get("ok", True) or not m.get("pos"):
            return False
        if m.get("flying") or m.get("transport"):
            return False
        if m.get("alive") is False and not cfg["report_dead"]:
            return False
        if (m.get("combat") or m.get("attacked")) and not cfg["report_combat"]:
            return False
        return True

    def feed(self, record, now, state=lambda: {}):
        cfg = self.config()
        if not cfg["enabled"]:
            self.track, self.pending = {}, {}
            return None
        for n, m in ((record or {}).get("members") or {}).items():
            if self.members is not None and n not in self.members:
                continue
            p = m.get("pos")
            if not self._counts(cfg, m):
                self.track.pop(n, None)
                self.pending.pop(n, None)
                continue
            d_lim, t_lim = self._limits(cfg, n)
            tr = self.track.get(n)
            if tr is None or math.dist([float(v) for v in p[:3]], tr["pos"]) >= d_lim:
                self.track[n] = {"pos": [float(v) for v in p[:3]], "since": now, "reported": False}
                self.pending.pop(n, None)
                continue
            if not tr["reported"] and now - tr["since"] >= t_lim:
                tr["reported"] = True
                self.pending[n] = {"name": n, "pos": [round(float(v), 1) for v in p[:3]], "zone": m.get("zone"),
                                   "since": tr["since"], "distance_yd": d_lim, "combat": bool(m.get("combat") or
                                                                                             m.get("attacked")),
                                   "alive": m.get("alive") is not False}
        if not self.pending or not self.gate.ready(now, cfg["min_gap_s"]):
            return None
        who = sorted(self.pending.values(), key=lambda x: x["name"])
        self.pending = {}
        prev = self.gate.mark(now)
        st = {}
        try:
            st = state() or {}
        except Exception as e:  # noqa: BLE001  the message goes without it
            st = {"error": f"{type(e).__name__}"}
        for x in who:
            x["still_s"] = round(now - x["since"], 1)
        return {"members": who, "state": st, "text": self.text(who, st), "gate_prev": prev}

    @staticmethod
    def text(who, st):
        tail = (f"travel {st.get('travel') or '?'}；longmove {st.get('longmove') or '?'}；"
                f"grind {'在跑' if st.get('grind') else '没在跑'}")
        lines = [f"【静止】{x['name']} 在 {x.get('zone') or '?'} ({x['pos'][0]:.0f},{x['pos'][1]:.0f},{x['pos'][2]:.0f}) "
                 f"已经 {_fmt_s(x['still_s'])}没动（{x['distance_yd']:g} 码内）；"
                 f"{'在战斗' if x['combat'] else '不在战斗'}、{'活着' if x['alive'] else '死亡'}" for x in who]
        return "\n".join(lines + [tail, HINT])
