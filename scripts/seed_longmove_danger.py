"""Seed longmove's high-level mob memory (data/longmove/danger.json, longmove/danger.py) from module 2's logs: every
retreat start names its mobs with level and place, and the party's level then. A mob at or above its kind's line
above the party then (danger.Levels: normal danger_levels 7, elite / rare / boss / hostile NPC danger_levels_elite 3) is
learnt, at the time of that log line. Run it while the long move service is stopped (a
running service writes its own memory over the file); entries already in the file are kept. The seed flag (an elite /
rare / boss mob with it counts however long ago it was seen) goes to the entries this run creates and, through
danger.SEED_NAMES, to the seed list's names; never to an entry already in the file (review-danger-fresh-followup-20261209
low 1). It prints the mobs that count however old from now on.

    python scripts/seed_longmove_danger.py [--levels 7] [--levels-elite 3] [--dry-run]"""
import argparse
import glob
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from longmove import config, danger  # noqa: E402


def ts(text):
    try:
        return datetime.strptime(str(text)[:19], "%Y-%m-%dT%H:%M:%S").timestamp()
    except ValueError:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--levels", type=int, default=config.DEFAULTS["danger_levels"])
    ap.add_argument("--levels-elite", type=int, default=config.DEFAULTS["danger_levels_elite"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="write even though the long move service answers")
    a = ap.parse_args()
    levels = danger.Levels(a.levels, a.levels_elite)
    if not a.dry_run and not a.force:
        try:   # review 8: a running service writes its own memory over the file
            with urllib.request.urlopen("http://127.0.0.1:8772/api/longmove/danger", timeout=5):   # a refusal
                #                                                     takes ~2 s on this machine
                sys.exit("the long move service is running (8772): stop it first, or --force")
        except urllib.error.HTTPError as x:
            if x.code != 404:   # 404: a version without the memory runs, it never writes danger.json
                sys.exit(f"the long move service answers {x.code}: stop it first, or --force")
        except urllib.error.URLError as x:
            if not isinstance(getattr(x, "reason", None), ConnectionRefusedError):
                sys.exit(f"cannot tell whether the long move service runs ({x}): --force to write anyway")
        except OSError as x:   # a timeout: something listens there
            sys.exit(f"cannot tell whether the long move service runs ({x}): --force to write anyway")
    out = ROOT / "data" / "longmove" / "danger.json"
    try:
        raw = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = None
    mem = danger.Memory(raw, merge_yd=config.DEFAULTS["danger_merge_yd"], points_max=config.DEFAULTS["danger_points_max"])
    before = set(mem.entries)                                         # learnt before this run: no seed flag from it
    always_before = {k for k, e in mem.entries.items() if danger.Memory.always(e)}
    files = sorted(glob.glob(str(ROOT / "logs" / "archive" / "common-*.jsonl"))) + [str(ROOT / "logs" / "common.jsonl")]
    seen = 0
    for f in files:
        try:
            lines = open(f, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with lines:
            for line in lines:
                if '"retreat": "start"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                t, lv = ts(e.get("t")), e.get("party_level")
                if t is None or not isinstance(lv, (int, float)) or e.get("map") is None:
                    continue
                mobs = [dict(m, reaction="hostile") for m in e.get("mobs") or [] if isinstance(m, dict)]
                seen += 1
                mem.learn(mobs, e["map"], lv, levels, t)
    # the seed flag (an elite / rare / boss one always counts, danger.Memory.always) only for the seed's own new
    # entries and the SEED_NAMES names (learn gives those): never for an entry learnt before this run, by a walk or
    # an earlier seed (review-danger-fresh-followup-20261209 low 1: a re-run made Boulderfist Mauler, a mob a walk had
    # learnt, count however old)
    new = [k for k in mem.entries if k not in before]
    for k in new:
        mem.entries[k]["seed"] = True
    print(f"{seen} retreat starts read from {len(files)} files, {len(new)} new entries (seed flag)")
    for m in mem.state(None, levels):
        print(f"  map {m['map']} {m['name']} level {m['level']:g} {m['rank'] or ''}: {m['places']} places, "
              f"last at {m['last_at']}")
    now_always = sorted((e["map"], e["name"], danger.Memory.always(e)) for k, e in mem.entries.items()
                        if danger.Memory.always(e) and k not in always_before)
    for map_, name, why in now_always:
        print(f"  counts however old from now on ({why}): map {map_} {name}")
    if not a.dry_run:
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(mem.to_json(), ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, out)
        print("written", out)


if __name__ == "__main__":
    main()
