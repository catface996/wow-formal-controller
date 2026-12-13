"""A hand-in receipt (wow commander msg_6037960de8e2): the operating session runs this right after a complete_quest
succeeds, so a quest taken and handed in between two of the collector's quest_log readings (60 s) still counts. No
game call. The same hand-in seen by the log as well counts once (questrate/core.py merge).

  python3 -m questrate.receipt Owenlight Owenblade --quest 657
  python3 -m questrate.receipt Owenlight --quest 657 --time 2026-12-13T09:33:00Z --source backfill --note "..."
"""
import argparse
import calendar
import json
import sys
import time

from . import core


def parse_time(s):
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%MZ", "%Y-%m-%dT%H:%M:%S.%fZ"):
        try:
            return float(calendar.timegm(time.strptime(s, fmt)))
        except ValueError:
            continue
    raise ValueError(f"not a UTC time like 2026-12-13T09:33:00Z: {s}")


def main(argv=None, path=None):
    ap = argparse.ArgumentParser(prog="python3 -m questrate.receipt", description=__doc__.split("\n\n")[0])
    ap.add_argument("members", nargs="+", choices=core.MEMBERS + ("all",))
    ap.add_argument("--quest", type=int, required=True)
    ap.add_argument("--title")
    ap.add_argument("--time", help="UTC, e.g. 2026-12-13T09:33:00Z (default: now)")
    ap.add_argument("--source", default="receipt", choices=("receipt", "backfill"))
    ap.add_argument("--note")
    a = ap.parse_args(argv)
    path = path or core.TURNINS
    try:
        t = parse_time(a.time) if a.time else time.time()
    except ValueError as e:
        ap.error(str(e))
    if t > time.time() + 60:
        ap.error("--time is in the future")
    members = core.MEMBERS if "all" in a.members else tuple(dict.fromkeys(a.members))
    title = a.title or core.title_of(a.quest, path)
    for m in members:
        print(json.dumps(core.record(m, a.quest, t=t, title=title, source=a.source, note=a.note, path=path),
                         ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
