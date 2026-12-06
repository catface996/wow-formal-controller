"""Record what the party looked like each second, next to what every guard decided, for later analysis:
python scripts/observe_rounds.py --minutes 10 [--out data/observe/rounds-<time>.jsonl]
Read-only: it reads data/snapshot.json, data/decisions/*.json and data/marks/*.json (the files the modules write) and
never calls the game. One line per new collector record."""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEMBERS = ["Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"]


def load(p):
    for _ in range(3):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            time.sleep(0.02)  # caught mid-replace
    return None


def row(snap, decisions, marks):
    ms = snap.get("members") or {}
    ids = {m.get("id"): n for n, m in ms.items()}
    party = {}
    for n, m in ms.items():
        party[n] = {"hp": (m.get("hp") or {}).get("pct"), "mp": (m.get("power") or {}).get("pct"), "alive": m.get("alive"),
                    "combat": m.get("combat"), "pos": [round(v, 1) for v in m.get("pos") or [] if v is not None],
                    "atk": [a.get("id") for a in m.get("attackers") or []], "tgt": (m.get("target") or {}).get("id"),
                    "ok": m.get("ok")}
    mobs = []
    for x in snap.get("mobs") or []:
        tgt = (x.get("target") or {}).get("id")
        if x.get("attacking") or tgt in ids or x.get("reaction") == "hostile" and (x.get("distance") or 99) < 40:
            mobs.append({"id": x.get("id"), "name": x.get("name"), "hp": x.get("hp_pct"), "on": ids.get(tgt) or tgt,
                         "react": x.get("reaction"), "near": x.get("nearest"), "d": round(x.get("distance") or 0, 1),
                         "cast": (x.get("cast") or {}).get("name")})
    dec = {}
    for n, d in decisions.items():
        if not d:
            continue
        r = d.get("result") or {}
        s2 = d.get("second") or {}
        dec[n] = {"seq": d.get("seq"), "src": (d.get("source") or {}).get("snapshot_seq"), "by": d.get("by"),
                  "act": d.get("action"), "ok": r.get("ok"), "err": (r.get("error") or "")[:80] or None,
                  "tried": [(t.get("spell"), t.get("why") or t.get("skip"), t.get("ok")) for t in r.get("tried") or []] or None,
                  # the round's second action (decide/pairing.py), when one went out
                  "second": ({"by": s2.get("by"), "act": s2.get("action"), "ok": (s2.get("result") or {}).get("ok")}
                             if s2 else None)}
    return {"seq": snap.get("seq"), "ts": snap.get("ts"), "round_ms": snap.get("round_ms"), "failed": snap.get("failed"),
            "party": party, "mobs": mobs, "dec": dec, "marks": marks}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=10.0)
    ap.add_argument("--out")
    a = ap.parse_args()
    out = Path(a.out) if a.out else ROOT / "data" / "observe" / f"rounds-{datetime.now():%Y%m%d-%H%M%S}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    end, last, n = time.time() + a.minutes * 60, None, 0
    print(f"writing {out} for {a.minutes} min", flush=True)
    with out.open("a", encoding="utf-8") as f:
        while time.time() < end:
            snap = load(ROOT / "data" / "snapshot.json")
            if snap and snap.get("seq") != last:
                last = snap.get("seq")
                time.sleep(0.25)  # let the guards decide on this record first
                decisions = {m: load(ROOT / "data" / "decisions" / f"{m}.json") for m in MEMBERS}
                marks = {}
                for p in (ROOT / "data" / "marks").glob("*.json"):
                    d = load(p) or {}
                    for kind, v in (d.get("marks") or {}).items():
                        if v:
                            marks.setdefault(kind, {}).update(v)
                f.write(json.dumps({"t": time.time(), **row(snap, decisions, marks)}, ensure_ascii=False) + "\n")
                f.flush()
                n += 1
            time.sleep(0.1)
    print(f"done: {n} rounds", flush=True)


if __name__ == "__main__":
    sys.exit(main())
