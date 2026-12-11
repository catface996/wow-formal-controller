"""Per-round timeline of the mob target trace (logs/mobtrace.jsonl, collector/mobtrace.py; Supervisor msg_3430340156c4 D),
so a flicker of a mob's target / attacking / position / viewers shows in one command. Read-only.

    python scripts/mobtrace.py --since 2026-12-11T07:04 --until 2026-12-11T07:06 [--mob <id or name> ...]
                               [--member Owenheal] [--logs <dir>]

--since / --until: UTC (ISO; "Z" or not, seconds optional); --mob: an id (exact) or a name (part of it, any case), more
than one allowed; --member: that member's own rows (combat, attacked, attackers) and, without --mob, only the mobs that
targeted or attacked it in the window. Reads mobtrace.jsonl, then mobtrace.1.jsonl (the rotated one) of --logs (default
the project's logs/; a rotation between the two reads: read()). Every row: time, target (the member's name when it is
one, else the id), attacking, pos (Y / -),
hp %, the viewers (seen_by), the nearest one and the guards' marks on it (kinds with seconds left, collector/mobtrace.py;
the rogue's protect_plan and the paladin's rescue pass over a sheeped / gouged mob); "*" marks a field that changed
since the mob's row before (for the marks: the kinds), a "(not in this round's line)" row a round it was missing from
between two rounds it was in (not in the record, or left out as a far idle mob: no target, not attacking, no mark,
over 50 yd from everyone). Each mob ends with how many times each field changed; rounds whose marks could not all be
read are counted at the top."""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
CUR, PREV = "mobtrace.jsonl", "mobtrace.1.jsonl"
FILES = (CUR, PREV)   # the current file first (read: a rotation between the two reads)
TRIES = 3
FIELDS = ("target", "attacking", "pos", "seen_by", "marks")


def epoch(text):
    """An ISO UTC time ("2026-12-11T07:04", "...:05.2Z", a space for the T) -> epoch seconds."""
    s = str(text).strip().replace(" ", "T")
    if s.endswith("Z"):
        s = s[:-1]
    d = datetime.fromisoformat(s)
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def _stamp(p):
    """Which file is at p now: (file index, size, mtime) or None when there is none."""
    try:
        s = p.stat()
    except OSError:
        return None
    return (s.st_ino, s.st_size, s.st_mtime_ns)


def _text(p):
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return ""


def read(logs=LOGS, since=None, until=None):
    """The trace lines of both files whose ts lies in [since, until] (epoch s, None: open), sorted by ts.
    The current file is read first, then mobtrace.1.jsonl (review-spot-trail-cd-20261211 item 6): when the collector
    rotates between the two reads, the file just read as the current one is the one read as .1, so no file that is
    still there is missed (the other order missed it: .1 read, rotated, the new current read). When .1 changed
    meanwhile (another file, size or time) both are read again, up to TRIES times, so the lines of the new current
    file are there too; a line read twice (ts and seq) is listed once."""
    d = Path(logs)
    texts = []
    for _ in range(TRIES):
        before = _stamp(d / PREV)
        texts = [_text(d / name) for name in FILES]
        if _stamp(d / PREV) == before:
            break
    out, seen = [], set()
    for text in texts:
        for raw in text.splitlines():
            try:
                r = json.loads(raw)
            except ValueError:
                continue
            ts = r.get("ts") if isinstance(r, dict) else None
            if not isinstance(ts, (int, float)):
                continue
            if (since is not None and ts < since) or (until is not None and ts > until):
                continue
            key = (ts, r.get("seq"))
            if key in seen:
                continue
            seen.add(key)
            out.append(r)
    out.sort(key=lambda r: r["ts"])
    return out


