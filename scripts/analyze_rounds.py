"""Fights in a recording of scripts/observe_rounds.py: python scripts/analyze_rounds.py data/observe/rounds-XXXX.jsonl
Read-only. A fight = consecutive records where a member is in combat or a mob targets a member (3 s of neither ends
it). Per fight: length, mobs, lowest hp, who was hit and for how long, what every guard did, failures, and rounds
where a member was low while the healer did not heal."""
import collections
import json
import sys
from datetime import datetime

MEMBERS = ["Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"]
CALM_S = 3.0


def hhmmss(ts):
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def fighting(r):
    on = any(m.get("on") in MEMBERS for m in r["mobs"] or [])
    combat = any(p.get("combat") for p in r["party"].values())
    return on or combat


def fights(rounds):
    out, cur, last_on = [], None, None
    for r in rounds:
        if fighting(r):
            if cur is None or r["ts"] - last_on > CALM_S:
                cur = []
                out.append(cur)
            cur.append(r)
            last_on = r["ts"]
        elif cur is not None and r["ts"] - last_on <= CALM_S:
            cur.append(r)
    return out


def act_text(d):
    a = d.get("act") or {}
    if not a:
        return None
    what = a.get("do")
    if what == "cast":
        what = f"cast {a.get('spell')}"
    res = "ok" if d.get("ok") else "dry" if d.get("ok") is None else f"FAIL {d.get('err') or d.get('tried')}"
    return f"{d.get('by', '').split('/', 1)[-1]}: {what} -> {res}"


def main(path):
    sys.stdout.reconfigure(encoding="utf-8")
    rounds = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    if not rounds:
        print("empty")
        return
    print(f"{len(rounds)} records {hhmmss(rounds[0]['ts'])} - {hhmmss(rounds[-1]['ts'])}")
    slow = [r for r in rounds if (r.get("round_ms") or 0) > 500]
    failed = [r for r in rounds if r.get("failed")]
    print(f"collector: slow rounds (> 500 ms) {len(slow)}, rounds with a member unread {len(failed)}")
    for i, fr in enumerate(fights(rounds), 1):
        t0, t1 = fr[0]["ts"], fr[-1]["ts"]
        mobs = {}
        for r in fr:
            for m in r["mobs"]:
                if m.get("on") in MEMBERS:
                    mobs.setdefault(m["id"], m["name"])
        print(f"\n=== fight {i}: {hhmmss(t0)} - {hhmmss(t1)} ({t1 - t0:.0f} s), mobs on the party: "
              f"{', '.join(f'{n}#{k[-4:]}' for k, n in mobs.items()) or 'none seen'}")
        if not mobs:
            who = collections.Counter(n for r in fr for n, p in r["party"].items() if p.get("combat"))
            near = collections.Counter(f"{m['name']}({m.get('react')},{m.get('d')}yd)" for r in fr for m in r["mobs"])
            print(f"    in combat without a mob on the party: {dict(who)}; hostiles near: {dict(near.most_common(4))}")
        # hp and who was hit
        for n in MEMBERS:
            hps = [r["party"][n]["hp"] for r in fr if n in r["party"] and r["party"][n].get("hp") is not None]
            hit = sum(1 for r in fr if r["party"].get(n, {}).get("atk"))
            dead = any(r["party"].get(n, {}).get("alive") is False for r in fr)
            if hps:
                print(f"    {n:9s} hp min {min(hps):3d}%  end {hps[-1]:3d}%  hit {hit:2d} rounds{'  DIED' if dead else ''}")
        # mobs on the healer: how long
        on_heal = collections.Counter(m["id"] for r in fr for m in r["mobs"] if m.get("on") == "Owenheal")
        for mid, n in on_heal.items():
            print(f"    on Owenheal: {mobs.get(mid, mid)}#{mid[-4:]} for {n} rounds")
        # what every guard did
        for n in MEMBERS:
            acts = [act_text(r["dec"][n]) for r in fr if n in r.get("dec", {}) and r["dec"][n].get("act")]
            c = collections.Counter(a.split(" -> ")[0] for a in acts if a)
            fails = [a for a in acts if a and "FAIL" in a]
            holds = collections.Counter(r["dec"][n].get("by", "").split("/", 1)[-1] for r in fr
                                        if n in r.get("dec", {}) and not r["dec"][n].get("act"))
            first = next((r["ts"] - t0 for r in fr if n in r.get("dec", {}) and r["dec"][n].get("act")), None)
            print(f"    {n:9s} actions {len(acts):2d} (first after {first:.0f} s)" if first is not None
                  else f"    {n:9s} actions  0", "|", dict(c.most_common(5)), "| hold:", dict(holds.most_common(3)))
            for f in fails[:4]:
                print(f"        {f}")
        # someone low while the healer did not heal
        gaps = []
        for r in fr:
            low = [n for n, p in r["party"].items() if p.get("alive") and p.get("hp") is not None and p["hp"] < 50]
            d = r.get("dec", {}).get("Owenheal") or {}
            a = d.get("act") or {}
            if low and not (a.get("do") == "cast"):
                gaps.append((hhmmss(r["ts"]), low, d.get("by", "").split("/", 1)[-1], a.get("do")))
        if gaps:
            print(f"    healer not casting while someone < 50 %: {len(gaps)} rounds, e.g. {gaps[:4]}")
        sheep = {k for r in fr for k in (r.get("marks") or {}).get("sheep", {})}
        if sheep:
            print(f"    sheep marks: {', '.join(mobs.get(k, k) + '#' + k[-4:] for k in sheep)}")


if __name__ == "__main__":
    main(sys.argv[1])
