"""Module log files (logs/<name>.jsonl), cleaned up as they go (user 2026-12-06: "日志文件要定期清理").

append() writes one line; before it, the file is archived when it has grown past MAX_BYTES or was last written on an
earlier day (UTC): it is moved to logs/archive/<name>-<its last day>-<time>.jsonl and a new file begins. Archives older
than KEEP_DAYS are deleted (looked at no more than once an hour per process). Every module has its own log file and
is its only writer, so a move never races another writer; a move that fails (another process holds the file open on
Windows) is simply tried again on a later line.

The console (heal-guard-app) tails logs/<name>.jsonl and starts the new file from its beginning when it shrinks; the
offline tools read logs/ (scripts/*.py --logs dir for an archive)."""
import os
import time
from datetime import datetime, timezone
from pathlib import Path

MAX_BYTES = 20 * 1024 * 1024
KEEP_DAYS = 30
ARCHIVE = "archive"
PRUNE_EVERY_S = 3600.0

_pruned = {}   # archive dir -> when it was last pruned (this process)


def _day(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y%m%d")


def rotate_if_due(path, now=None, max_bytes=MAX_BYTES):
    """Archive `path` when it is too big or from an earlier UTC day. -> the archive path, or None."""
    now = time.time() if now is None else now
    try:
        st = os.stat(path)
    except OSError:
        return None
    if st.st_size == 0 or (st.st_size < max_bytes and _day(st.st_mtime) == _day(now)):
        return None
    path = Path(path)
    arch = path.parent / ARCHIVE
    try:
        arch.mkdir(parents=True, exist_ok=True)
        stamp = datetime.fromtimestamp(now, timezone.utc).strftime("%H%M%S")
        dest = arch / f"{path.stem}-{_day(st.st_mtime)}-{stamp}{path.suffix}"
        n = 1
        while dest.exists():
            dest = arch / f"{path.stem}-{_day(st.st_mtime)}-{stamp}-{n}{path.suffix}"
            n += 1
        os.replace(path, dest)
    except OSError:
        return None   # held open elsewhere: the next line tries again
    return dest


def prune(arch, now=None, keep_days=KEEP_DAYS):
    """Delete archive files older than keep_days (by their last write). -> how many were deleted."""
    now = time.time() if now is None else now
    gone = 0
    try:
        files = list(Path(arch).glob("*.jsonl"))
    except OSError:
        return 0
    for f in files:
        try:
            if now - f.stat().st_mtime > keep_days * 86400:
                f.unlink()
                gone += 1
        except OSError:
            pass
    return gone


def append(path, line, now=None):
    """Append one line (no newline needed) to a module log, archiving / pruning first when it is due."""
    now = time.time() if now is None else now
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rotate_if_due(path, now)
    arch = path.parent / ARCHIVE
    if now - _pruned.get(str(arch), -1e18) >= PRUNE_EVERY_S:
        _pruned[str(arch)] = now
        prune(arch, now)
    with path.open("a", encoding="utf-8") as f:
        f.write(line.rstrip("\n") + "\n")
