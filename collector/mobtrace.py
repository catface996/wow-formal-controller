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
   "members": {name: {"combat", "attacked", "attackers" (ids of the record's attackers), "unseen" (those of them
               only its own status lists: nobody's look shows them), "ok": false only when its read failed}}}
The file is rotated at MAX_BYTES: the full one becomes mobtrace.1.jsonl (the one before that is dropped), a new one
begins. A write that fails never changes the round: Trace.write catches everything and says so (the runner counts it
in the minute summary). Read it with scripts/mobtrace.py."""
import json
import os
from pathlib import Path

from . import record

FILE = "mobtrace.jsonl"
PREV = "mobtrace.1.jsonl"
MAX_BYTES = 20 * 1024 * 1024


def fight_round(rec):
    """A round worth a line: a member in combat or attacked, or a mob on a member (record.fight_sign), or any record
    mob with a target."""
    return record.fight_sign(rec) or any((m.get("target") or None) for m in rec.get("mobs") or [])


def line(rec):
    """The trace line of one record (see the module docstring)."""
    members = rec.get("members") or {}
    ids = {str(m.get("id")): n for n, m in members.items() if isinstance(m, dict) and m.get("id") is not None}
    mobs = []
    for x in rec.get("mobs") or []:
        t = x.get("target") if isinstance(x.get("target"), dict) else None
        tid = None if t is None or t.get("id") is None else str(t["id"])
        m = {"id": x.get("id"), "name": x.get("name"), "target": tid}
        if tid in ids:
            m["target_name"] = t.get("name")
        m.update(attacking=x.get("attacking"), pos=bool(x.get("pos")), hp_pct=x.get("hp_pct"),
                 seen_by=sorted(x.get("seen_by") or {}), nearest=x.get("nearest"))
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
    return {"t": rec.get("time"), "ts": rec.get("ts"), "seq": rec.get("seq"), "mobs": mobs, "members": mem}


class Trace:
    """logs/mobtrace.jsonl of one collector (its only writer)."""

    def __init__(self, log_dir, max_bytes=MAX_BYTES):
        self.path = Path(log_dir) / FILE
        self.prev = Path(log_dir) / PREV
        self.max_bytes = max_bytes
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
            text = json.dumps(line(rec), ensure_ascii=False, separators=(",", ":"), default=str)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.rotate()
            with self.path.open("a", encoding="utf-8") as f:
                f.write(text + "\n")
            return True
        except Exception as e:  # noqa: BLE001  the trace is for review; the round comes first
            self.error = f"{type(e).__name__}: {str(e)[:160]}"
            return False
