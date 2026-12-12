"""The operator's manual hold: for a few minutes a guard sends no move / follow, so the operator can walk the character.

Why (wow commander 2026-12-12 msg_35ffffe5fa6c): at Shady Rest the operator's move_to on Owenheal / Owenfrost more than
5-8 yd west was undone, the character back where it started: path_plan there is complete (6, 10, 20, 40 yd), but the
healer's and the mage's guards keep a server follow on the main out of combat (follow_main, every ~30 s at 10+ yd),
and the server's follow walks them straight back behind him.

  python3 -m decide.manual Owenheal Owenfrost --minutes 5     # hold (all: the five)
  python3 -m decide.manual all --clear                         # end it now
  python3 -m decide.manual --show

The file is data/manual/<member>.json {"until": epoch s, "set": epoch s}; the guard (decide/execute.py
manual_until) reads it on each move / follow it would send: while it lasts those are not sent (the log shows the
result why "manual") and its server follow is stopped once. Casts, attacks and the rest go on (it still heals and
fights). Nothing to restart: the guards read the file as it is."""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "data" / "manual"
MEMBERS = ("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade")
MAX_MIN = 60.0


def path_of(member, root=ROOT):
    return Path(root) / "data" / "manual" / f"{member}.json"


def hold(member, minutes, now=None, root=ROOT):
    now = time.time() if now is None else now
    p = path_of(member, root)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"until": now + minutes * 60.0, "set": now}), encoding="utf-8")
    tmp.replace(p)
    return now + minutes * 60.0


def clear(member, root=ROOT):
    path_of(member, root).unlink(missing_ok=True)


def show(now=None, root=ROOT):
    now = time.time() if now is None else now
    out = {}
    for m in MEMBERS:
        try:
            until = float(json.loads(path_of(m, root).read_text(encoding="utf-8")).get("until"))
        except (OSError, ValueError, TypeError, AttributeError):
            continue
        if until > now:
            out[m] = round(until - now)
    return out


def main(argv=None, root=ROOT, now=None):
    ap = argparse.ArgumentParser(prog="python3 -m decide.manual", description=__doc__.split("\n\n")[0])
    ap.add_argument("members", nargs="*", help="member names, or all")
    ap.add_argument("--minutes", type=float, help=f"hold this long (at most {MAX_MIN:g})")
    ap.add_argument("--clear", action="store_true")
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args(argv)
    names = list(MEMBERS) if a.members == ["all"] else a.members
    bad = [n for n in names if n not in MEMBERS]
    if bad:
        print(f"decide.manual: unknown member {', '.join(bad)} (one of {', '.join(MEMBERS)} or all)", file=sys.stderr)
        return 2
    if a.clear:
        for n in names:
            clear(n, root)
        print("cleared: " + (", ".join(names) or "-"))
    elif a.minutes is not None:
        if not names or not 0 < a.minutes <= MAX_MIN:
            print(f"decide.manual: give members and 0 < --minutes <= {MAX_MIN:g}", file=sys.stderr)
            return 2
        for n in names:
            until = hold(n, a.minutes, now, root)
        print(f"held: {', '.join(names)} until {time.strftime('%H:%M:%S', time.gmtime(until))}Z "
              "(no move / follow from their guards; casts go on)")
    held = show(now, root)
    if a.show or not (a.clear or a.minutes is not None):
        print("holds: " + (", ".join(f"{m} {s} s left" for m, s in held.items()) or "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
