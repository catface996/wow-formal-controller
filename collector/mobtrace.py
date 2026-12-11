"""Mob target trace (Supervisor msg_3430340156c4 D: logging only, nothing reads it to decide).

2026-12-11 07:04-07:06 (Gnomeregan) Owenblade and Owenlight flipped every 1-3 s, both in the same rounds, between
assisting the tank and the mob on Owenheal (the rogue's C3_protect_healer: the mob's target is the healer, attacking
set, a position; the paladin's rescue: target id or attacking the healer, with a position). The collector kept no
per-round mob history, so which record field flickered could not be told. Now, in a fight round only (fight_round: a
member in combat or attacked, a mob on a member, or any record mob with a target), one compact line per round goes to
logs/mobtrace.jsonl:
  {"t", "ts", "seq",                                       the record's round time (UTC), its ts and seq
   "mobs": [{"id", "name", "target" (its look target's id or None), "target_name" (only when that is a member: the
             member's name), "attacking" (the record's value: the member it attacks or None), "pos" (true / false:
             the record has its position), "hp_pct", "seen_by" (the members whose look showed it this round, sorted),
             "nearest" (the viewer whose sighting the record keeps: its target, attacking, pos come from that look)}],
   "far_mobs": only when some were left out: how many record mobs had no row (below),
   "members": {name: {"combat", "attacked", "attackers" (ids of the record's attackers), "unseen" (those of them
               only its own status lists: nobody's look shows them), "ok": false only when its read failed}},
   "marks_error": only when the marks could not all be read (see below)}
A record mob gets a row only when it has a target, attacks a member, carries a mark, or is within NEAR_YD of a member
(a viewer's distance, or a member's position against its own): the far idle critters of the 100 yd record are left out
(review-spot-trail-cd-20261211 item 5: they were most of a line in the open world).
A mob row also has "marks": {kind: seconds left} when a guard marks it (review-spot-trail-cd-20261211 item 4: the
rogue's protect_plan and the paladin's rescue_target pass over a mob that is asleep, S.asleep = a sheep / gouge mark,
and that is not in the record): read-only from the live guards' files data/marks/<member>.json next to the snapshot
(never data/marks-dry), merged as the guards merge them (decide/marks.py read_all: the latest until of a kind wins,
expired ones at the round's ts dropped). A marks file that cannot be used, or the read failing as a whole, puts
"marks_error" into the line and the line is written all the same.
The file is rotated at MAX_BYTES (50 MB): the full one becomes mobtrace.1.jsonl (the one before that is dropped), a new
one begins: at most ~100 MB. A write that fails never changes the round: Trace.write catches everything and says so
(the runner counts it in the minute summary). Read it with scripts/mobtrace.py."""
import json
import os
import time
from pathlib import Path

from . import record

FILE = "mobtrace.jsonl"
PREV = "mobtrace.1.jsonl"
MAX_BYTES = 50 * 1024 * 1024   # then one rotated file: at most ~100 MB (review-spot-trail-cd-20261211 item 5)
NEAR_YD = 50.0     # a mob row is kept when the mob is this near a member, or has a target, attacks, or is marked


def fight_round(rec):
    """A round worth a line: a member in combat or attacked, or a mob on a member (record.fight_sign), or any record
    mob with a target."""
    return record.fight_sign(rec) or any((m.get("target") or None) for m in rec.get("mobs") or [])


def round_ts(rec):
    """The round's time (the record's ts; now when it has none): marks are judged at it."""
    ts = rec.get("ts")
    return float(ts) if isinstance(ts, (int, float)) and not isinstance(ts, bool) else time.time()


def read_marks(marks_dir, now):
    """The live guards' marks valid at `now`, merged as the guards merge them (decide/marks.py read_all, read-only) ->
    ({kind: {mob id: until}}, the error text or None: the files it skipped and why, or the read failing as a whole).
    Never raises."""
    try:
        from decide import marks as guard_marks   # the guards' own reader; nothing else of decide is used here
        problems = {}
        merged = guard_marks.read_all(now=now, base=Path(marks_dir), problems=problems)
        err = "; ".join(f"{Path(f).name}: {why}" for f, why in sorted(problems.items()))
        return merged, (err[:200] or None)
    except Exception as e:  # noqa: BLE001  the trace is for review; the line is written without marks
        return {}, f"{type(e).__name__}: {str(e)[:160]}"


