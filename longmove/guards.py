"""A start needs the five guards running live (wow commander 2026-12-12, msg_a34ebe709e15 B, user confirmed): on
2026-12-12 09:47 a move into Arathi went with all five guards in --dry-run (they decide, nothing is sent), the party
met mobs, nobody healed, tanked or hit back, and all five died by 09:49. The long move counts on the guards for every
fight, so POST /api/longmove/start is refused while one of them is not running live; "allow_no_guards": true goes
anyway (default false).

A guard is running live when its decisions file (data/decisions/<member>.json, rewritten every round by decide/runner)
names a pid that is alive, was written within FRESH_S seconds and says dry_run false. The members are those of
collector/config.json (the same five the collector reads)."""
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRESH_S = 15.0   # a guard decides every second or so; a file older than this is a guard that stopped or hangs


def _alive(pid):
    try:
        from collector.runner import pid_alive
    except ImportError:   # pragma: no cover  (the project always has the collector)
        return True
    return pid_alive(pid)


def members(root=ROOT):
    """The party's names from collector/config.json, [] when it cannot be read."""
    try:
        from collector import config as ccfg      # config.local.json too
        ms = ccfg.read_raw(Path(root) / "collector" / "config.json").get("members")
    except (OSError, ValueError, AttributeError):
        return []
    return list(ms) if isinstance(ms, dict) else []


def check(root=ROOT, now=None, alive=None, names=None):
    """-> [{"member", "why", "text"}] for every guard that is not running live (why: no_file / stopped / stale /
    dry_run); [] when all are. No members known: one entry (why "no_members")."""
    now = time.time() if now is None else now
    alive = alive or _alive
    names = members(root) if names is None else names
    if not names:
        return [{"member": None, "why": "no_members", "text": "读不到 collector/config.json 的队员"}]
    out = []
    for m in names:
        f = Path(root) / "data" / "decisions" / f"{m}.json"
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(d, dict):
                raise ValueError
        except (OSError, ValueError):
            out.append({"member": m, "why": "no_file", "text": f"{m} 的守护没在运行（没有决策文件）"})
            continue
        pid, ts = d.get("pid"), d.get("ts")
        if not isinstance(pid, int) or isinstance(pid, bool) or not alive(pid):
            out.append({"member": m, "why": "stopped", "text": f"{m} 的守护没在运行（pid {pid} 已退出）"})
        elif not isinstance(ts, (int, float)) or now - ts > FRESH_S:
            age = f"{now - ts:.0f} 秒" if isinstance(ts, (int, float)) else "不知多久"
            out.append({"member": m, "why": "stale", "text": f"{m} 的守护 {age}没有新决策"})
        elif d.get("dry_run") is not False:
            out.append({"member": m, "why": "dry_run", "text": f"{m} 的守护是演练模式（不发动作）"})
    return out


def refusal(problems):
    """The start's refusal for check()'s problems (None when there are none)."""
    if not problems:
        return None
    return {"ok": False, "error": "守护没有全部在实战模式运行：" + "；".join(p["text"] for p in problems)
            + "。打架时没人加血、拉怪、输出，没有出发。先在控制台以实战模式启动守护；确定要出发可加 \"allow_no_guards\": true",
            "guards": problems}
