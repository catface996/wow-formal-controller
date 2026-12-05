"""Healer-under-attack status page.

Builds a self-contained HTML page that shows
  1. the agreed response plan when Owenheal is attacked (static, from the ontology rules),
  2. which part of that plan each teamfight script implements (static, from the source),
  3. whether those scripts are running right now (live: processes, control files, recent logs).

Reads only; never drives the game and never writes the ontology.

    python scripts/healer_defense_page.py            # write ../healer-defense.html once
    python scripts/healer_defense_page.py --watch    # rewrite every 10 s (page auto-refreshes)
    python scripts/healer_defense_page.py --open     # also open it in the browser
"""
from __future__ import annotations

import argparse
import html
import json
import os
import subprocess
import sys
import time
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

TEAMFIGHT = Path(os.environ.get("TEAMFIGHT_DIR", r"C:\Users\Administrator\Desktop\wow\teamfight"))
OUT = Path(__file__).resolve().parents[1] / "healer-defense.html"
REFRESH_S = 10

# ---------------------------------------------------------------- static knowledge (ontology + source) ----------

PLAN = [
    ("0", "触发", "guard.py 轮询 2 秒或收到服务端推送；Owenheal 的 attackers>0，或有人战斗中且任一活人血量<70%。",
     "guard.py: poll/stream → run team_fight.py --target defend"),
    ("1", "牧师自保，不跑远",
     "Owenheal 向坦克身后 6 码退（让怪经过坦克嘲讽 5 码范围）；血量<40% 先给自己/被打者套 PW:Shield；蓝<20% 只救急。",
     "positions.ranged_retreat（RETREAT_BEHIND_YD=6）；roles.act_healer"),
    ("2", "坦克接怪",
     "Owentank 嘲讽打牧师的怪（taunt_target 把打牧师的怪排第一），嘲讽后盯住它 6 秒；怪在 5 码外时先等牧师把它带过来，不自己冲过去。",
     "combat.taunt_target / TAUNT_HOLD_S=6 / taunt_wait"),
    ("3", "盗贼、圣骑剥怪",
     "Owenblade、Owenlight 打「正在打牧师、血最少」的那只；牧师血<70% 且还有第二只在打牧师时，盗贼对第二只用 Gouge。",
     "combat.peel_target / gouge_target（GOUGE_HEALER_HP=70）"),
    ("4", "全队集火",
     "≥3 只攻击者时，全队统一杀打牧师的怪，其次血最少的怪；法师从远处输出，不拉新怪。",
     "combat.focus_target（FOCUS_MIN_ATTACKERS=3，why=attacks_healer）"),
    ("5", "副疗接手",
     "牧师自救时 Owenlight 接手坦克治疗；队伍稳住后再恢复光环、祝福与近战。",
     "本体规则 combat-role-priorities；脚本中 act_paladin 按血线治疗（无显式切换）"),
    ("6", "撤退门禁",
     "只有活人血<25% 且攻击者高 4 级以上或 ≥5 只时才撤；撤退时坦克站住嘲讽，确认全员跟上。",
     "combat.flee_check（FLEE_HP_PCT=25）；经验 fled_high_level"),
    ("7", "战后",
     "no_enemies 后搜尸、回血、换装、集合；结果写 fight-*.jsonl 与 guard.jsonl。",
     "team_fight 战后流程；guard.jsonl defend_result"),
]

RULES = [
    ("wow:team:owen-five:rule:combat-role-priorities:v1", "五人战斗原则 · 各角色第一目标（坦克不让怪持续打治疗；牧师先自保；圣骑兜血线）"),
    ("wow:rule:multi-attacker-focus-dps:v1", "原则 · 被多人攻击时，优先攻击输出"),
    ("wow:rule:engage-in-winrate", "规则 · 交战中估胜率，不利快撤"),
    ("wow:command:defend:v1", "Command · defend（被打就还手，守护常驻）"),
    ("wow:anomaly:low-hp:v1", "异常场景 · 低血与掉血过快 → defend"),
    ("wow:eval:urgent:u04-attacked-while-guard-down:v1", "即时事件 U04 · 守护失效期间被攻击（T0，5–10 秒）"),
]