def mob_marks(marks, mid, now):
    """{kind: seconds left} of the marks on this mob ({} when none)."""
    if mid is None:
        return {}
    k = str(mid)
    return {kind: round(ids[k] - now, 1) for kind, ids in sorted((marks or {}).items()) if k in ids}


def near_party(x, members):
    """The record mob x is within NEAR_YD of a member: a viewer's distance (its seen_by), or a member's position
    against the mob's (a member that does not see it: line of sight)."""
    seen = x.get("seen_by")
    for d in (seen.values() if isinstance(seen, dict) else ()):
        if isinstance(d, (int, float)) and not isinstance(d, bool) and d <= NEAR_YD:
            return True
    pos = record.xyz(x.get("pos"))
    if pos is None:
        return False
    for m in members.values():
        d = record.distance(record.xyz(m.get("pos")), pos) if isinstance(m, dict) else None
        if d is not None and d <= NEAR_YD:
            return True
    return False


def line(rec, marks=None, marks_error=None):
    """The trace line of one record (see the module docstring); marks: read_marks' merged view (None: not read)."""
    now = round_ts(rec)
    members = rec.get("members") or {}
    ids = {str(m.get("id")): n for n, m in members.items() if isinstance(m, dict) and m.get("id") is not None}
    mobs, far = [], 0
    for x in rec.get("mobs") or []:
        t = x.get("target") if isinstance(x.get("target"), dict) else None
        tid = None if t is None or t.get("id") is None else str(t["id"])
        mk = mob_marks(marks, x.get("id"), now)
        if not (tid is not None or x.get("attacking") or mk or near_party(x, members)):
            far += 1                   # a far idle critter: left out (review-spot-trail-cd-20261211 item 5)
            continue
        m = {"id": x.get("id"), "name": x.get("name"), "target": tid}
        if tid in ids:
            m["target_name"] = t.get("name")
        m.update(attacking=x.get("attacking"), pos=bool(x.get("pos")), hp_pct=x.get("hp_pct"),
                 seen_by=sorted(x.get("seen_by") or {}), nearest=x.get("nearest"))
        if mk:
            m["marks"] = mk
        mobs.append(m)
    mem = {}
    for n, m in members.items():
        if not isinstance(m, dict):
            continue
        att = [a for a in m.get("attackers") or [] if isinstance(a, dict)]
        e = {"combat": m.get("combat"), "attacked": m.get("attacked"), "attackers": [a.get("id") for a in att],
             "unseen": [a.get("id") for a in att if a.get("seen") is False]}
        if not m.get("ok"):
            e["ok"] = False
        mem[n] = e
    out = {"t": rec.get("time"), "ts": rec.get("ts"), "seq": rec.get("seq"), "mobs": mobs, "members": mem}
    if far:
        out["far_mobs"] = far
    if marks_error:
        out["marks_error"] = marks_error
    return out


class Trace:
    """logs/mobtrace.jsonl of one collector (its only writer). marks_dir: the live guards' marks directory
    (data/marks next to the snapshot; None: no marks in the lines)."""

    def __init__(self, log_dir, max_bytes=MAX_BYTES, marks_dir=None):
        self.path = Path(log_dir) / FILE
        self.prev = Path(log_dir) / PREV
        self.max_bytes = max_bytes
        self.marks_dir = None if marks_dir is None else Path(marks_dir)
        self.error = None   # the last write error's text

    def rotate(self):
        """The file past max_bytes becomes mobtrace.1.jsonl. A move that fails (a reader holds a file open on
        Windows) is tried again on the next line; the line is written all the same."""
        try:
            if self.path.stat().st_size < self.max_bytes:
                return False
            os.replace(self.path, self.prev)
            return True
        except OSError:
            return False

    def write(self, rec):
        """One line for a fight round. -> True written, None not a fight round, False the write failed (self.error).
        Never raises."""
        try:
            if not fight_round(rec):
                return None
            marks, marks_error = (None, None) if self.marks_dir is None else read_marks(self.marks_dir, round_ts(rec))
            text = json.dumps(line(rec, marks, marks_error), ensure_ascii=False, separators=(",", ":"), default=str)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.rotate()
            with self.path.open("a", encoding="utf-8") as f:
                f.write(text + "\n")
            return True
        except Exception as e:  # noqa: BLE001  the trace is for review; the round comes first
            self.error = f"{type(e).__name__}: {str(e)[:160]}"
            return False
