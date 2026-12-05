"""Daemon board: a local web page listing the teamfight guardian / monitor scripts, whether each is running,
how to start it by hand, and a live log drawer (MCP calls + key decisions) per daemon.

    python scripts/daemon_board.py              # serve on http://127.0.0.1:8765
    python scripts/daemon_board.py --port 9000 --open

Read-only against the game: it never launches or stops a daemon. The only thing it writes is the
teamfight/DEBUG flag file (toggle on the page), which turns MCP call tracing on in lib/wowmcp.py.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import threading
import time
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

TEAMFIGHT = Path(os.environ.get("TEAMFIGHT_DIR", r"C:\Users\Administrator\Desktop\wow\teamfight"))
LOGS = TEAMFIGHT / "logs"
DEBUG_FLAG = TEAMFIGHT / "DEBUG"
MCP_TRACE = LOGS / "mcp-debug.jsonl"
PY = r'"C:\Program Files\Python312\python.exe"'

# Each daemon: how to recognise its process, its own log(s), stop file, start command, what it is for.
# "scripts" also lists child scripts whose MCP calls belong to this daemon's drawer (guard spawns team_fight).
DAEMONS = [
    {
        "id": "guard", "name": "guard.py", "title": "守护 · 被打就反击",
        "purpose": "每 2 秒轮询五人 attackers / 血量，或收服务端推送；有人被打、战斗中有人血<70%、团灭 → 启动 team_fight --target defend / --revive。",
        "match": ["watch\\guard.py", "watch/guard.py"], "scripts": ["guard.py", "team_fight.py"],
        "logs": ["guard.jsonl", "fight-*.jsonl"], "stop": "GUARD_STOP",
        "start": f'{PY} -I teamfight\\watch\\guard.py',
        "stop_cmd": "New-Item teamfight\\GUARD_STOP", "kind": "reflex",
    },
    {
        "id": "anomaly", "name": "anomaly_monitor.py", "title": "迹象监控 · 22 条规则",
        "purpose": "只读巡检五人与脚本状态：卡位、兜圈、悬空、低血、背包、脚本无声等；告警写 anomaly-monitor.jsonl，需 agent 处理的写 escalations.jsonl。",
        "match": ["anomaly_monitor.py"], "scripts": ["anomaly_monitor.py"],
        "logs": ["anomaly-monitor.jsonl", "escalations.jsonl"], "stop": "logs/anomaly-monitor.STOP",
        "heartbeat": "logs/anomaly-monitor.heartbeat",
        "start": f'{PY} -I teamfight\\anomaly_monitor.py --loop --minutes 240 --debug',
        "stop_cmd": "New-Item teamfight\\logs\\anomaly-monitor.STOP", "kind": "monitor",
    },
    {
        "id": "stuck", "name": "stuck_monitor.py", "title": "卡位监控",
        "purpose": "每 60 秒读五人位置，发现长时间不动或原地打转时记录事件。",
        "match": ["stuck_monitor.py"], "scripts": ["stuck_monitor.py"],
        "logs": ["stuck-monitor.jsonl"], "stop": "logs/stuck-monitor.STOP", "pidfile": "logs/stuck-monitor.pid",
        "start": f'{PY} -I teamfight\\stuck_monitor.py --loop --hours 24',
        "stop_cmd": "New-Item teamfight\\logs\\stuck-monitor.STOP", "kind": "monitor",
    },
    {
        "id": "gear", "name": "gear_monitor.py", "title": "装备监控",
        "purpose": "每 10 分钟比较背包装备与身上装备，记录可升级项。",
        "match": ["gear_monitor.py"], "scripts": ["gear_monitor.py"],
        "logs": ["gear-monitor.jsonl"], "stop": "logs/gear-monitor.STOP",
        "start": f'{PY} -I teamfight\\gear_monitor.py --loop --hours 24',
        "stop_cmd": "New-Item teamfight\\logs\\gear-monitor.STOP", "kind": "monitor",
    },
    {
        "id": "observer", "name": "run_observer.py", "title": "Run 观测 · 评分用时间线",
        "purpose": "--watch 期间每 10 秒记录五人状态与锁持有者到 logs/runs/<run>/timeline.jsonl，供 score_run 评分。",
        "match": ["run_observer.py"], "scripts": ["run_observer.py"],
        "logs": ["runs/*/observer.jsonl", "runs/*/timeline.jsonl"], "stop": None,
        "start": f'{PY} -I teamfight\\run_observer.py --watch --interval 10 --minutes 120',
        "stop_cmd": "（到 --minutes 自行结束，或结束进程）", "kind": "monitor",
    },
    {
        "id": "fight", "name": "team_fight.py", "title": "战斗脚本（单次，由 guard 或 agent 启动）",
        "purpose": "--target defend 反击；--target auto 拉怪；--revive 复活；--loot 搜尸。持 .lock，STOP 文件停止拉怪但不停止自卫。",
        "match": ["team_fight.py"], "scripts": ["team_fight.py"],
        "logs": ["fight-*.jsonl", "team_fight-*.jsonl"], "stop": "STOP", "lock": ".lock",
        "start": f'{PY} -I teamfight\\team_fight.py --target defend --debug',
        "stop_cmd": "New-Item teamfight\\STOP", "kind": "task",
    },
    {
        "id": "farm", "name": "farm.py / quest_run.py", "title": "刷怪 / 任务脚本（单次）",
        "purpose": "farm 按密集点刷任务怪；quest_run 读任务目标后分派到 quests/*.py。持 .lock。",
        "match": ["farm.py", "quest_run.py", "quests\\", "quests/"], "scripts": ["farm.py", "quest_run.py"],
        "logs": ["farm-*.jsonl", "quest_run-*.jsonl", "quest-*.jsonl"], "stop": "STOP", "lock": ".lock",
        "start": f'{PY} -I teamfight\\quest_run.py --quest <id> --dry-run',
        "stop_cmd": "New-Item teamfight\\STOP", "kind": "task",
    },
]
DAEMON_BY_ID = {d["id"]: d for d in DAEMONS}


# ------------------------------------------------------------------ collection ------------------------------------

def utc(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ts else \
        datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_proc_cache = {"t": 0.0, "rows": []}


def python_processes() -> list[dict]:
    """Python processes with command lines (PowerShell, no psutil). Cached 2 s."""
    if time.time() - _proc_cache["t"] < 2:
        return _proc_cache["rows"]
    cmd = ("Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
           "Select-Object ProcessId, CreationDate, CommandLine | ConvertTo-Json -Compress")
    rows = []
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=30)
        data = json.loads(r.stdout or "[]")
        if isinstance(data, dict):
            data = [data]
        for p in data:
            if p and p.get("CommandLine") and "teamfight" in p["CommandLine"]:
                cd = p.get("CreationDate") or ""
                # PowerShell JSON gives "/Date(1764770000000)/"
                ms = int(cd.strip("/Date()")) if cd.startswith("/Date(") else None
                rows.append({"pid": p["ProcessId"], "cmd": p["CommandLine"], "since": utc(ms / 1000) if ms else None})
    except (subprocess.SubprocessError, json.JSONDecodeError, ValueError):
        pass
    _proc_cache.update(t=time.time(), rows=rows)
    return rows


def mtime(p: Path) -> str | None:
    try:
        return utc(p.stat().st_mtime)
    except OSError:
        return None


def latest_logs(patterns: list[str], n: int = 3) -> list[Path]:
    files = []
    for pat in patterns:
        files.extend(LOGS.glob(pat))
    files = [f for f in files if f.is_file()]
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return files[:n]


def daemon_rows() -> list[dict]:
    procs = python_processes()
    out = []
    for d in DAEMONS:
        hits = [p for p in procs if any(m in p["cmd"] for m in d["match"])]
        logs = latest_logs(d["logs"], 1)
        row = {
            "id": d["id"], "name": d["name"], "title": d["title"], "purpose": d["purpose"], "kind": d["kind"],
            "running": bool(hits), "pids": [h["pid"] for h in hits], "since": min((h["since"] or "" for h in hits), default=None),
            "start": d["start"], "stop_cmd": d["stop_cmd"],
            "stop_file": None, "lock": None, "heartbeat": None,
            "last_log": {"file": logs[0].name, "t": mtime(logs[0])} if logs else None,
        }
        if d.get("stop"):
            sp = TEAMFIGHT / d["stop"]
            row["stop_file"] = {"path": d["stop"], "exists": sp.exists(), "t": mtime(sp)}
        if d.get("lock"):
            lp = TEAMFIGHT / d["lock"]
            row["lock"] = {"exists": lp.exists(), "text": lp.read_text(errors="replace")[:60] if lp.exists() else ""}
        if d.get("heartbeat"):
            hp = TEAMFIGHT / d["heartbeat"]
            if hp.exists():
                age = time.time() - hp.stat().st_mtime
                row["heartbeat"] = {"age_s": round(age), "stale": age > 60}
        out.append(row)
    return out


def read_jsonl_tail(p: Path, max_bytes: int = 400_000) -> list[dict]:
    """Last rows of a jsonl file (by bytes, so big files stay cheap)."""
    try:
        size = p.stat().st_size
        with p.open("rb") as f:
            if size > max_bytes:
                f.seek(size - max_bytes)
                f.readline()
            raw = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    rows = []
    for line in raw.splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


# ---- normalising each daemon's own log into one stream: {t, kind, who, name, text, raw} ------------------------

DECISION_PHASES = {"defend", "focus_target", "peel_target", "taunt_decision", "taunt_wait", "taunt_approach",
                   "tank_keep", "flee_decision", "ranged_retreat", "ranged_spread", "melee_spread", "pull_next",
                   "healer_retreat", "cc", "start", "end", "postfight_error"}


def norm_guard(r):
    for k in ("trigger", "defend_result", "revive_result", "wipe_detected", "far_member_attacked", "started",
              "stopped", "stale_lock_removed", "poll_blind", "reenter_world"):
        if k in r:
            kind = "error" if (k == "reenter_world" and r.get("rc")) else ("event" if k in ("started", "stopped") else "decision")
            return {"t": r.get("t"), "kind": kind, "who": r.get("attacked") and ",".join(r["attacked"]) or "", "name": k,
                    "text": json.dumps({x: y for x, y in r.items() if x != "t"}, ensure_ascii=False)[:500]}
    return {"t": r.get("t"), "kind": "detail", "name": "guard", "text": json.dumps(r, ensure_ascii=False)[:500]}


def norm_fight(r):
    ph = r.get("phase")
    if ph in DECISION_PHASES or ph is None:
        body = {k: v for k, v in r.items() if k not in ("t", "phase", "members", "spells")}
        kind = "error" if ph == "postfight_error" else ("event" if ph in ("start", "end") else "decision")
        return {"t": r.get("t"), "kind": kind, "who": r.get("who", ""), "name": ph or "fight",
                "text": json.dumps(body, ensure_ascii=False)[:500]}
    return {"t": r.get("t"), "kind": "detail", "who": r.get("who", ""), "name": ph, "text": json.dumps(r, ensure_ascii=False)[:400]}


def norm_tlog(r):  # LOGGING.md v1 (team_fight-*.jsonl, farm-*.jsonl, quest-*.jsonl)
    k = r.get("kind")
    if k == "call":
        d = r.get("data", {})
        return {"t": r.get("t"), "kind": "call", "who": r.get("who", ""), "name": d.get("tool"),
                "text": f"{d.get('ms')} ms · args={json.dumps(d.get('args'), ensure_ascii=False)[:200]} · "
                        f"{'ok' if d.get('ok', True) else 'ERR ' + str(d.get('err'))[:120]}"}
    kind = {"run_start": "event", "run_end": "event", "event": "event", "action": "action", "decision": "decision",
            "warn": "error", "error": "error"}.get(k, "detail")
    return {"t": r.get("t"), "kind": kind, "who": r.get("who", ""), "name": r.get("name") or k,
            "text": json.dumps(r.get("data", {}), ensure_ascii=False)[:500]}


def norm_monitor(r):  # anomaly / stuck / gear / escalations / observer
    k = r.get("kind") or ("alert" if "rule" in r else "sample")
    kind = {"alert": "decision", "alarm": "error", "interrupt": "error", "agent": "decision", "cleared": "event",
            "stop": "event", "start": "event", "event": "event", "error": "error"}.get(k, "detail")
    body = {x: y for x, y in r.items() if x not in ("t", "kind")}
    return {"t": r.get("t"), "kind": kind, "who": r.get("who", ""), "name": r.get("rule") or r.get("name") or k,
            "text": json.dumps(body, ensure_ascii=False)[:500]}


def normalise(path: Path, r: dict) -> dict:
    n = path.name
    if n == "guard.jsonl":
        row = norm_guard(r)
    elif n.startswith("fight-"):
        row = norm_fight(r)
    elif "v" in r and "seq" in r and "run" in r:
        row = norm_tlog(r)
    else:
        row = norm_monitor(r)
    row["src"] = n
    row.setdefault("who", "")
    return row


def mcp_rows(scripts: list[str], since_t: str | None) -> list[dict]:
    rows = []
    for r in read_jsonl_tail(MCP_TRACE):
        if r.get("script") not in scripts:
            continue
        if since_t and (r.get("t") or "") <= since_t:
            continue
        rows.append({"t": r.get("t"), "kind": "call", "who": r.get("who", ""), "name": r.get("tool"), "src": "mcp-debug.jsonl",
                     "text": f"{r.get('ms')} ms · args={r.get('args')} · " + ("ok · " + str(r.get("result"))[:300] if r.get("ok")
                                                                              else "ERR " + str(r.get("err"))[:200]),
                     "pid": r.get("pid"), "script": r.get("script")})
    return rows


def daemon_logs(did: str, since_t: str | None, limit: int = 400) -> dict:
    d = DAEMON_BY_ID[did]
    rows: list[dict] = []
    for p in latest_logs(d["logs"], 3):
        for r in read_jsonl_tail(p):
            row = normalise(p, r)
            if since_t and (row.get("t") or "") <= since_t:
                continue
            rows.append(row)
    rows.extend(mcp_rows(d["scripts"], since_t))
    rows.sort(key=lambda r: r.get("t") or "")
    rows = rows[-limit:]
    return {"daemon": did, "rows": rows, "last_t": rows[-1]["t"] if rows else since_t,
            "debug": DEBUG_FLAG.exists(), "trace_file": {"exists": MCP_TRACE.exists(), "t": mtime(MCP_TRACE)}}


# ------------------------------------------------------------------ http ------------------------------------------

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # quiet
        pass

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        u = urlsplit(self.path)
        q = parse_qs(u.query)
        if u.path == "/":
            return self._send(200, INDEX_HTML.encode("utf-8"), "text/html; charset=utf-8")
        if u.path == "/api/daemons":
            return self._json({"t": utc(), "teamfight": str(TEAMFIGHT), "debug": DEBUG_FLAG.exists(),
                               "control": {n: (TEAMFIGHT / n).exists() for n in ("STOP", "GUARD_STOP", "SOLO_MODE", ".lock")},
                               "daemons": daemon_rows()})
        if u.path == "/api/logs":
            did = q.get("d", [""])[0]
            if did not in DAEMON_BY_ID:
                return self._json({"error": "unknown daemon"}, 404)
            return self._json(daemon_logs(did, q.get("since", [None])[0]))
        self._json({"error": "not found"}, 404)

    def do_POST(self):
        u = urlsplit(self.path)
        q = parse_qs(u.query)
        if u.path == "/api/debug":
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            if body.get("on"):
                DEBUG_FLAG.write_text(utc(), encoding="utf-8")
            else:
                DEBUG_FLAG.unlink(missing_ok=True)
            return self._json({"debug": DEBUG_FLAG.exists()})
        did = q.get("d", [""])[0]
        if did not in DAEMON_BY_ID:
            return self._json({"error": "unknown daemon"}, 404)
        if u.path == "/api/start":
            return self._json(start_daemon(DAEMON_BY_ID[did]))
        if u.path == "/api/stop":
            return self._json(stop_daemon(DAEMON_BY_ID[did]))
        self._json({"error": "not found"}, 404)


def start_daemon(d: dict) -> dict:
    """Launch the daemon's start command detached, stdout/err to logs/<id>-board.out|.err.
    Clears its own stop file first (and STOP for guard, which otherwise exits at once)."""
    if "<" in d["start"]:
        return {"ok": False, "error": "这个脚本需要参数（任务 ID 等），请在命令行启动"}
    procs = python_processes()
    if any(any(m in p["cmd"] for m in d["match"]) for p in procs):
        return {"ok": False, "error": "已经在运行"}
    cleared = []
    for rel in filter(None, [d.get("stop"), "STOP" if d["id"] == "guard" else None]):
        p = TEAMFIGHT / rel
        if p.exists():
            p.unlink()
            cleared.append(rel)
    LOGS.mkdir(exist_ok=True)
    out = (LOGS / f"{d['id']}-board.out").open("a", encoding="utf-8")
    err = (LOGS / f"{d['id']}-board.err").open("a", encoding="utf-8")
    try:
        proc = subprocess.Popen(d["start"], shell=True, cwd=str(TEAMFIGHT.parent), stdout=out, stderr=err,
                                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0))
    except OSError as e:
        return {"ok": False, "error": str(e)}
    _proc_cache["t"] = 0  # refresh the process list on the next poll
    return {"ok": True, "pid": proc.pid, "cleared": cleared, "cmd": d["start"]}


def stop_daemon(d: dict) -> dict:
    """Ask the daemon to stop the way it expects: create its stop file. No kill."""
    if not d.get("stop"):
        return {"ok": False, "error": "这个脚本没有停止文件，请结束进程"}
    p = TEAMFIGHT / d["stop"]
    p.parent.mkdir(exist_ok=True)
    p.write_text(utc(), encoding="utf-8")
    _proc_cache["t"] = 0
    return {"ok": True, "stop_file": d["stop"]}


# ------------------------------------------------------------------ page -------------------------------------------

INDEX_HTML = r"""<!doctype html>
<html lang="zh"><head><meta charset="utf-8"><title>WoW 五人队 · 守护进程</title>
<style>
:root{--bg:#0f1115;--card:#171a21;--line:#262b36;--txt:#e6e8ee;--mut:#8b93a7;--ok:#2ecc71;--bad:#ff5c5c;--warn:#f5b84b;--acc:#5b8cff}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font:14px/1.5 "Segoe UI",system-ui,sans-serif}
header{display:flex;align-items:center;gap:16px;padding:16px 24px;border-bottom:1px solid var(--line);position:sticky;top:0;background:var(--bg);z-index:5}
header h1{font-size:18px;margin:0;font-weight:600}header .sub{color:var(--mut);font-size:12px}
.spacer{flex:1}.chip{border:1px solid var(--line);border-radius:999px;padding:3px 10px;font-size:12px;color:var(--mut)}
.chip.on{border-color:var(--ok);color:var(--ok)}.chip.bad{border-color:var(--bad);color:var(--bad)}
.toggle{cursor:pointer;user-select:none}
main{padding:20px 24px;display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;display:flex;flex-direction:column;gap:10px}
.card .top{display:flex;align-items:center;gap:10px}.card h2{font-size:15px;margin:0;font-weight:600}.card .name{color:var(--mut);font-size:12px}
.dot{width:10px;height:10px;border-radius:50%;background:var(--bad);box-shadow:0 0 0 3px rgba(255,92,92,.15)}
.dot.on{background:var(--ok);box-shadow:0 0 0 3px rgba(46,204,113,.18);animation:pulse 1.6s infinite}
@keyframes pulse{0%{box-shadow:0 0 0 3px rgba(46,204,113,.18)}50%{box-shadow:0 0 0 6px rgba(46,204,113,.05)}100%{box-shadow:0 0 0 3px rgba(46,204,113,.18)}}
.purpose{color:var(--mut);font-size:12.5px}.meta{display:grid;grid-template-columns:auto 1fr;gap:3px 10px;font-size:12px}
.meta b{color:var(--mut);font-weight:500}.tag{display:inline-block;padding:1px 7px;border-radius:6px;font-size:11px;border:1px solid var(--line);color:var(--mut)}
.tag.bad{border-color:var(--bad);color:var(--bad)}.tag.warn{border-color:var(--warn);color:var(--warn)}
pre.cmd{margin:0;background:#0b0d12;border:1px solid var(--line);border-radius:8px;padding:8px 10px;font:12px/1.4 Consolas,monospace;white-space:pre-wrap;word-break:break-all;color:#cfd6e6}
.row{display:flex;gap:8px;align-items:center}.btn{background:transparent;border:1px solid var(--line);color:var(--txt);border-radius:8px;padding:6px 12px;cursor:pointer;font-size:13px}
.btn:hover{border-color:var(--acc);color:var(--acc)}.btn.pri{border-color:var(--acc);color:var(--acc)}
.btn.go{background:var(--ok);border-color:var(--ok);color:#06240f;font-weight:600}.btn.go:hover{filter:brightness(1.1);color:#06240f}
.btn.danger{border-color:var(--bad);color:var(--bad)}.btn:disabled{opacity:.4;cursor:not-allowed}
.msg{font-size:12px;min-height:16px;color:var(--mut)}.msg.ok{color:var(--ok)}.msg.bad{color:var(--bad)}
/* drawer */
#mask{position:fixed;inset:0;background:rgba(0,0,0,.45);display:none;z-index:9}#mask.show{display:block}
#drawer{position:fixed;top:0;right:0;height:100vh;width:min(880px,92vw);background:var(--card);border-left:1px solid var(--line);transform:translateX(100%);transition:transform .22s ease;z-index:10;display:flex;flex-direction:column}
#drawer.show{transform:none}
#drawer .hd{display:flex;align-items:center;gap:10px;padding:14px 18px;border-bottom:1px solid var(--line)}
#drawer .hd h3{margin:0;font-size:15px}#drawer .hd .sub{color:var(--mut);font-size:12px}
.filters{display:flex;gap:6px;padding:10px 18px;border-bottom:1px solid var(--line);flex-wrap:wrap;align-items:center}
.f{cursor:pointer;border:1px solid var(--line);border-radius:999px;padding:2px 10px;font-size:12px;color:var(--mut);user-select:none}
.f.on{color:var(--txt);border-color:var(--acc)}.f.k-call.on{border-color:#7fb3ff}.f.k-decision.on{border-color:var(--warn)}.f.k-event.on{border-color:var(--ok)}.f.k-error.on{border-color:var(--bad)}.f.k-detail.on{border-color:var(--mut)}
#log{flex:1;overflow:auto;padding:8px 0;font:12px/1.45 Consolas,"Cascadia Mono",monospace}
.ln{display:grid;grid-template-columns:86px 64px 90px 1fr;gap:8px;padding:3px 18px;border-bottom:1px solid #1d212b}
.ln:hover{background:#1c2029}.ln .t{color:var(--mut)}.ln .k{font-weight:600}.ln .w{color:#b9c2d8}.ln .x{white-space:pre-wrap;word-break:break-all;color:#d7dce8}
.ln.k-call .k{color:#7fb3ff}.ln.k-decision .k{color:var(--warn)}.ln.k-event .k{color:var(--ok)}.ln.k-error .k{color:var(--bad)}.ln.k-action .k{color:#c48bff}.ln.k-detail .k{color:var(--mut)}
.ln .n{color:#9fe3c3}.empty{color:var(--mut);padding:30px;text-align:center}
.ft{padding:8px 18px;border-top:1px solid var(--line);font-size:12px;color:var(--mut);display:flex;gap:14px;align-items:center}
</style></head><body>
<header>
  <div><h1>WoW 五人队 · 守护进程</h1><div class="sub" id="sub">加载中…</div></div>
  <div class="spacer"></div>
  <span class="chip" id="c-lock">.lock</span><span class="chip" id="c-stop">STOP</span><span class="chip" id="c-gstop">GUARD_STOP</span><span class="chip" id="c-solo">SOLO_MODE</span>
  <span class="chip toggle" id="c-debug" title="开关 teamfight/DEBUG：开启后 lib/wowmcp.py 记录每次 MCP 调用到 logs/mcp-debug.jsonl">MCP 调用追踪：…</span>
</header>
<main id="list"></main>

<div id="mask"></div>
<aside id="drawer">
  <div class="hd"><div><h3 id="d-title">实时日志</h3><div class="sub" id="d-sub"></div></div><div class="spacer"></div>
    <label class="sub"><input type="checkbox" id="follow" checked> 自动滚动</label>
    <button class="btn" id="clear">清屏</button><button class="btn" id="close">关闭</button></div>
  <div class="filters">
    <span class="f on k-call" data-k="call">MCP 调用</span><span class="f on k-decision" data-k="decision">关键判断</span>
    <span class="f on k-event" data-k="event">事件</span><span class="f on k-action" data-k="action">动作</span>
    <span class="f on k-error" data-k="error">错误/告警</span><span class="f k-detail" data-k="detail">细节</span>
    <span class="spacer"></span><input id="q" placeholder="过滤：角色 / 工具 / 文本" style="background:#0b0d12;border:1px solid var(--line);color:var(--txt);border-radius:8px;padding:4px 10px;font-size:12px;width:220px">
  </div>
  <div id="log"></div>
  <div class="ft"><span id="d-count">0 行</span><span id="d-src"></span><span class="spacer"></span><span id="d-hint"></span></div>
</aside>

<script>
const $=s=>document.querySelector(s);
let daemons=[], current=null, since=null, timer=null, kinds=new Set(['call','decision','event','action','error']), lines=[];
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const hhmmss=t=>t?t.slice(11,23):'';

async function loadDaemons(){
  const r=await fetch('/api/daemons'); const j=await r.json(); daemons=j.daemons;
  $('#sub').textContent=`${j.teamfight} · 刷新于 ${j.t}`;
  const c=j.control; chip('#c-lock',c['.lock'],'bad'); chip('#c-stop',c.STOP,'bad'); chip('#c-gstop',c.GUARD_STOP,'bad'); chip('#c-solo',c.SOLO_MODE,'bad');
  const d=$('#c-debug'); d.textContent='MCP 调用追踪：'+(j.debug?'开':'关'); d.className='chip toggle '+(j.debug?'on':'');
  $('#list').innerHTML=daemons.map(card).join('');
  document.querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>openDrawer(b.dataset.open));
  document.querySelectorAll('[data-start]').forEach(b=>b.onclick=()=>act('/api/start',b.dataset.start));
  document.querySelectorAll('[data-stop]').forEach(b=>b.onclick=()=>act('/api/stop',b.dataset.stop));
  document.querySelectorAll('[data-copy]').forEach(b=>b.onclick=()=>{navigator.clipboard.writeText(b.dataset.copy);b.textContent='已复制';setTimeout(()=>b.textContent='复制命令',1200)});
}
function chip(sel,on,cls){const e=$(sel);e.className='chip '+(on?cls:'');}
function card(d){
  const st=d.running?`<span class="dot on"></span>`:`<span class="dot"></span>`;
  const sf=d.stop_file?`<b>停止文件</b><span>${d.stop_file.exists?`<span class="tag bad">存在</span> ${esc(d.stop_file.path)} · ${esc(d.stop_file.t||'')}`:`无（${esc(d.stop_file.path)}）`}</span>`:'';
  const lk=d.lock?`<b>.lock</b><span>${d.lock.exists?`<span class="tag warn">持有</span> ${esc(d.lock.text)}`:'空闲'}</span>`:'';
  const hb=d.heartbeat?`<b>心跳</b><span>${d.heartbeat.stale?`<span class="tag bad">过期 ${d.heartbeat.age_s}s</span>`:`${d.heartbeat.age_s}s 前`}</span>`:'';
  const ll=d.last_log?`<b>最近日志</b><span>${esc(d.last_log.file)} · ${esc(d.last_log.t||'')}</span>`:`<b>最近日志</b><span>—</span>`;
  const pid=d.running?`<b>PID</b><span>${d.pids.join(', ')} · 自 ${esc(d.since||'?')}</span>`:`<b>状态</b><span style="color:var(--bad)">未运行</span>`;
  const canStart=!d.start.includes('<');
  const act=d.running
    ?`<button class="btn danger" data-stop="${d.id}" ${d.stop_file?'':'disabled title="没有停止文件，请结束进程"'}>停止</button>`
    :`<button class="btn go" data-start="${d.id}" ${canStart?'':'disabled title="需要参数，请在命令行启动"'}>启动</button>`;
  return `<section class="card">
    <div class="top">${st}<div><h2>${esc(d.title)}</h2><div class="name">${esc(d.name)} · <span class="tag">${esc(d.kind)}</span></div></div></div>
    <div class="purpose">${esc(d.purpose)}</div>
    <div class="meta">${pid}${sf}${lk}${hb}${ll}</div>
    <pre class="cmd">${esc(d.start)}</pre>
    <div class="row">${act}<button class="btn pri" data-open="${d.id}">实时日志</button><button class="btn" data-copy="${esc(d.start)}">复制命令</button><span class="name" title="停止方法">停止：${esc(d.stop_cmd)}</span></div>
    <div class="msg" id="msg-${d.id}"></div>
  </section>`;
}
async function act(path,id){
  const m=document.getElementById('msg-'+id); m.textContent='…';
  const r=await fetch(`${path}?d=${id}`,{method:'POST'}); const j=await r.json();
  m.textContent=j.ok?(path==='/api/start'?`已启动 PID ${j.pid}${j.cleared?.length?'，已清除 '+j.cleared.join(', '):''}`:`已写入 ${j.stop_file}，等脚本自行退出`):'失败：'+j.error;
  m.className='msg '+(j.ok?'ok':'bad'); setTimeout(loadDaemons,1500);
}
$('#c-debug').onclick=async()=>{const on=!$('#c-debug').classList.contains('on');await fetch('/api/debug',{method:'POST',body:JSON.stringify({on})});loadDaemons();};

function openDrawer(id){
  current=id; since=null; lines=[]; $('#log').innerHTML='';
  const d=daemons.find(x=>x.id===id); $('#d-title').textContent=`实时日志 · ${d.title}`; $('#d-sub').textContent=d.name;
  $('#mask').classList.add('show'); $('#drawer').classList.add('show'); poll(); timer=setInterval(poll,2000);
}
function closeDrawer(){$('#mask').classList.remove('show');$('#drawer').classList.remove('show');clearInterval(timer);timer=null;current=null;}
$('#close').onclick=closeDrawer; $('#mask').onclick=closeDrawer; $('#clear').onclick=()=>{lines=[];render();};
document.querySelectorAll('.f').forEach(f=>f.onclick=()=>{f.classList.toggle('on');const k=f.dataset.k;f.classList.contains('on')?kinds.add(k):kinds.delete(k);render();});
$('#q').oninput=render;

async function poll(){
  if(!current) return;
  const r=await fetch(`/api/logs?d=${current}${since?'&since='+encodeURIComponent(since):''}`); const j=await r.json();
  if(j.rows.length){ lines.push(...j.rows); if(lines.length>3000) lines=lines.slice(-3000); since=j.last_t; render(); }
  $('#d-hint').textContent = j.debug ? 'MCP 追踪已开' : '提示：打开右上「MCP 调用追踪」后才会出现 MCP 调用行（需在守护启动前或启动后 3 秒内生效）';
}
function render(){
  const q=$('#q').value.trim().toLowerCase();
  const rows=lines.filter(l=>kinds.has(l.kind)&&(!q||`${l.who} ${l.name} ${l.text}`.toLowerCase().includes(q)));
  $('#log').innerHTML = rows.length? rows.map(l=>`<div class="ln k-${esc(l.kind)}"><span class="t">${esc(hhmmss(l.t))}</span><span class="k">${esc(label(l.kind))}</span><span class="w">${esc(l.who||'')}</span><span class="x"><span class="n">${esc(l.name||'')}</span> ${esc(l.text)}</span></div>`).join('') : `<div class="empty">暂无日志。守护未运行时这里只显示历史文件的尾部。</div>`;
  $('#d-count').textContent=`${rows.length} / ${lines.length} 行`;
  const srcs=[...new Set(lines.map(l=>l.src))]; $('#d-src').textContent=srcs.length?'来源：'+srcs.join('，'):'';
  if($('#follow').checked){const g=$('#log');g.scrollTop=g.scrollHeight;}
}
const label=k=>({call:'MCP',decision:'判断',event:'事件',action:'动作',error:'错误',detail:'细节'}[k]||k);
loadDaemons(); setInterval(loadDaemons,5000);
</script></body></html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--open", action="store_true")
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    url = f"http://127.0.0.1:{a.port}/"
    print("daemon board:", url, "| teamfight:", TEAMFIGHT, flush=True)
    if a.open:
        threading.Timer(0.6, webbrowser.open, (url,)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
