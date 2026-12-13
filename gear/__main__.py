"""python -m gear compare [--member NAME|all] [--json] [--refresh]

Read-only: reads inventory / equipment / item_info / skills / status and prints suggestions. Never equips, sells or
moves anything."""
import argparse
import sys

from gear import core


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m gear", description="只读装备对比：包里的装备是否比身上的更好")
    sub = ap.add_subparsers(dest="cmd")
    cmp_ = sub.add_parser("compare", help="对比每人包里与身上的装备")
    cmp_.add_argument("--member", default="all", help="成员名或 all（默认 all；所有人的包都会读，用于互相推荐）")
    cmp_.add_argument("--json", action="store_true", help="输出 JSON")
    cmp_.add_argument("--refresh", action="store_true", help="忽略 data/gear/items.json 缓存，重读 item_info")
    args = ap.parse_args(argv)
    if args.cmd != "compare":
        ap.print_help()
        return 2
    report = core.run(member=args.member, refresh=args.refresh)
    only = None if args.member in (None, "all") else args.member
    if args.json:
        if only:
            report = dict(report, members=[m for m in report["members"] if m["name"] == only],
                          unreadable=[u for u in report["unreadable"] if u["name"] == only],
                          sellable=[s for s in report["sellable"] if s["holder"] == only],
                          level_locked=[s for s in report["level_locked"] if s["holder"] == only])
        sys.stdout.write(core.to_json(report) + "\n")
    else:
        sys.stdout.write(core.format_text(report, only=only))
    readable = [m["name"] for m in report["members"]]
    return 0 if (only in readable if only else readable) else 1


if __name__ == "__main__":
    sys.exit(main())
