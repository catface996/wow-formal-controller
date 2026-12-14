"""python -m grind [--center x,y] [--radius 80] [--minutes 10] [--targets "A,B"] [--quest-targets] [--only-targets]
                  [--centers "0:x,y,z;0:x,y,z"] [--empty-s 60] [--notify term_...]
                  [--parent-pid N]

Stops on logs/grind.stop, --minutes, its parent gone, a death or abnormal_max abnormal fights in a row."""
import argparse
import os
import sys

from .runner import LOGS, Grind, running_pid, utc


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m grind")
    ap.add_argument("--center", help="x,y (default: where the main stands at the start)")
    ap.add_argument("--radius", type=float, default=None, help="yd round the centre (default 80)")
    ap.add_argument("--minutes", type=float, default=0.0, help="stop after this long (0: until stopped)")
    ap.add_argument("--notify", help="an Orca terminal handle told when grind stops")
    ap.add_argument("--notify-role", action="append", default=[], choices=("commander", "navigator", "lizard", "supervisor"),
                    help="also tell the Orca sessions registered with this role (the collector's /api/orca/notify, "
                         "event grind); may be given more than once (wow commander msg_67bb4cbac3b0)")
    ap.add_argument("--targets", help="mob names picked first, comma separated (a kill quest's)")
    ap.add_argument("--only-targets", action="store_true", help="only the --targets names (and --quest-targets')")
    ap.add_argument("--quest-targets", action="store_true",
                    help="also pick first the mobs the five's quest logs still need (kill objectives, learnt drops)")
    ap.add_argument("--centers", help="map:x,y,z;map:x,y,z;...: grind at the first, the long move takes the party to the "
                                      "next when one runs dry (--empty-s)")
    ap.add_argument("--empty-s", type=float, default=None, help="no mob to pick this long: next centre (default 60)")
    ap.add_argument("--avoid", help="x,y,r;x,y,r...: places no mob is picked in or pulled across (besides the long "
                                    "move's kept no-go zones)")
    ap.add_argument("--bounds", help="x_min,x_max,y_min,y_max (an empty one: open), e.g. --bounds=-11850,,,470: no mob "
                                     "picked outside")
    ap.add_argument("--level-above", type=int, default=None,
                    help="pick mobs up to the main's level + this (default 2, at most 4: the danger rules stop at 6)")
    ap.add_argument("--level-below", type=int, default=None,
                    help="pick mobs down to the main's level - this (default 5, at most 8); grey mobs (the server's "
                         "grey line, core.grey_level) never (wow commander msg_762a6ef1b546)")
    ap.add_argument("--water-ok", action="store_true",
                    help="also pull mobs below the water (default: a mob under water where someone dived is skipped)")
    ap.add_argument("--pack-max", type=int, default=None,
                    help="the most mobs one pull may bring, 2..3 (default 2: alone or a pair; 3: up to three normal "
                         "ones at most the main's level + 1, after empty_pair as for pairs; msg_427f1ebd123b)")
    ap.add_argument("--elite-ok", default=None,
                    help="NAME[,NAME]: also pull these elite / rare mobs (by name, any case): one alone (no other "
                         "hostile within alone_yd), at most the main's level + 3; grind's own walks pass them as "
                         "ignore_danger; the retreat is unchanged (wow commander msg_9e4a4e5dc2e3; default off)")
    ap.add_argument("--parent-pid", type=int, default=0)
    a = ap.parse_args(argv)
    other = running_pid()
    if other:
        print(f"grind: already running (pid {other})", file=sys.stderr)
        return 2
    center = None
    if a.center:
        try:
            x, y = (float(v) for v in a.center.split(","))
        except ValueError:
            print("grind: --center must be x,y", file=sys.stderr)
            return 2
        center = [x, y]
    cfg = {"minutes": a.minutes}
    if a.targets:
        cfg["targets"] = [x.strip() for x in a.targets.split(",") if x.strip()]
    cfg["quest_targets"] = bool(a.quest_targets)
    if a.only_targets and not (a.targets or a.quest_targets):
        print("grind: --only-targets needs --targets or --quest-targets", file=sys.stderr)
        return 2
    cfg["only_targets"] = bool(a.only_targets)
    cfg["water_ok"] = bool(a.water_ok)
    if a.centers:
        cs = []
        for part in a.centers.split(";"):
            try:
                m, xyz = part.strip().split(":", 1)
                x, y, z = (float(v) for v in xyz.split(","))
                cs.append([int(m), x, y, z])
            except ValueError:
                print(f"grind: --centers: bad '{part}' (map:x,y,z)", file=sys.stderr)
                return 2
        if a.center:
            print("grind: --center and --centers: give one", file=sys.stderr)
            return 2
        cfg["centers"] = cs
        center = [cs[0][1], cs[0][2]]
    avoid = []
    for part in (a.avoid or "").split(";"):
        if not part.strip():
            continue
        try:
            x, y, r = (float(v) for v in part.split(","))
        except ValueError:
            print(f"grind: --avoid: bad '{part}' (x,y,r)", file=sys.stderr)
            return 2
        avoid.append({"x": x, "y": y, "r": r, "name": f"avoid {x:g},{y:g}"})
    if a.bounds:
        try:
            parts = [float(v) if v.strip() else None for v in a.bounds.split(",")]
            if len(parts) != 4:
                raise ValueError
        except ValueError:
            print("grind: --bounds must be x_min,x_max,y_min,y_max (empty = open)", file=sys.stderr)
            return 2
        cfg["bounds"] = parts
    if a.empty_s is not None:
        cfg["empty_s"] = a.empty_s
    if a.radius is not None:
        cfg["radius_yd"] = a.radius
    if a.level_above is not None:
        if not 0 <= a.level_above <= 4:
            print("grind: --level-above must be 0..4", file=sys.stderr)
            return 2
        cfg["level_above"] = a.level_above
    if a.pack_max is not None:
        if not 2 <= a.pack_max <= 3:
            print("grind: --pack-max must be 2..3", file=sys.stderr)
            return 2
        cfg["pack_max"] = a.pack_max
    if a.elite_ok:
        cfg["elite_ok"] = [x.strip() for x in a.elite_ok.split(",") if x.strip()][:10]
    if a.level_below is not None:
        if not 0 <= a.level_below <= 8:
            print("grind: --level-below must be 0..8", file=sys.stderr)
            return 2
        cfg["level_below"] = a.level_below
    LOGS.mkdir(parents=True, exist_ok=True)
    stop = LOGS / "grind.stop"
    if stop.exists():
        stop.unlink()
    pid_file = LOGS / "grind.pid"
    pid_file.write_text(f"{os.getpid()} {utc()}", encoding="utf-8")
    try:
        g = Grind(cfg, center=center, notify=a.notify, parent_pid=a.parent_pid, notify_roles=a.notify_role)
        g.zones = list(g.zones) + avoid
        why = g.run()
    finally:
        try:
            if pid_file.read_text().split()[0] == str(os.getpid()):
                pid_file.unlink()
        except (OSError, IndexError):
            pass
    print(f"grind: stopped: {why}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
