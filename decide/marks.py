"""Marks: what one character's guard tells the others about mobs (2026-12-04), so that nobody wakes a sheep, nobody
stacks a second stun on a stunned mob, the mage keeps off the tank's lock and off a mob with a damage-over-time on it.

Each guard writes only its own file, data/marks/<member>.json, so five processes never write the same file:

    {"schema": 1, "self": "Owenfrost", "ts": 1796364240.8,
     "marks": {"sheep": {"<mob id>": <until ts>}, "gouge": {...}, "stun": {...}, "dot": {...}, "focus": {...}}}

Kinds:
  sheep   Polymorph (Owenfrost)                 damage wakes it
  gouge   Gouge (Owenblade)                     damage wakes it
  stun    Hammer of Justice (Owenlight)         does not break on damage; just do not stack another stun
  dot     a damage-over-time on it (Owenheal's Shadow Word: Pain): sheeping it would be woken at once
  focus   the mob the tank has locked (Owentank): the mage does not sheep it
  woken   a sheep the tank opened on because only sheep were left (Owentank, decide/trees/tank.py sheep_only;
          Supervisor msg_b282b61c5973 G1): its attack on it accepted and it within melee reach, so the hit lands.
          read_all takes such a mob out of "sheep" for every reader (nobody waits for the mage to see it broken), and
          the mage withdraws its own sheep on it

A tree publishes its marks in ctx.memory["marks"] = {kind: {mob id: until}}; the guard writes them after the pass
when they changed (expired ones dropped). Every pass the guard reads all five files: ctx.marks is the merged view
(entries still valid now), its own included.

A guard in dry run (--dry-run) writes its file to data/marks-dry instead (infra review item 6): the live guards read
only data/marks, so a mob that a dry-run mage merely decided to sheep is never skipped by the live party. A dry-run
guard reads both directories.

One file that cannot be used (not JSON, wrong shape) is skipped on its own (infra review item 11): it never stops the
other files from being read. A file still being replaced after _read's tries (busy) is skipped quietly for the guards
(they read again next round); a reader that must not take a missing file's marks as none asks read_all(busy=True) and
gets it in `problems` too (longmove/live.py Live.sheep, G2: review-sheep-only-20261211 low 2)."""
import json
import time
from pathlib import Path

from collector import snapshot

MARKS_DIR = snapshot.ROOT / "data" / "marks"
DRY_DIR = snapshot.ROOT / "data" / "marks-dry"
SCHEMA = 1
KINDS = ("sheep", "gouge", "stun", "dot", "focus", "woken")
WAKES_ON_DAMAGE = ("sheep", "gouge")      # never hit these
BUSY = object()                           # _read: the file was still being replaced on every try
READ_TRIES = 3                            # _read's tries of a busy file
CONTROLLED = ("sheep", "gouge", "stun")   # never add crowd control on these


def path_for(name, base=None):
    return Path(base or MARKS_DIR) / f"{name}.json"


def dry_dir_for(base=None):
    """Where a dry-run guard writes, next to the live directory `base`: data/marks -> data/marks-dry."""
    b = Path(base or MARKS_DIR)
    return DRY_DIR if b == MARKS_DIR else b.with_name(b.name + "-dry")


def clean(marks, now):
    """Only known kinds, ids as text, entries that are still valid at `now`. Anything not shaped like
    {kind: {id: until}} gives nothing for that part (a whole non-dict: {})."""
    out = {}
    if not isinstance(marks, dict):
        return out
    for kind in KINDS:
        ids = marks.get(kind)
        if not isinstance(ids, dict):
            continue
        got = {str(k): float(v) for k, v in ids.items()
               if isinstance(v, (int, float)) and not isinstance(v, bool) and v > now}
        if got:
            out[kind] = got
    return out


def write(name, marks, now=None, base=None):
    """Write this member's marks (already cleaned). -> True when written."""
    now = time.time() if now is None else now
    return snapshot.write({"schema": SCHEMA, "self": name, "ts": round(now, 3), "marks": clean(marks, now)},
                          path_for(name, base))


def _read(f):
    """One marks file -> its JSON, None when it is gone, BUSY when it was being replaced on each of READ_TRIES tries
    (Windows: PermissionError). A file that is not JSON raises ValueError at once: writers replace files whole, so bad
    text is not a half-written file."""
    for i in range(READ_TRIES):
        try:
            return json.loads(Path(f).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except PermissionError:  # Windows: being replaced
            time.sleep(0.01 * (i + 1))
    return BUSY


def read_all(now=None, base=None, problems=None, busy=False):
    """-> {kind: {mob id: until}} of every member's marks still valid at `now` (the latest until wins). `base` is a
    directory or a list of them. A file that cannot be used is skipped; when `problems` (a dict) is given, file name
    -> why is put into it. A busy file (still being replaced after READ_TRIES tries) is skipped too, into `problems`
    only with busy=True: the guards leave it out (they read again next round, their logs unchanged); Live.sheep asks
    for it, so a busy read is no good read "without sheep" (review-sheep-only-20261211 low 2). A mob with a "woken"
    mark (the tank opened on it, the only sheep left) is no "sheep" in the result (awake)."""
    now = time.time() if now is None else now
    out = {}
    bases = base if isinstance(base, (list, tuple)) else [base]
    for b in bases:
        d = Path(b or MARKS_DIR)
        try:
            files = sorted(d.glob("*.json"))
        except OSError:
            continue
        for f in files:
            try:
                rec = _read(f)
                if rec is None:
                    continue
                if rec is BUSY:
                    if busy and problems is not None:
                        problems[str(f)] = f"busy: still being replaced after {READ_TRIES} reads (PermissionError)"
                    continue
                if not isinstance(rec, dict):
                    raise ValueError("not a JSON object")
                got = clean(rec.get("marks"), now)
            except Exception as e:  # noqa: BLE001  one bad file must not blind every guard
                if problems is not None:
                    problems[str(f)] = f"{type(e).__name__}: {str(e)[:120]}"
                continue
            for kind, ids in got.items():
                cur = out.setdefault(kind, {})
                for k, until in ids.items():
                    cur[k] = max(until, cur.get(k, 0.0))
    return awake(out)


def awake(merged):
    """A merged view with the sheep the tank opened on ("woken") taken out of "sheep" (Supervisor msg_b282b61c5973
    G1: the tank's hit lands on the only sheep left; the others join it without waiting for the mage to see it
    broken, and the mage withdraws its sheep there). The "woken" kind itself stays."""
    woke = merged.get("woken") or {}
    sheep = {k: v for k, v in (merged.get("sheep") or {}).items() if k not in woke}
    if sheep:
        merged["sheep"] = sheep
    else:
        merged.pop("sheep", None)
    return merged


def ids(merged, kinds):
    """The mob ids carrying any of these kinds."""
    return {k for kind in kinds for k in (merged or {}).get(kind) or {}}