SCRIPTS = {
    "guard": {"label": "watch/guard.py（守护，常驻）", "match": ("guard.py",), "stop": "GUARD_STOP"},
    "team_fight": {"label": "team_fight.py --target defend（单次反击）", "match": ("team_fight.py",), "stop": "STOP"},
    "anomaly": {"label": "anomaly_monitor.py（迹象监控，只读）", "match": ("anomaly_monitor.py",), "stop": "logs/anomaly_monitor.STOP"},
}

# ---------------------------------------------------------------- live collection -------------------------------


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def python_processes() -> list[dict]:
    """Python processes with command lines, via PowerShell (no psutil dependency)."""
    cmd = ("Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
           "Select-Object ProcessId, CreationDate, CommandLine | ConvertTo-Json -Compress")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=30)
        data = json.loads(r.stdout or "[]")
    except (subprocess.SubprocessError, json.JSONDecodeError):
        return []
    if isinstance(data, dict):
        data = [data]
    return [p for p in data if p and p.get("CommandLine")]


def script_status(procs: list[dict]) -> dict:
    out = {}
    for key, s in SCRIPTS.items():
        hits = [p for p in procs if any(m in p["CommandLine"] and "teamfight" in p["CommandLine"] for m in s["match"])]
        stop_file = TEAMFIGHT / s["stop"]
        out[key] = {
            "label": s["label"],
            "running": bool(hits),
            "pids": [p["ProcessId"] for p in hits],
            "stop_file": stop_file.exists(),
            "stop_file_mtime": file_mtime(stop_file),
        }
    return out


def file_mtime(p: Path) -> str | None:
    try:
        return datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    except OSError:
        return None


def tail_jsonl(p: Path, n: int) -> list[dict]:
    if not p.exists():
        return []
    rows = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]:
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def guard_summary() -> dict:
    rows = tail_jsonl(TEAMFIGHT / "logs" / "guard.jsonl", 400)
    last = {"started": None, "stopped": None, "trigger": None, "defend_result": None, "error": None}
    for r in rows:
        t = r.get("t")
        if r.get("started"):
            last["started"] = t
        if r.get("stopped"):
            last["stopped"] = t
        if "trigger" in r:
            last["trigger"] = r
        if "defend_result" in r:
            last["defend_result"] = r
        if r.get("reenter_world") is not None and r.get("rc"):
            last["error"] = r
    return last


