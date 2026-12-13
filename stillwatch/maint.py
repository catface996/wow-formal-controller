"""The maintenance marker (wow commander msg_a61b06b33905): whoever restarts the services writes run/maintenance.json
{"start", "expect_min", "why"} first and removes it when done; while it lasts (up to WAIT_GRACE x expect_min)
stillwatch counts no one as still and holds the long move's stopped alarm.

  python3 -m stillwatch.maint on --minutes 5 --why "重启守护"
  python3 -m stillwatch.maint off
  python3 -m stillwatch.maint show"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def path_of(root=ROOT):
    return Path(root) / "run" / "maintenance.json"


def on(minutes, why, now=None, root=ROOT):
    now = time.time() if now is None else now
    p = path_of(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    rec = {"start": now, "expect_min": float(minutes), "why": why,
           "start_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))}
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)
    return rec


def off(root=ROOT):
    path_of(root).unlink(missing_ok=True)


def show(root=ROOT):
    try:
        return json.loads(path_of(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def main(argv=None, root=ROOT):
    ap = argparse.ArgumentParser(prog="python3 -m stillwatch.maint", description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=("on", "off", "show"))
    ap.add_argument("--minutes", type=float, default=10.0, help="expected length (default 10)")
    ap.add_argument("--why", default="重启服务")
    a = ap.parse_args(argv)
    if a.cmd == "on":
        if a.minutes <= 0:
            ap.error("--minutes must be > 0")
        print(json.dumps(on(a.minutes, a.why, root=root), ensure_ascii=False))
    elif a.cmd == "off":
        off(root)
        print("off")
    else:
        print(json.dumps(show(root), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
