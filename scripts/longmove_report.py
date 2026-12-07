"""How well the long move did (read-only): trips, outcomes, time against the estimate, fights on the way, flights,
stuck strikes and what the planner chose. Reads logs/longmove.jsonl, its archives (logs/archive/longmove-*.jsonl)
and data/longmove/fights.json.

  python scripts/longmove_report.py --since 2026-12-07T01:00:00 [--until ...] [--trips]

Times are UTC (the log's t)."""
import argparse
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"


def ts(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


def events(since, until):
    files = sorted((LOGS / "archive").glob("longmove-*.jsonl")) + [LOGS / "longmove.jsonl"]
    out = []
    for f in files:
        if not f.exists():
            continue
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            t = e.get("t")
            if isinstance(t, str) and since <= t <= until:
                out.append(e)
    out.sort(key=lambda e: e["t"])
    seen, uniq = set(), []
    for e in out:                     # an archive and the live file never overlap, but be safe
        k = json.dumps(e, sort_keys=True, ensure_ascii=False)
        if k not in seen:
            seen.add(k)
            uniq.append(e)
    return uniq


STOP_KINDS = (("停止（请求）", "executor stop"), ("终点附近有怪", "hostiles near the end"),
              ("路上有打不过的怪", "after a retreat"), ("死了", "death"), ("卡住了", "stuck"), ("掉队", "straggler"),
              ("读不到", "unreadable"), ("数据断了", "data stale"), ("主力", "main changed"),
              ("path_plan", "terrain / path_plan"), ("飞行", "flight"), ("坐车", "ride"), ("坐船", "ride"))


def stop_kind(why):
    for key, kind in STOP_KINDS:
        if key in (why or ""):
            return kind
    return "other"


def trips_of(evs):
    trips, cur = [], None
    for e in evs:
        ev = e.get("event")
        if ev == "start":
            cur = {"t": e["t"], "to": e.get("to"), "plan_s": e.get("total_s"), "eta_s": e.get("eta_s"),
                   "segs": [s.get("kind") for s in e.get("segments") or []],
                   "walk_yd": sum(s.get("yd") or 0 for s in e.get("segments") or [] if s.get("kind") == "walk"),
                   "warnings": e.get("warnings") or [], "walk_cost": e.get("walk_cost"), "direct": e.get("direct"),
                   "walk_only": e.get("walk_only"), "paused": 0.0, "stuck": [], "flights": [], "replans": 0,
                   "fails": 0, "busy": 0, "pauses": 0, "end": None, "has_paused": False}
            trips.append(cur)
        elif cur is None:
            continue
        elif ev == "segment_done":
            cur["paused"] += float(e.get("paused_s") or 0)
            cur["has_paused"] = cur["has_paused"] or "paused_s" in e
            if e.get("kind") == "fly" and e.get("after_s") is not None:
                cur["flights"].append((e.get("planned_s"), e.get("after_s")))
        elif ev == "stuck":
            cur["stuck"].append(e.get("how") or "still")
        elif ev == "replan":
            cur["replans"] += 1
        elif ev == "call_failed":
            cur["fails"] += 1
        elif ev == "call_busy":
            cur["busy"] += 1
        elif ev == "pause" and e.get("key") in ("fight", "retreat"):
            cur["pauses"] += 1
        elif ev in ("end", "stop"):
            cur["end"] = {"how": "arrived" if ev == "end" else "stopped", "why": e.get("why"),
                          "after_s": e.get("after_s"), "t": e["t"], "kind": "arrived" if ev == "end" else
                          stop_kind(e.get("why"))}
            cur = None
    return trips


def q(xs):
    xs = sorted(xs)
    return f"median {statistics.median(xs):.2f} ({xs[0]:.2f}-{xs[-1]:.2f}, n {len(xs)})" if xs else "-"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", required=True)
    ap.add_argument("--until", default="9999")
    ap.add_argument("--trips", action="store_true", help="one line per trip")
    a = ap.parse_args(argv)
    evs = events(a.since, a.until)
    trips = trips_of(evs)
    done = [t for t in trips if t["end"]]
    running = [t for t in trips if not t["end"]]
    print(f"longmove {a.since[11:19] or a.since} - {(a.until if a.until != '9999' else (evs[-1]['t'] if evs else ''))[11:19]}"
          f"  trips {len(trips)} (finished {len(done)}, running {len(running)})")
    if not trips:
        print("  no trips")
        return 0
    kinds = {}
    for t in done:
        kinds[t["end"]["kind"]] = kinds.get(t["end"]["kind"], 0) + 1
    print("  outcomes: " + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])))
    arrived = [t for t in done if t["end"]["how"] == "arrived" and t["end"]["after_s"]]
    timed = [t for t in arrived if (t["eta_s"] or 0) >= 30]      # a few-second hop says nothing about the estimate
    print("  arrived, actual / eta (eta >= 30 s): " + q([t["end"]["after_s"] / t["eta_s"] for t in timed]))
    print("  arrived, actual / route plan (eta >= 30 s): " +
          q([t["end"]["after_s"] / t["plan_s"] for t in timed if t["plan_s"]]))
    known = [t for t in done if t["has_paused"]]      # paused_s is logged since 2026-12-06 20:46
    walk = sum(t["walk_yd"] for t in known)
    paused = sum(t["paused"] for t in known)
    print(f"  walking planned {walk:.0f} yd, fight / retreat pauses {paused:.0f} s"
          + (f" = {100 * paused / walk:.1f} s per 100 yd" if walk else "") + f", pauses {sum(t['pauses'] for t in known)} ({len(known)} trips with pause times)")
    fl = [f for t in trips for f in t["flights"]]
    flown = sum(1 for t in trips if "fly" in t["segs"])
    print(f"  flights: {len(fl)} hops, actual / planned " + q([b / p for p, b in fl if p]) +
          f"; trips planned with a flight {flown} of {len(trips)}")
    direct = sum(1 for t in trips if (t["direct"] or {}).get("used"))
    sus = sum(1 for t in trips if any("绕路可疑" in w for w in t["warnings"]))
    wo = sum(1 for t in trips if t["walk_only"])
    costs = [t["walk_cost"]["yd_s"] for t in trips if t["walk_cost"]]
    print(f"  planner: direct walk instead of a detour {direct}, detour warnings {sus}, walk_only {wo}"
          + (f", real-walk speed used {min(costs):.2f}-{max(costs):.2f} yd/s" if costs else ", real-walk pricing not in these starts"))
    st = [h for t in trips for h in t["stuck"]]
    print(f"  stuck strikes {len(st)} (still {st.count('still')}, no_progress {st.count('no_progress')}), "
          f"flight re-plans {sum(t['replans'] for t in trips)}, failed calls {sum(t['fails'] for t in trips)}, "
          f"busy retries {sum(t['busy'] for t in trips)}")
    deaths = [t for t in done if t["end"]["kind"] == "death"]
    for t in deaths:
        print(f"  DEATH {t['end']['t'][11:19]}: {t['end']['why']}")
    try:
        samples = json.loads((ROOT / "data" / "longmove" / "fights.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        samples = []
    lo, hi = ts(a.since), ts(a.until) if a.until != "9999" else float("inf")
    zones = {}
    for s in samples:
        if isinstance(s, dict) and lo <= float(s.get("t") or 0) <= hi and s.get("yd"):
            z = zones.setdefault(s.get("zone") or "?", [0.0, 0.0])
            z[0] += float(s["yd"])
            z[1] += float(s.get("paused_s") or 0)
    if zones:
        print("  fight time by zone: " + ", ".join(f"{z} {100 * p / y:.1f} s/100yd ({y:.0f} yd)"
                                                    for z, (y, p) in sorted(zones.items(), key=lambda kv: -kv[1][0])))
    if a.trips:
        for t in trips:
            e = t["end"] or {}
            took = e.get("after_s")
            ratio = f" {took / t['eta_s']:.2f}x eta" if took and t["eta_s"] and e.get("how") == "arrived" else ""
            print(f"   {t['t'][11:19]} -> {t['to']}: {'+'.join(t['segs'])} plan {t['plan_s']} eta {t['eta_s']} "
                  f"| {e.get('kind', 'running')} {took if took is not None else ''}s{ratio}, fights "
                  + (f"{t['paused']:.0f}s" if t["has_paused"] else "-")
                  + (f", stuck {len(t['stuck'])}" if t["stuck"] else "")
                  + (f", busy {t['busy']}" if t["busy"] else ""))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
