"""G2 (Supervisor msg_b282b61c5973; the user's rule via msg_15b81ba90095: "当还有被变羊后的怪没有击杀的时候，不能向下一个目标
移动，要把变羊后的怪物也击杀"): the live sheep the guards' marks show, for the long move's walker (longmove/engine.py, its
pause "sheep") and loot+ (lootplus/runner.py, its refusal / stop "sheep"). Pure: the read is the caller's (Live.sheep,
longmove/live.py: data/marks/<member>.json merged by decide/marks.py read_all, the live directory only, never
data/marks-dry; expired marks dropped, a sheep the tank opened on (its "woken" mark) left out).

SheepWatch.check(now, read) -> {"sheep": {mob id: until}, "unknown": bool, "error": text or None, "fails": n,
"gave_up": bool}:
  - a good read (no exception, no marks file it could not use): its sheep still running at now; fails 0;
  - a failed read (read() raised, or a file read_all skipped as unusable or busy, being replaced: its sheep unknown;
    review-sheep-only-20261211 low 2): what the files it could read show, plus the last good read's sheep that are
    still running (a mark carries its own end, so a known sheep
    holds a move no longer than its Polymorph); nothing known: "unknown" for the first READ_TRIES failed reads in a
    row (the caller waits, a second or so each), then no more: the move / loot goes on as if no sheep were left, and
    gave_up is True once, the read that passes READ_TRIES (the caller logs it). A failure never stops a trip for good.
Once per now (a second call in the same tick gives the same answer, no second read)."""
READ_TRIES = 3


class SheepWatch:
    def __init__(self, tries=READ_TRIES):
        self.tries = tries
        self.fails = 0           # failed reads in a row
        self.last = {}           # the last good read's sheep {mob id: until}
        self.seen_t, self.seen = None, None

    def check(self, now, read):
        if self.seen_t == now and self.seen is not None:
            return self.seen
        error, got, problems = None, {}, {}
        try:
            ans = read()
            got = {str(k): float(v) for k, v in ((ans or {}).get("sheep") or {}).items()
                   if isinstance(v, (int, float)) and not isinstance(v, bool)}
            problems = (ans or {}).get("problems") or {}
            if problems:
                error = "; ".join(f"{k}: {v}" for k, v in sorted(problems.items()))[:300]
        except Exception as x:  # noqa: BLE001  a read that fails is judged below, it never stops the caller
            error = f"{type(x).__name__}: {str(x)[:200]}"
        live = {k: v for k, v in got.items() if v > now}
        gave_up = False
        if error is None:
            self.fails, self.last = 0, dict(live)
        else:
            self.fails += 1
            live = {**{k: v for k, v in self.last.items() if v > now}, **live}
            gave_up = self.fails == self.tries + 1
        unknown = error is not None and not live and self.fails <= self.tries
        self.seen_t = now
        self.seen = {"sheep": live, "unknown": unknown, "error": error, "fails": self.fails, "gave_up": gave_up}
        return self.seen
