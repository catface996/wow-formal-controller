"""Safe-positioning report from the guard logs (decide/trees/spotlog.py lines), for reviewing and verifying the
safe-spot rules of every character: python scripts/spot_report.py [--since 2026-12-04T17:40:00] [--who Owenheal]
Read-only. For each member: every pick with what followed it (arrived / check / void / end / replaced), the no-spot
lines, then a summary: picks by rule and source, how the walks ended and how long they took, whether anything still
hit the character at arrival and 3 s later, and the no-spot reasons and fallbacks."""
import argparse
import collections
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEMBERS = ["Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"]


LOGS = ROOT / "logs"


def read(member, since):
    p = LOGS / f"decide_{member}.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        if '"spot"' not in line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("spot") and r.get("t", "") >= since:
            out.append(r)
    return out


def names(hits):
    return ", ".join(h.get("name") or str(h.get("id")) for h in hits or []) or "-"


def drops(c):
    return ", ".join(f"{k} {n}" for k, n in sorted((c or {}).get("dropped", {}).items(), key=lambda x: -x[1])) or "-"


def episodes(lines):
    """[{pick, after: [lines]}] in order; lines before the first pick (none) are kept apart."""
    eps, loose = [], []
    for r in lines:
        if r["spot"] == "pick":
            eps.append({"pick": r, "after": []})
        elif r["spot"] == "none":
            loose.append(r)
        elif r["spot"] in ("resume", "log_error", "follow", "follow_end") or not eps:
            loose.append(r)
        else:
            # to the latest pick of the same rule (rules interleave: a void / arrived of the safe spot after a
            # line-of-sight pick belongs to the safe spot's pick); none of that rule: the latest pick
            same = [e for e in eps if e["pick"]["rule"] == r.get("rule")]
            (same[-1] if same else eps[-1])["after"].append(r)
    return eps, loose


def show_member(member, lines, verbose):
    eps, loose = episodes(lines)
    print(f"\n=== {member}: {len(eps)} picks, {sum(1 for r in loose if r['spot'] == 'none')} no-spot lines")
    if verbose:
        for e in eps:
            p = e["pick"]
            c = p.get("candidates") or {}
            src = p["source"] + (f" #{c['trail_n']}" if c.get("trail_n") else "")
            anc = p.get("anchor") or {}
            print(f"{p['t'][11:19]} {p['rule']:<13} {p.get('why')!s:<28} hit_by {names(p['trigger'].get('hit_by'))}"
                  f" | {p['from']} -> {p['to']} {p['walk_yd']} yd via {src}"
                  f" | {anc.get('name', '-')} {anc.get('yd_from_spot', '-')} yd from the spot"
                  f" | cands {c.get('looked', '-')}/{c.get('ok', '-')} ok, dropped {drops(c)}")
            for a in e["after"]:
                if a["spot"] == "arrived":
                    print(f"           arrived ({a['how']}) after {a['after_s']} s, gap {a['gap_yd']} yd,"
                          f" still hit by {names(a.get('hit_by'))}, hp {a.get('hp')}, "
                          f"anchor {(a.get('anchor') or {}).get('yd')} yd sees {(a.get('anchor') or {}).get('sees')}")
                elif a["spot"] == "check":
                    print(f"           +{a['after_arrival_s']} s: hit by {names(a.get('hit_by'))}, hp {a.get('hp')},"
                          f" anchor {(a.get('anchor') or {}).get('yd')} yd")
                elif a["spot"] == "away":
                    print(f"           AWAY from the spot: {a['gap_yd']} yd off (closest {a['closest_yd']}) at {a['at']}"
                          f" after {a['after_s']} s")
                else:
                    print(f"           {a['spot']}: {a.get('why')}")
        for r in loose:
            if r["spot"] == "resume":
                print(f"{r['t'][11:19]} {r['rule']:<13} resume -> {r['to']} ({r.get('gap_yd')} yd)")
            elif r["spot"] == "follow":
                print(f"{r['t'][11:19]} {r['rule']:<13} FOLLOW {r.get('target')} ({r.get('why')}) {r.get('yd')} yd from {r.get('at')}")
            elif r["spot"] == "follow_end":
                print(f"{r['t'][11:19]} {r['rule']:<13} follow end: {r.get('why')} after {r.get('after_s')} s,"
                      f" {r.get('yd')} yd, sees {r.get('sees')}")
            elif r["spot"] == "log_error":
                print(f"{r['t'][11:19]} LOG ERROR in {r.get('where')}: {r.get('error')}")
            elif r["spot"] == "none":
                print(f"{r['t'][11:19]} {r['rule']:<13} NO SPOT ({r.get('why')}) hit_by {names(r['trigger'].get('hit_by'))}"
                      f" at {r.get('at')} | cands {drops(r.get('candidates'))}"
                      f"{' | circle ' + drops((r.get('candidates') or {}).get('near_anchor')) if (r.get('candidates') or {}).get('near_anchor') else ''}"
                      f" -> {r.get('fallback')}")
    # summary
    by_rule = collections.Counter(f"{e['pick']['rule']}/{e['pick']['source']}" for e in eps)
    arrived = [a for e in eps for a in e["after"] if a["spot"] == "arrived"]
    checks = [a for e in eps for a in e["after"] if a["spot"] == "check"]
    hows = collections.Counter(a["how"] for a in arrived)
    times = [a["after_s"] for a in arrived if a["how"] == "arrived"]
    replaced = sum(1 for e in eps if e["pick"].get("replaces"))
    voids = sum(1 for e in eps for a in e["after"] if a["spot"] == "void")
    aways = sum(1 for e in eps for a in e["after"] if a["spot"] == "away")
    print(f"  picks by rule/source: {dict(by_rule) or '-'}; replaced {replaced}, voided {voids}, walked away {aways}")
    print(f"  walks: {dict(hows) or '-'}" + (f"; time to arrive median {statistics.median(times)} s, max {max(times)} s"
                                              if times else ""))
    if arrived:
        print(f"  at arrival still hit: {sum(1 for a in arrived if a.get('hit_by'))} of {len(arrived)}")
    if checks:
        print(f"  3 s after arrival still hit: {sum(1 for a in checks if a.get('hit_by'))} of {len(checks)}")
    nones = [r for r in loose if r["spot"] == "none"]
    if nones:
        fb = collections.Counter(r.get("fallback") for r in nones)
        why = collections.Counter(k for r in nones for k in ((r.get("candidates") or {}).get("dropped") or {}))
        print(f"  no spot: fallbacks {dict(fb)}; reasons seen {dict(why)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="")
    ap.add_argument("--who", default="")
    ap.add_argument("--summary", action="store_true", help="only the summary per member")
    ap.add_argument("--logs", default="", help="another logs directory (default: the project's logs)")
    a = ap.parse_args()
    global LOGS
    if a.logs:
        LOGS = Path(a.logs)
    sys.stdout.reconfigure(encoding="utf-8")
    for m in MEMBERS:
        if a.who and m != a.who:
            continue
        lines = read(m, a.since)
        if lines or a.who:
            show_member(m, lines, not a.summary)
    if not any(read(m, a.since) for m in MEMBERS):
        print("no safe-spot lines in the logs" + (f" since {a.since}" if a.since else "")
              + " (the guards write them since the 2026-12-04 spot-log change, after a restart)")


if __name__ == "__main__":
    main()
