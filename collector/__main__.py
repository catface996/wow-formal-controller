"""python -m collector [--rounds N] [--quiet] [--config PATH] [--allow-parallel] [--parent-pid N]   (run from the project root)

Stop: Ctrl+C, or New-Item logs\\collector.stop"""
import argparse
import os
import sys
from pathlib import Path

from . import config
from .runner import Collector, ParentWatch, others_running, running_pid, utc


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m collector",
                                 description="Data collection: one shared record of the five characters and the mobs around them.")
    ap.add_argument("--config", default=str(config.CONFIG), help="config file (default collector/config.json)")
    ap.add_argument("--rounds", type=int, default=0, help="stop after this many rounds (0 = until stopped)")
    ap.add_argument("--quiet", action="store_true", help="no console line per round")
    ap.add_argument("--allow-parallel", action="store_true",
                    help="run even while an old script listed in exclusive_with is running (doubles the load on the game server)")
    ap.add_argument("--parent-pid", type=int, default=0,
                    help="exit once this process (the app that started it) is gone")
    args = ap.parse_args(argv)
    try:
        c = Collector(Path(args.config))
    except (OSError, ValueError) as e:
        print(f"collector: bad config {args.config}: {e}", file=sys.stderr)
        return 2
    other = running_pid(c.pid_file)
    if other:
        print(f"collector: already running (pid {other})", file=sys.stderr)
        return 2
    if not args.allow_parallel:
        for p, pid in others_running(c.exclusive_with):
            print(f"collector: an old teamfight script is running (pid {pid}, {p}). It polls or plays the same "
                  "characters: stop it first, or pass --allow-parallel.", file=sys.stderr)
            return 3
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
