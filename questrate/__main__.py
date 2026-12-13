"""python -m questrate [--window 60] [--need 3] [--json]: each member's quest hand-ins of the last window minutes
(read-only: data/questrate/turnins.jsonl, written by the collector; no game call)."""
import argparse
import json
import sys

from . import core


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m questrate", description="每个角色最近 N 分钟交了几个任务（只读）")
    ap.add_argument("--window", type=float, default=core.WINDOW_MIN, help="分钟，默认 60")
    ap.add_argument("--need", type=int, default=core.NEED, help="每人至少几个，默认 3")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    a = ap.parse_args(argv)
    if a.window <= 0 or a.need < 0:
        ap.error("--window > 0, --need >= 0")
    s = core.summary(window_min=a.window, need=a.need)
    if a.json:
        print(json.dumps(s, ensure_ascii=False, indent=1))
    else:
        print(core.text(s))
    return 0


if __name__ == "__main__":
    sys.exit(main())
