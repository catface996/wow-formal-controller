"""Summarise the module logs since a time: python scripts/observe_logs.py [--since 2026-12-04T13:09:00]
Read-only. Per guard: actions by tree node, failures with the server's reason, holds, observe on/off, rule
errors; collector: rounds, slow rounds, members that could not be read; common: main changes."""
import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
MEMBERS = ["Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"]


def read(name, since):
    p = LOGS / f"{name}.jsonl"
    out = []
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("t", "") >= since:
            out.append(r)
    return out


def why(res):
    tried = res.get("tried") or []
    if tried:
        return " -> ".join(f"{t.get('spell')}({t.get('skip') or t.get('why') or ('ok' if t.get('ok') else '?')}"
                           f"{': ' + str(t.get('error'))[:60] if t.get('error') else ''})" for t in tried)
    return str(res.get("error") or "")[:100]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2026-12-04T13:09:00")
    ap.add_argument("--tail", type=int, default=6, help="last N actions per guard")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    col = read("collector", a.since)
    summ = [r["summary"] for r in col if "summary" in r]
    print(f"== collector: {len(col)} lines, {len(summ)} summaries")
    for s in summ:
        print(f"   {s.get('rounds')} rounds/{s.get('seconds')} s, avg {s.get('round_ms_avg')} ms, max {s.get('round_ms_max')} ms, "
              f"look_failed {s.get('look_failed')}, status_failed {s.get('status_failed')}, errors {s.get('errors')}")
    for r in col:
        if r.get("member") or r.get("round_error") or r.get("config_error") or r.get("exit"):
            print("   ", r["t"][11:19], json.dumps({k: v for k, v in r.items() if k != "t"}, ensure_ascii=False)[:160])

    com = read("common", a.since)
    print(f"== common: {len(com)} lines")
    for r in com:
        if "main" in r and "was" in r:
            print(f"    {r['t'][11:19]} main {r.get('was')} -> {r.get('main')} ({r.get('why')})")
        elif r.get("round_error") or r.get("stage_error") or r.get("stage_ok") or r.get("exit"):
            print("   ", r["t"][11:19], json.dumps(r, ensure_ascii=False)[:160])

    for m in MEMBERS:
        recs = read(f"decide_{m}", a.since)
        acts = [r for r in recs if "action" in r]
        fails = [r for r in acts if (r.get("result") or {}).get("ok") is False]
        by = collections.Counter(r["by"].split("/", 1)[-1] for r in acts)
        holds = collections.Counter(r["hold"].split("/", 1)[-1] for r in recs if "hold" in r)
        obs = [r for r in recs if "observe" in r]
        errs = [r for r in recs if r.get("rule_errors") or r.get("round_error") or r.get("exit")]
        summ = [r["summary"] for r in recs if "summary" in r]
        print(f"== {m}: actions {len(acts)}, failed {len(fails)}, observe {len(obs)}, errors {len(errs)}")
        print("   actions by node:", dict(by.most_common()))
        if holds:
            print("   hold nodes:", dict(holds.most_common(6)))
        for s in summ:
            print(f"   summary: {s.get('passes')} passes, {s.get('actions')} actions, {s.get('failed')} failed, "
                  f"latency avg {s.get('latency_ms_avg')} ms max {s.get('latency_ms_max')} ms")
        reasons = collections.Counter(why(r.get("result") or {}) for r in fails)
        for txt, n in reasons.most_common(8):
            print(f"   fail x{n}: {txt}")
        for r in obs:
            print(f"   observe {r['t'][11:19]} {r['observe']}")
        for r in errs[:5]:
            print("   !", r["t"][11:19], json.dumps({k: v for k, v in r.items() if k != "t"}, ensure_ascii=False)[:200])
        for r in acts[-a.tail:]:
            res = r.get("result") or {}
            print(f"   {r['t'][11:19]} {r['by'].split('/', 1)[-1]}: {json.dumps(r['action'], ensure_ascii=False)[:120]} -> "
                  f"{'ok' if res.get('ok') else 'dry' if res.get('ok') is None else 'FAIL ' + why(res)[:80]}")


if __name__ == "__main__":
    main()
