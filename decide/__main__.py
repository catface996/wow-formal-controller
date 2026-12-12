"""python -m decide <member> [--dry-run] [--rounds N] [--quiet] [--parent-pid N] [--allow-parallel]   (run from the
project root; one process per character). The process decides AND carries out the chosen action; --dry-run decides
without sending anything.

The old teamfight scripts never run beside the new guards (user rule): while a pid file or the team lock listed in
collector/config.json exclusive_with has a live holder the guard refuses to start (exit code 3), and a guard that
finds one later only watches until it is gone. --allow-parallel skips both.

Stop: Ctrl+C, or New-Item logs\\decide_<member>.stop"""
import argparse
import os
import sys

from collector import config as collector_config
from collector.runner import ParentWatch, others_running, running_pid, utc
from . import skills
from .execute import Executor
from .runner import Guard
from .trees import CAST_TIME, TREES


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m decide",
                                 description="One character's guard: one decision a round, its action executed "
                                             "(a second one when the role and the spells allow it, decide/pairing.py).")
    ap.add_argument("member", choices=list(TREES), help="the character this guard decides and acts for")
    ap.add_argument("--dry-run", action="store_true", help="decide, but send nothing to the game")
    ap.add_argument("--rounds", type=int, default=0, help="stop after this many decisions (0 = until stopped)")
    ap.add_argument("--quiet", action="store_true", help="no console line per decision")
    ap.add_argument("--parent-pid", type=int, default=0,
                    help="exit once this process (the app that started it) is gone")
    ap.add_argument("--allow-parallel", action="store_true",
                    help="start and act even while an old teamfight script listed in exclusive_with runs")
    args = ap.parse_args(argv)
    try:
        cfg = collector_config.load()  # which MCP server plays this character (collector/config.json)
        server = cfg["members"][args.member]["server"]
    except (OSError, ValueError, KeyError) as e:
        print(f"decide {args.member}: no server for it in collector/config.json: {e}", file=sys.stderr)
        return 2
    legacy = [] if args.allow_parallel else cfg["exclusive_with"]
    # the party's ids: the only players a trade action (the water hand-off) may involve
    party_ids = [m.get("id") for m in cfg["members"].values() if isinstance(m, dict) and m.get("id")]
    ex = Executor(server, dry_run=args.dry_run, mcp_config=cfg["mcp_config"], party_ids=party_ids)
    from . import manual
    ex.manual_path = manual.path_of(args.member)   # the operator's manual hold (decide/manual.py)
    sk, sk_err = skills.load(args.member)   # decide/skills/<member>.json: which spells it may cast, its tables
    if not sk_err:
        ex.allowed = set(skills.enabled(sk))
        ex.type_restricted = set(skills.type_restricted(sk))   # "invalid target" = the mob's kind (msg_dd11195372cd)
        ex.schools = skills.schools(sk)                         # a school lock-out skips that school's other spells
    g = Guard(args.member, TREES[args.member], ex, skills=sk, skills_error=sk_err, legacy_files=legacy,
              cast_time=CAST_TIME.get(args.member))
    other = running_pid(g.pid_file)
    if other:
        print(f"decide {args.member}: already running (pid {other})", file=sys.stderr)
        return 2
    for p, pid in others_running(legacy):
        print(f"decide {args.member}: an old teamfight script is running (pid {pid}, {p}). It plays the same "
              "characters: stop it first, or pass --allow-parallel.", file=sys.stderr)
        return 3
    g.log_dir.mkdir(parents=True, exist_ok=True)
    g.parent = ParentWatch(args.parent_pid)
    g.pid_file.write_text(f"{os.getpid()} {utc()}", encoding="utf-8")
    try:
        return g.run(rounds=args.rounds, quiet=args.quiet)
    finally:
        try:
            if g.pid_file.read_text(encoding="utf-8").split()[0] == str(os.getpid()):
                g.pid_file.unlink()
        except (OSError, IndexError):
            pass


if __name__ == "__main__":
    sys.exit(main())