def latest_fight() -> dict | None:
    logs = sorted((TEAMFIGHT / "logs").glob("fight-*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in logs:
        rows = tail_jsonl(p, 5000)
        if not rows:
            continue
        healer_rows = [r for r in rows if r.get("phase") in
                       ("defend", "peel_target", "taunt_decision", "focus_target", "flee_decision", "end")
                       or (r.get("phase") in ("ranged_retreat", "ranged_spread") and r.get("who") == "Owenheal")]
        end = next((r for r in reversed(rows) if r.get("phase") == "end"), None)
        start = next((r for r in rows if r.get("phase") == "start"), None)
        return {"file": p.name, "mtime": file_mtime(p), "start": start, "end": end, "rows": healer_rows[:40],
                "total": len(rows)}
    return None


def control_files() -> dict:
    names = ["GUARD_STOP", "STOP", "SOLO_MODE", ".lock", "EXCLUDE"]
    out = {}
    for n in names:
        p = TEAMFIGHT / n
        out[n] = {"exists": p.exists(), "mtime": file_mtime(p),
                  "text": p.read_text(errors="replace")[:80] if p.exists() and p.is_file() else ""}
    return out


# ---------------------------------------------------------------- rendering --------------------------------------


def esc(x) -> str:
    return html.escape("" if x is None else str(x))


def pill(ok: bool, yes="运行中", no="未运行") -> str:
    return f'<span class="pill {"ok" if ok else "bad"}">{yes if ok else no}</span>'


def render(st: dict, guard: dict, fight: dict | None, ctrl: dict) -> str:
    g = st["guard"]
    protected = g["running"] and not ctrl["GUARD_STOP"]["exists"]
    verdict = ("守护在跑：Owenheal 被打会在 2 秒内触发 defend。" if protected else
               "守护没有在跑：现在 Owenheal 被打不会有脚本反击，只有角色 agent 手动处理。")
    rows = "".join(
        f"<tr><td>{esc(n)}</td><td>{esc(step)}</td><td>{esc(what)}</td><td><code>{esc(code)}</code></td></tr>"
        for n, step, what, code in PLAN)
    rules = "".join(f"<li><code>{esc(k)}</code> — {esc(v)}</li>" for k, v in RULES)
    scripts = "".join(
        f"<tr><td>{esc(s['label'])}</td><td>{pill(s['running'])}</td><td>{esc(', '.join(map(str, s['pids'])) or '—')}</td>"
        f"<td>{'<b>存在</b> ' + esc(s['stop_file_mtime']) if s['stop_file'] else '无'}</td></tr>"
        for s in st.values())
    ctrl_rows = "".join(
        f"<tr><td><code>{esc(n)}</code></td><td>{'存在' if c['exists'] else '无'}</td><td>{esc(c['mtime'] or '')}</td>"
        f"<td>{esc(c['text'])}</td></tr>" for n, c in ctrl.items())

    def j(x):
        return esc(json.dumps(x, ensure_ascii=False)[:700]) if x else "—"

    fight_html = "<p>没有找到 fight-*.jsonl。</p>"
    if fight:
        frows = "".join(
            f"<tr><td>{esc(r.get('t'))}</td><td>{esc(r.get('phase'))}</td>"
            f"<td><code>{esc(json.dumps({k: v for k, v in r.items() if k not in ('t', 'phase', 'members', 'spells')}, ensure_ascii=False)[:300])}</code></td></tr>"
            for r in fight["rows"])
        end = fight["end"] or {}
        fight_html = (
            f"<p>文件 <code>{esc(fight['file'])}</code>，最后写入 {esc(fight['mtime'])}，{fight['total']} 行；"
            f"结束原因 <b>{esc(end.get('reason', '未结束'))}</b>。</p>"
            f"<table><tr><th>时间</th><th>阶段</th><th>内容</th></tr>{frows}</table>")

    return f"""<!doctype html>
<html lang="zh"><head><meta charset="utf-8"><meta http-equiv="refresh" content="{REFRESH_S}">
<title>Owenheal 被攻击 · 方案与脚本状态</title>
<style>
body{{font:14px/1.5 system-ui,Segoe UI,Arial;margin:24px;max-width:1200px;color:#222}}
h1{{font-size:20px}} h2{{font-size:16px;margin-top:28px;border-bottom:1px solid #ddd;padding-bottom:4px}}
table{{border-collapse:collapse;width:100%;margin:8px 0}} th,td{{border:1px solid #ddd;padding:6px 8px;vertical-align:top;text-align:left}}
th{{background:#f4f4f4}} code{{font-size:12px;background:#f6f6f6;padding:1px 4px;word-break:break-all}}
.pill{{padding:2px 8px;border-radius:10px;color:#fff;font-size:12px}} .ok{{background:#2e7d32}} .bad{{background:#c62828}}
.verdict{{padding:12px 16px;border-radius:6px;margin:12px 0;font-size:15px}}
.verdict.ok{{background:#e8f5e9;border:1px solid #2e7d32}} .verdict.bad{{background:#ffebee;border:1px solid #c62828}}
.muted{{color:#666;font-size:12px}}
</style></head><body>
<h1>Owenheal（治疗）被攻击时的方案与脚本状态</h1>
<p class="muted">生成于 {esc(utc_now())}，每 {REFRESH_S} 秒刷新。数据来源：<code>{esc(TEAMFIGHT)}</code> 下的进程、控制文件和日志。本页只读，不操作游戏。</p>

<div class="verdict {"ok" if protected else "bad"}"><b>当前结论：</b>{esc(verdict)}</div>

<h2>一、最优方案（按本体规则与现有脚本整理）</h2>
<p>原则顺序：全队安全 → 一次完成 → 效率。治疗被打时的核心是「牧师不死、怪回到坦克身上、全队集火打牧师的怪」，撤退只在明确打不过时。</p>
<table><tr><th>#</th><th>步骤</th><th>做什么</th><th>脚本里对应的实现</th></tr>{rows}</table>
<p>依据的本体记录：</p><ul>{rules}</ul>

<h2>二、能否写成脚本</h2>
<p>已经是脚本。<code>watch/guard.py</code> 常驻检测「有人被打」或「战斗中有人血量&lt;70%」，然后启动 <code>team_fight.py --target defend</code>；
defend 循环里实现了上表第 1–7 步（牧师后撤、坦克嘲讽、剥怪、集火、撤退门禁、战后拾取）。
没有脚本化的部分：第 5 步「副疗显式接手坦克治疗」只写在本体规则里，脚本中圣骑按血线治疗，没有角色切换逻辑；
以及 U04 指出的「守护死人开关」（守护停了没人兜底）尚未实现。</p>

<h2>三、脚本现在是否在执行</h2>
<table><tr><th>脚本</th><th>状态</th><th>PID</th><th>停止文件</th></tr>{scripts}</table>
<h3>控制文件</h3>
<table><tr><th>文件</th><th>存在</th><th>修改时间</th><th>内容</th></tr>{ctrl_rows}</table>
<h3>guard.jsonl 最近记录</h3>
<table>
<tr><th>最后一次启动</th><td>{esc(guard['started'] or '—')}</td></tr>
<tr><th>最后一次停止</th><td>{esc(guard['stopped'] or '—')}</td></tr>
<tr><th>最后一次触发</th><td><code>{j(guard['trigger'])}</code></td></tr>
<tr><th>最后一次 defend 结果</th><td><code>{j(guard['defend_result'])}</code></td></tr>
<tr><th>最后一次错误</th><td><code>{j(guard['error'])}</code></td></tr>
</table>

<h2>四、最近一场战斗中与治疗相关的决策</h2>
{fight_html}

<h2>五、怎么启动守护</h2>
<pre><code>cd {esc(TEAMFIGHT.parent)}
Remove-Item teamfight\\GUARD_STOP, teamfight\\STOP -ErrorAction SilentlyContinue
Start-Process python -ArgumentList '-I','teamfight\\watch\\guard.py' -RedirectStandardOutput teamfight\\logs\\guard.out -RedirectStandardError teamfight\\logs\\guard.err
# 停止：New-Item teamfight\\GUARD_STOP</code></pre>
<p class="muted">启动前确认没有 --travel 在跑（两者抢锁），且 scenes/enter_world.py 存在（上次运行时该文件缺失，掉线重进失败）。</p>
</body></html>"""


def build() -> Path:
    procs = python_processes()
    page = render(script_status(procs), guard_summary(), latest_fight(), control_files())
    OUT.write_text(page, encoding="utf-8")
    return OUT


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--watch", action="store_true", help="rebuild every %d s" % REFRESH_S)
    ap.add_argument("--open", action="store_true", help="open the page in the browser")
    args = ap.parse_args()
    p = build()
    print(p)
    if args.open:
        webbrowser.open(p.as_uri())
    while args.watch:
        time.sleep(REFRESH_S)
        try:
            build()
        except Exception as e:  # noqa: BLE001
            print("rebuild failed:", e, file=sys.stderr)


if __name__ == "__main__":
    main()
