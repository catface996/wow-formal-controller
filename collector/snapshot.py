"""The shared record on disk: data/snapshot.json, written by the collector, read by everyone else.

Windows: replacing a file another process has open fails (PermissionError), and so does opening one while it is
being replaced. The writer retries, a reader retries and otherwise keeps its last good copy."""
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "data" / "snapshot.json"
STALE_MIN_S = 3.0      # a record older than this ...
STALE_ROUNDS = 2.5     # ... and older than this many poll periods is too old to act on (the collector stopped)
FUTURE_S = 1.0         # a record more than this far in the future (the clock was set back) is not trusted either


def write(rec, path=SNAPSHOT, tries=6):
    """Write the record through a temp file + os.replace. -> True when it landed. A replace refused by another
    process's open handle (PermissionError) is tried `tries` times, a short sleep between two tries, none after the
    last (tries=1: one try, no sleep: data/party_items.json, review-lootplus-p0-20261209 item 3)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        for i in range(tries):
            try:
                os.replace(tmp, path)
                return True
            except PermissionError:
                if i + 1 < tries:
                    time.sleep(0.03 * (i + 1))
    except OSError:
        pass
    try:
        tmp.unlink(missing_ok=True)
    except OSError:
        pass
    return False


def read(path=SNAPSHOT, tries=5):
    """-> the current record, or None when there is none (or it cannot be read right now)."""
    for i in range(tries):
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (PermissionError, ValueError):  # caught mid-replace
            time.sleep(0.02 * (i + 1))
        except OSError:
            return None
    return None


def age_s(rec, now=None):
    now = time.time() if now is None else now
    try:
        return now - float(rec["ts"])
    except (TypeError, KeyError, ValueError):
        return None


def is_stale(rec, now=None):
    """True when the record is missing, too old to act on, or dated in the future (more than FUTURE_S: the clock
    went back). The collector's ts is the start of its round, so the age covers how long the reads took."""
    age = age_s(rec, now)
    if age is None:
        return True
    try:
        period = float(rec.get("poll_s") or 1)
    except (TypeError, ValueError):
        period = 1.0
    return age > max(STALE_MIN_S, STALE_ROUNDS * period) or age < -FUTURE_S