def hhmmss(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%H:%M:%S.%f")[:-4]


def matches(m, sel):
    for s in sel:
        if str(m.get("id")) == s or s.lower() in str(m.get("name") or "").lower():
            return True
    return False


def pick_mobs(lines, mobs=(), member=None):
    """[(id, name)] of the mobs to show, in the order they first appear."""
    on = {x.get("id") for r in lines for x in r.get("mobs") or []
          if member and member in (x.get("attacking"), x.get("target_name"))}
    seen, out = set(), []
    for r in lines:
        for m in r.get("mobs") or []:
            k = m.get("id")
            if k in seen:
                continue
            if mobs and not matches(m, mobs):
                continue
            if not mobs and member and k not in on:
                continue
            seen.add(k)
            out.append((k, m.get("name")))
    return out


def cell(m):
    tgt = m.get("target_name") or m.get("target") or "-"
    mk = m.get("marks") if isinstance(m.get("marks"), dict) else {}
    return {"target": str(tgt), "attacking": str(m.get("attacking") or "-"), "pos": "Y" if m.get("pos") else "-",
            "hp": "?" if m.get("hp_pct") is None else str(m.get("hp_pct")),
            "seen_by": ",".join(m.get("seen_by") or []) or "-", "nearest": str(m.get("nearest") or "-"),
            "marks": ",".join(sorted(mk)) or "-",
            "marks_s": ",".join(f"{k} {v}s" for k, v in sorted(mk.items())) or "-"}


def mob_rows(lines, mid):
    """The text rows of one mob over the lines, then its change counts."""
    rows, prev, changes, gone = [], None, dict.fromkeys(FIELDS, 0), 0
    present_before = False
    for r in lines:
        m = next((x for x in r.get("mobs") or [] if x.get("id") == mid), None)
        if m is None:
            if present_before:
                rows.append(f"  {hhmmss(r['ts'])}  (not in this round's line)")
                gone += 1
            present_before = False
            continue
        c = cell(m)
        mark = {f: ("*" if prev is not None and c[f] != prev[f] else " ") for f in FIELDS}
        for f in FIELDS:
            if mark[f] == "*":
                changes[f] += 1
        rows.append(f"  {hhmmss(r['ts'])}  target={c['target']:<12}{mark['target']} attacking={c['attacking']:<10}"
                    f"{mark['attacking']} pos={c['pos']}{mark['pos']} hp={c['hp']:>3}  seen={c['seen_by']}"
                    f"{mark['seen_by']} nearest={c['nearest']} marks={c['marks_s']}{mark['marks']}".rstrip())
        prev, present_before = c, True
    tail = ", ".join(f"{f} {n}" for f, n in changes.items())
    rows.append(f"  changes: {tail}, missing rounds {gone}")
    return rows


def member_rows(lines, member):
    rows, prev = [], None
    for r in lines:
        e = (r.get("members") or {}).get(member)
        if e is None:
            continue
        txt = (f"combat={'Y' if e.get('combat') else '-'} attacked={'Y' if e.get('attacked') else '-'} "
               f"attackers={','.join(map(str, e.get('attackers') or [])) or '-'}"
               f"{' unseen=' + ','.join(map(str, e['unseen'])) if e.get('unseen') else ''}"
               f"{' (not read)' if e.get('ok') is False else ''}")
        rows.append(f"  {hhmmss(r['ts'])}  {txt}{'' if prev is None or txt == prev else '  *'}")
        prev = txt
    return rows


def report(lines, mobs=(), member=None):
    """The whole printout as a list of lines."""
    if not lines:
        return ["no trace lines in that time (logs/mobtrace.jsonl is written in fight rounds only)"]
    out = [f"{len(lines)} rounds {hhmmss(lines[0]['ts'])} - {hhmmss(lines[-1]['ts'])} UTC"]
    unread = [r["marks_error"] for r in lines if r.get("marks_error")]
    if unread:
        out.append(f"marks not all read in {len(unread)} rounds (the last: {unread[-1]})")
    if member:
        out.append(f"member {member}")
        out += member_rows(lines, member) or ["  (not in these lines)"]
    picked = pick_mobs(lines, mobs, member)
    if not picked:
        out.append("no mob matches")
    for mid, name in picked:
        out.append(f"mob {mid} {name}")
        out += mob_rows(lines, mid)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--since", help="UTC, ISO")
    ap.add_argument("--until", help="UTC, ISO")
    ap.add_argument("--mob", action="append", default=[], help="mob id or (part of its) name; repeatable")
    ap.add_argument("--member", help="a member's own rows; without --mob only the mobs on it")
    ap.add_argument("--logs", default=str(LOGS), help="the logs folder (an archive copy)")
    a = ap.parse_args(argv)
    lines = read(a.logs, epoch(a.since) if a.since else None, epoch(a.until) if a.until else None)
    text = "\n".join(report(lines, a.mob, a.member))
    try:
        sys.stdout.write(text + "\n")
    except UnicodeEncodeError:   # a cp1252 console and a Chinese mob name
        sys.stdout.buffer.write((text + "\n").encode("utf-8", errors="replace"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
