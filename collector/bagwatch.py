"""Bags nearly full (wow commander 2026-12-13 msg_23e599596ca3 / msg_32e795e65d63): from the collector's own bag reads
(the record's members[*].bags: free, total, age_s; no game call of its own), each of the five with low_free (4) free
slots or fewer is "low", with none "full". Told to the Orca sessions that take "bags" (collector/orca.py), in Chinese:
once when it gets low, once more when it gets full; it can be told again only after its free slots are back to
low_free + 2 or more (hysteresis: no flapping at the threshold). Several at once: one message. The send time is
shared with the standing-still watch (collector/idle.py Gate, its min_gap_s): one due meanwhile waits, never dropped.
Not judged (its state kept): never read, the last read older than 3 x bags_s, or no slot counts.

Config (all optional): collector config.local.json "bags_watch": {"enabled", "low_free" (0-30),
"members": {name: {"low_free"}}}; GET /api/bags/config, POST /api/bags/config (the same fields, applied at once,
kept in data/bags_config.json over config.local.json). Separate from collector/config.json bags_low_free (the
console's 包裹 rows), by the commander's choice."""
import json
from pathlib import Path

from .idle import Gate, _merge

ROOT = Path(__file__).resolve().parent.parent
OVERRIDE = ROOT / "data" / "bags_config.json"
DEFAULTS = {"enabled": True, "low_free": 4, "members": {}}
LOW_RANGE = (0, 30)
RESET_ABOVE = 2          # back to ok at low_free + 2 free slots or more
STALE_READS = 3          # a read older than 3 x bags_s is not judged
HINT = "请领航员在下一个空档清理灰色杂物和低价值材料，或回城出售；保留任务物品、食物饮料、装备候选。"


def _low_ok(v):
    lo, hi = LOW_RANGE
    return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def check(cfg, members=None):
    """A config dict (any of DEFAULTS' fields) -> (the checked fields, None) or (None, why not)."""
    if not isinstance(cfg, dict):
        return None, "要一个 JSON 对象"
    out = {}
    for k, v in cfg.items():
        if k == "enabled":
            if not isinstance(v, bool):
                return None, "enabled 要 true 或 false"
            out[k] = v
        elif k == "low_free":
            if not _low_ok(v):
                return None, f"low_free 要 {LOW_RANGE[0]}–{LOW_RANGE[1]} 的整数"
            out[k] = v
        elif k == "members":
            if not isinstance(v, dict):
                return None, "members 要 {角色名: {low_free}}"
            mm = {}
            for n, o in v.items():
                if members is not None and n not in members:
                    return None, f"没有角色 {n}"
                if not isinstance(o, dict) or set(o) - {"low_free"}:
                    return None, f"members.{n} 只能设 low_free"
                if "low_free" in o and not _low_ok(o["low_free"]):
                    return None, f"members.{n}.low_free 要 {LOW_RANGE[0]}–{LOW_RANGE[1]} 的整数"
                mm[n] = dict(o)
            out[k] = mm
        else:
            return None, f"不认识的字段 {k}"
    return out, None


class BagWatch:
    """feed(record, now, bags_s, gap) once a round -> the alert dict when one was due now (None otherwise); the
    caller sends its "text". gap: the shared min_gap_s (the idle watch's)."""

    def __init__(self, local=None, override_path=OVERRIDE, members=None, log=lambda rec: None, gate=None):
        self.members = list(members) if members is not None else None
        self.override_path = Path(override_path)
        self.log = log
        base, why = check(local or {}, self.members)
        if why:
            log({"bags_watch_error": f"config.local.json 的 bags_watch：{why}，用默认值"})
            base = {}
        self.local = base
        self.override = {}
        try:
            o, why = check(json.loads(self.override_path.read_text(encoding="utf-8")), self.members)
            if why:
                log({"bags_watch_error": f"{self.override_path.name}：{why}，不用它"})
            else:
                self.override = o
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            log({"bags_watch_error": f"{self.override_path.name} 读不了：{type(e).__name__}"})
        self.gate = gate or Gate()
        self.level = {}     # name -> "ok" / "low" / "full": what it was last judged (told when it became low / full)
        self.pending = {}   # name -> facts of one due but not sent yet (the shared gap)

    def config(self):
        return _merge(_merge(DEFAULTS, self.local), self.override)

    def set_config(self, cfg):
        """POST /api/bags/config: -> {ok, config} or {ok: False, error}; kept in override_path."""
        c, why = check(cfg, self.members)
        if why:
            return {"ok": False, "error": why}
        self.override = _merge(self.override, c)
        try:
            self.override_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.override_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.override, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.override_path)
        except OSError as e:
            return {"ok": False, "error": f"保存失败：{e}"}
        self.log({"bags_watch": "config", "config": self.config()})
        return {"ok": True, "config": self.config()}

    def low_free(self, cfg, name):
        return int(((cfg.get("members") or {}).get(name) or {}).get("low_free", cfg["low_free"]))

    @staticmethod
    def _read(m, bags_s):
        """(free, total) of a usable bag read, else None."""
        b = (m or {}).get("bags")
        if not isinstance(b, dict):
            return None
        free, total = b.get("free"), b.get("total")
        if not isinstance(free, int) or not isinstance(total, int) or isinstance(free, bool):
            return None
        age = b.get("age_s")
        if bags_s and isinstance(age, (int, float)) and age > STALE_READS * bags_s:
            return None
        return free, total

    def feed(self, record, now, bags_s=120, gap=60.0):
        cfg = self.config()
        if not cfg["enabled"]:
            self.level, self.pending = {}, {}
            return None
        for n, m in ((record or {}).get("members") or {}).items():
            if self.members is not None and n not in self.members:
                continue
            r = self._read(m, bags_s)
            if r is None:
                continue                      # not judged: the state stays
            free, total = r
            low = self.low_free(cfg, n)
            was = self.level.get(n, "ok")
            if free <= 0:
                now_lv = "full"
            elif free >= low + RESET_ABOVE:
                now_lv = "ok"
            elif free <= low and was == "ok":
                now_lv = "low"
            else:
                now_lv = was                  # low + 1, or back from full above 0: no report, no reset
            self.level[n] = now_lv
            if now_lv == "ok":
                self.pending.pop(n, None)
            elif now_lv != was:
                self.pending[n] = {"name": n, "level": now_lv, "free": free, "total": total, "low_free": low}
            elif n in self.pending:
                self.pending[n].update(free=free, total=total, low_free=low)
            if n in self.pending:
                p = m.get("pos")
                self.pending[n]["pos"] = [round(float(v), 1) for v in p[:3]] if p else None
                self.pending[n]["zone"] = m.get("zone")
        if not self.pending or not self.gate.ready(now, gap):
            return None
        who = sorted(self.pending.values(), key=lambda x: x["name"])
        self.pending = {}
        self.gate.mark(now)
        return {"members": who, "text": self.text(who)}

    @staticmethod
    def text(who):
        lines = []
        for x in who:
            p = x.get("pos")
            at = f"{x.get('zone') or '?'} ({p[0]:.0f},{p[1]:.0f},{p[2]:.0f})" if p else (x.get("zone") or "位置不明")
            what = "包裹已满" if x["level"] == "full" else "包裹快满"
            lines.append(f"【{what}】{x['name']}：剩 {x['free']}/{x['total']} 格（≤ {x['low_free']} 格算快满），在 {at}")
        return "\n".join(lines + [HINT])
