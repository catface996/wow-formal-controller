"""python -m common [--rounds N] [--quiet] [--config PATH] [--parent-pid N]   (run from the project root, next to the collector)

Stop: Ctrl+C, or New-Item logs\\common.stop"""
import argparse
import os
import sys
from pathlib import Path

from collector.runner import ParentWatch, running_pid
from . import config
from .runner import Common, utc


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m common",
                                 description="Shared party information: indicators, main, trails -> one file per guard.")
    ap.add_argument("--config", default=str(config.CONFIG), help="config file (default common/config.json)")
    ap.add_argument("--rounds", type=int, default=0, help="stop after this many records (0 = until stopped)")
    ap.add_argument("--quiet", action="store_true", help="no console line per record")
    ap.add_argument("--parent-pid", type=int, default=0,
                    help="exit once this process (the app that started it) is gone")
    args = ap.parse_args(argv)
    try:
        c = Common(Path(args.config))
    except (OSError, ValueError) as e:
        print(f"common: bad config {args.config}: {e}", file=sys.stderr)
        return 2
    other = running_pid(c.pid_file)
    if other:
        print(f"common: already running (pid {other})", file=sys.stderr)
        return 2
    c.log_dir.mkdir(parents=True, exist_ok=True)
    c.parent = ParentWatch(args.parent_pid)
    c.pid_file.write_text(f"{os.getpid()} {utc()}", encoding="utf-8")
    try:
        return c.run(rounds=args.rounds, quiet=args.quiet)
    finally:
        try:
            if c.pid_file.read_text(encoding="utf-8").split()[0] == str(os.getpid()):
                c.pid_file.unlink()
        except (OSError, IndexError):
            pass


if __name__ == "__main__":
    sys.exit(main())
