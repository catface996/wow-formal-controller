"""Re-check the known issues in the module logs since a time: python scripts/check_issues.py --since 2026-12-04T13:22:15
Read-only. Issues (reviews/review-*-20261204.md and the 13:12 observation):
  A  a round nobody/somebody could be read -> the guard's memory is wiped (observe unreadable)
  B  a cast refused for the global cooldown right after an accepted cast (a wasted round)
  C  out of combat: follow re-sent every few seconds while already following
  D  attack / cast on a mob that is already dead
  E  every other failed action, by reason
  F  rule errors, round errors, exits"""
import argparse
import collections
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEMBERS = ["Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"]


def read(name, since):
    p = ROOT / "logs" / f"{name}.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("t", "") >= since:
            out.append(r)
    return out


def ts(r):
    return datetime.strptime(r["t"][:22], "%Y-%m-%dT%H:%M:%S.%f").replace(tzinfo=timezone.utc).timestamp()


def tried(res):
    return [(t.get("spell"), t.get("skip") or t.get("why") or ("ok" if t.get("ok") else "?"), (t.get("error") or "")[:70])
            for t in res.get("tried") or []]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2026-12-04T13:22:15")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    logs = {m: read(f"decide_{m}", a.since) for m in MEMBERS}
    col = read("collector", a.since)
    last = max((r["t"] for rs in logs.values() for r in rs), default=a.since)
    print(f"logs {a.since[11:19]} - {last[11:19]}")

    # A: unreadable rounds and what the guards were doing then
    print("\n[A] rounds a member could not be read -> observe unreadable (memory wiped)")
    bad = [r for r in col if r.get("member") and r.get("state") not in (None, "ok")]
    by_t = collections.defaultdict(list)
    for r in bad:
        by_t[r["t"][:19]].append(f"{r['member']}: {r['state']}")
    for t, v in by_t.items():
        print(f"    {t[11:19]} collector: {len(v)} member(s) {v[0]}{' ...' if len(v) > 1 else ''}")
    for m, rs in logs.items():
        prev_node = None
        for r in rs:
            if r.get("observe") == "unreadable":
                print(f"    {r['t'][11:19]} {m}: unreadable (was at {prev_node})")
            node = r.get("by") or r.get("hold")
            if node:
                prev_node = node.split("/", 1)[-1]
    if not bad and not any(r.get("observe") == "unreadable" for rs in logs.values() for r in rs):
        print("    none")

    # B: global cooldown refusals
    print("\n[B] casts refused for the global cooldown")
    for m, rs in logs.items():
        acts = [r for r in rs if "action" in r]
        gcd = [r for r in acts if any(t.get("why") == "gcd" for t in (r.get("result") or {}).get("tried") or [])]
        casts = [r for r in acts if (r["action"] or {}).get("do") == "cast"]
        stuck = [r for r in acts if any(t.get("why") == "gcd_stuck" for t in (r.get("result") or {}).get("tried") or [])]
        if stuck:  # executor: the same spell's global cooldown did not run down, the next spell was tried
            took = [r for r in stuck if (r.get("result") or {}).get("ok")]
            print(f"    {m}: {len(stuck)} not running down (gcd_stuck), the next spell cast in {len(took)}; e.g. "
                  f"{stuck[0]['t'][11:19]} {tried(stuck[0]['result'])}")
        if gcd:
            ex = gcd[0]
            prev = next((p for p in reversed(acts[:acts.index(ex)]) if (p.get("result") or {}).get("ok")), None)
            prev_txt = f"{prev['t'][11:19]} {(prev['result'] or {}).get('spell') or prev['action'].get('do')}" if prev else "-"
            print(f"    {m}: {len(gcd)} of {len(casts)} casts; e.g. {ex['t'][11:19]} {tried(ex['result'])} after {prev_txt}")
        else:
            print(f"    {m}: 0 of {len(casts)} casts")

    # C: follow re-sends out of combat
    print("\n[C] out-of-combat follow sends")
    for m in ("Owenheal", "Owenfrost"):
        f = [r for r in logs[m] if "action" in r and (r["action"] or {}).get("do") == "follow"]
        if not f:
            print(f"    {m}: none")
            continue
        span = max(ts(f[-1]) - ts(f[0]), 60.0)
        gaps = [ts(b) - ts(a) for a, b in zip(f, f[1:])]
        yd = [float(x.group(1)) for r in f for x in [re.search(r"(\d+) yd", str(r["action"].get("why")))] if x]
        short = sum(1 for g in gaps if g <= 3.5)
        print(f"    {m}: {len(f)} follows, {len(f) / span * 60:.1f}/min, {short} within 3.5 s of the previous one; "
              f"distance when sent: {collections.Counter(int(v) for v in yd).most_common(8)}")

    # D / E: failures
    print("\n[D] actions on a mob that is already dead / [E] other failures")
    for m, rs in logs.items():
        fails = [r for r in rs if "action" in r and (r.get("result") or {}).get("ok") is False]
        dead = [r for r in fails if "dead" in json.dumps(r.get("result"), ensure_ascii=False)]
        other = collections.Counter()
        for r in fails:
            if r in dead:
                continue
            res = r.get("result") or {}
            key = " | ".join(f"{s}({w}: {e})" if e else f"{s}({w})" for s, w, e in tried(res)) or str(res.get("error"))[:90]
            other[f"{r['by'].split('/', 1)[-1]}: {key}"] += 1
        print(f"    {m}: dead target {len(dead)}, other failures {sum(other.values())}")
        for k, n in other.most_common(6):
            print(f"        x{n} {k}")

    # F: errors
    print("\n[F] rule errors / round errors / stage errors / exits")
    n = 0
    for m, rs in list(logs.items()) + [("collector", col), ("common", read("common", a.since))]:
        for r in rs:
            if r.get("rule_errors") or r.get("round_error") or r.get("stage_error") or r.get("exit"):
                n += 1
                print(f"    {r['t'][11:19]} {m}: {json.dumps({k: v for k, v in r.items() if k != 't'}, ensure_ascii=False)[:200]}")
    if not n:
        print("    none")

    # G: the second action of a round (decide/pairing.py, 2026-12-06)
    print("\n[G] second actions in the same round")
    for m, rs in logs.items():
        acts = [r for r in rs if "action" in r]
        sec = [r for r in acts if r.get("second")]
        skip = collections.Counter()
        for r in rs:
            for k, v in ((r.get("summary") or {}).get("second_skip") or {}).items():
                skip[k] += v
        if not sec and not skip:
            print(f"    {m}: none")
            continue
        pairs = collections.Counter()
        failed = 0
        after_gcd = 0   # a spell refused for the global cooldown in the round after a second-slot spell
        for r in sec:
            res = r.get("result") or {}
            first = str(r.get("after") or "?").split("/")[-1]
            what = res.get("spell") or r["action"].get("spell") or r["action"].get("do")
            pairs[f"{first} + {what}"] += 1
            failed += res.get("ok") is False
            if r["action"].get("do") == "cast" and res.get("ok"):
                nxt = next((x for x in acts[acts.index(r) + 1:] if ts(x) - ts(r) > 0.5), None)
                if nxt and ts(nxt) - ts(r) < 1.6 and any(
                        t.get("why") == "gcd" for t in (nxt.get("result") or {}).get("tried") or []):
                    after_gcd += 1
        print(f"    {m}: {len(sec)} sent, {failed} failed, next-round GCD refusals after a second-slot spell {after_gcd}; "
              f"not sent: {dict(skip.most_common())}")
        for k, v in pairs.most_common(5):
            print(f"        x{v} {k}")


if __name__ == "__main__":
    main()
