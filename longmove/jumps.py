"""python3 -m longmove.jumps [--since 2026-12-13T10:00] [--json]: every start jump (engine._jump_off, wow commander
msg_cc656844fa69) in logs/longmove.jsonl with its why and its result, for the review of the false ones the commander
asked for (msg_8621aacae4fd: start_jump_dz 2 yd is loose; review after about 20). Read-only.

A jump's why: the plan's status and end, where the main stood, the lowest point known near and how high each one who
jumped stood over it; its result (start_jump_result): the plan after the jumps went (ok) or still could not leave."""
import argparse
import json
import sys
from pathlib import Path

LOG = Path(__file__).resolve().parents[1] / "logs" / "longmove.jsonl"


def read(path=LOG, since=None):
    """-> [{"t", "status", "end", "at", "low", "high", "sent", "result": {ok, status, total_yd} or None}]."""
    out, open_ = [], None
    try:
        f = open(path, encoding="utf-8")
    except OSError:
        return out
    with f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if since and str(d.get("t", "")) < since:
                continue
            e = d.get("event")
            if e == "start_jump":
                open_ = {k: d.get(k) for k in ("t", "status", "end", "at", "low", "high", "sent")}
                open_["result"] = None
                out.append(open_)
            elif e == "start_jump_result" and open_ is not None and open_["result"] is None:
                open_["result"] = {k: d.get(k) for k in ("ok", "status", "total_yd")}
            elif e in ("stop", "end") and open_ is not None and open_["result"] is None:
                open_["result"] = {"ok": False, "status": f"move {e} before the plan: {str(d.get('why'))[:60]}"}
    return out


def summary(rows):
    ok = sum(1 for r in rows if (r["result"] or {}).get("ok"))
    return {"jumps": len(rows), "ok": ok, "not_ok": len(rows) - ok}


def main(argv=None, path=LOG):
    ap = argparse.ArgumentParser(prog="python3 -m longmove.jumps")
    ap.add_argument("--since", help="UTC prefix, e.g. 2026-12-13T10:00")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows = read(path, a.since)
    if a.json:
        print(json.dumps({"rows": rows, "summary": summary(rows)}, ensure_ascii=False, indent=1))
        return 0
    for r in rows:
        res = r["result"] or {}
        mark = "通" if res.get("ok") else ("不通" if res else "?")
        print(f"{str(r['t'])[:19]} {mark}  {r['status']} 终点 {r['end']} 主力 {r['at']} 最低点 {r['low']} "
              f"高出 {r['high']} 发出 {r['sent']}" + (f"  之后：{res.get('status')}" if res else ""))
    s = summary(rows)
    print(f"共 {s['jumps']} 次，跳后规划通 {s['ok']} 次，不通 {s['not_ok']} 次")
    return 0


if __name__ == "__main__":
    sys.exit(main())
