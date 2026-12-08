"""Did a cast the server accepted fail after all? (Supervisor msg_93b5c09eaa35 for the user: "各守护读自己的 events（只在
上一轮有 OK queued 的施法时读），cast failed 就取消这次 GCD/读条等待，AURA_BOUNCED 按 buff 已在处理"; narrowed by msg_061f33073075:
the backend load matters, one read after each accepted cast, one more in the middle of a long cast bar.)

Why: "OK queued cast <id> <target>" only says the cast passed the server's up-front checks; the real outcome comes later
and only in the `events` tool (measured 2026-12-08 in Southshore, the healer guard stopped): Renew on a target that
already had it answered OK, spent no mana, and events said "cast failed: Renew (code 7 SPELL_FAILED_AURA_BOUNCED — A
more powerful spell is already active)"; a cast sent after the global cooldown while the character's own cast bar ran
cancelled that bar: "cast failed: Heal (interrupted)", no mana spent. Until now the guard waited out such a cast's
global cooldown and cast bar for nothing (and kept a failed Desperate Prayer locked for its 10 minute cooldown).

ONE READER per character: `events` answers {"events": [str, ...]}, the messages the character received since the last
call of anyone (at most 30 lines a call, no timestamps). A second reader would take lines from this one. Only this guard
reads its character's queue; no other module, script or agent may call it while the guard runs.

When a guard reads (never in a dry run, never in a round the no-action gate stops, never otherwise):
  first   once, in the next round after one of its own casts answered OK (the round's first or second action); a next
          round that comes later than FIRST_READ_WITHIN_S (the gate stopped the rounds between) reads nothing
  mid     a cast bar of MID_READ_BAR_S (1.5 s) or more: one more read, in the first later round in the bar's second half
          (from its middle to its end); an instant gets no second read. At most two reads a cast.
A failure found ends the reads of that cast; a newer accepted cast replaces it. The call has a short timeout
(EVENTS_TIMEOUT_S); a failed call changes nothing (the waits run on as before), it is logged rate-limited.

Matching: only "cast failed: <spell> (<reason>)" lines count, every other line is skipped. A line counts for the pending
cast when it names the same spell (the executor's spellbook name). Ignored (logged, at most IGNORED_LOG_MAX a read):
  not_pending  another spell (another hand's cast, an older cast of this guard)
  ambiguous    an earlier cast of the same spell by this guard could have sent it too: its cast bar (+ LINE_SLACK_S) was
               still running after the read before (a Heal's end-of-bar failure, or the old bar a new cast cut, comes
               in the next Heal's first read). Taking it for the new cast would free the new bar and let the tree cast
               again, which cuts it: a loop of cut bars. The mid read of the new cast still counts.
  repeat       a second line for the pending cast in the same read
A failure matched cancels THIS cast's waits (the executor's marks here, Executor.cancel_cast; the tree's in its prepare,
shared.undo_failed_cast, from ctx.cast_failed): the tree's global cooldown back to what it was before this cast (a hold a
refusal reported stays), its cast bar, the executor's backstop (cast_ok_t) and the own-cooldown mark set on acceptance
(a failed Desperate Prayer is not locked 10 minutes). The next round may cast again. AURA_BOUNCED: the same, and the
target counts as having it: the trees' own "he has it" bookkeeping (Renew / shield timers, buff landing checks, the
self_buff checks) is left as the acceptance set it, so the guard does not cast it again at once. Any other reason: only the
waits (the trees' bookkeeping stays too, see the README for which of it is then wrong).

Logs (the guard's log): {"cast_failed": spell, "reason", "kind" (bounced / interrupted / other), "key", "after_s",
"read" (first / mid), "cancelled": [...]} once per matched failure (written by the runner after the tree ran);
{"cast_failed": spell, "reason", "ignored": why, "pending", "read"} per ignored line; {"events": "read_error", "error",
"count"} (1st, 10th, every 60th). The minute summary counts the calls: "events": {"calls", "errors", "matched": {key: n},
"ignored", "expired"}."""
import re

EVENTS_TIMEOUT_S = 1.0     # one events call waits at most this long (an action call takes ~70-150 ms)
FIRST_READ_WITHIN_S = 5.0  # the first read only this long after the cast (later the waits are long over)
MID_READ_BAR_S = 1.5       # a cast bar this long or longer gets one more read, in its second half
LINE_SLACK_S = 0.5         # a cast's failure line comes at most this long after its bar ends (an instant: after it)
KEEP_CASTS = 20            # own casts remembered for the ambiguity check (each until a read after its last line)
IGNORED_LOG_MAX = 5        # ignored failure lines logged per read (the rest only counted)

_FAILED = re.compile(r"^\s*cast failed:\s*(?P<spell>[^()]+?)\s*\((?P<reason>.*)\)\s*$", re.IGNORECASE)
_CODE = re.compile(r"SPELL_FAILED_([A-Z_]+)")


def parse(lines):
    """events lines -> [{"spell", "reason"}] of the "cast failed: <spell> (<reason>)" lines, in order."""
    out = []
    for x in lines or ():
        m = _FAILED.match(str(x))
        if m:
            out.append({"spell": m.group("spell").strip(), "reason": m.group("reason").strip()})
    return out


def kind(reason):
    """bounced (AURA_BOUNCED: a more powerful one is on the target) / interrupted / other."""
    r = str(reason).lower()
    if "aura_bounced" in r or "more powerful spell" in r:
        return "bounced"
    if "interrupt" in r:
        return "interrupted"
    return "other"


def reason_key(reason):
    """A short key for the counts: the SPELL_FAILED_ code (aura_bounced), else the reason as one word (out_of_range)."""
    m = _CODE.search(str(reason))
    if m:
        return m.group(1).lower()
    k = re.sub(r"[^a-z0-9]+", "_", str(reason).lower()).strip("_")[:32]
    return k or "unknown"


def _same(a, b):
    return str(a or "").strip().casefold() == str(b or "").strip().casefold()


def _new_stats():
    return {"calls": 0, "errors": 0, "matched": {}, "ignored": 0, "expired": 0}


class CastWatch:
    """The guard's watch over its own accepted casts: when to read events, and which failure is the pending cast's."""

    def __init__(self, log, clock):
        self.log, self.clock = log, clock
        self.pending = None   # {"spell", "id", "t", "bar_s", "reads", "accept"}: the cast whose failure is looked for
        self.casts = []       # own casts the server may still report on: {"spell", "t", "bar_s"}
        self.read_t = None    # when the last events read answered (the next read's lines are those since); None: none
        self.errors = 0       # failed events calls since the guard started (the log is rate-limited by it)
        self.stats = _new_stats()

    # ---- after every executed action -----------------------------------------------------------------------------
    def note(self, result, t, bar_s, accept=None):
        """result: the executor's answer to an action sent at t; bar_s: the cast bar of the spell it cast (0: an
        instant); accept: the executor's record of that acceptance (Executor.last_accept). A cast answered OK becomes
        the pending one; a cast lost in transport (the server may have taken it) only joins the casts that may still
        send a line. A dry run (ok None), a refusal and every other action change nothing."""
        r = result or {}
        if r.get("tool") != "cast":
            return
        if r.get("ok") is True:
            c = {"spell": r.get("spell"), "t": t, "bar_s": float(bar_s or 0.0)}
            self.casts.append(c)
            self.pending = {**c, "id": r.get("spell_id"), "reads": 0, "accept": accept, "cast": c}
        elif r.get("ok") is False and r.get("why") == "transport":
            tried = [x for x in r.get("tried") or [] if x.get("why") == "transport"]
            if tried:
                self.casts.append({"spell": tried[-1].get("spell"), "t": t, "bar_s": float(bar_s or 0.0)})
        del self.casts[:-KEEP_CASTS]

    def drop(self):
        """The guard forgot its memory (death): no more reads for the pending cast."""
        self.pending = None

    # ---- a round the gate let through ----------------------------------------------------------------------------
    def due(self, now):
        """-> "first" / "mid" when a read of the pending cast is due this round, else None (and the pending cast is
        dropped once no read can come any more)."""
        p = self.pending
        if p is None:
            return None
        if p["reads"] == 0:
            if now - p["t"] <= FIRST_READ_WITHIN_S:
                return "first"
            self.pending = None
            self.stats["expired"] += 1
            return None
        end = p["t"] + p["bar_s"]
        if p["reads"] >= 2 or p["bar_s"] < MID_READ_BAR_S or now >= end:
            self.pending = None
            return None
        return "mid" if now >= p["t"] + p["bar_s"] / 2 else None

    def check(self, ex, now):
        """When a read is due: one events call -> the matched failure {"spell", "reason", "kind", "key", "t",
        "after_s", "read", "cancelled"} (the executor's marks already cancelled), else None."""
        which = self.due(now)
        if which is None:
            return None
        p = self.pending
        p["reads"] += 1
        self.stats["calls"] += 1
        got = ex.read_events(EVENTS_TIMEOUT_S)
        if got is None:          # a dry run (never reached: the runner does not ask then)
            return None
        ok, lines = got
        if not ok:
            self.stats["errors"] += 1
            self.errors += 1
            if self.errors in (1, 10) or self.errors % 60 == 0:
                self.log({"events": "read_error", "error": str(lines)[:160], "count": self.errors, "read": which,
                          "pending": p["spell"], "text": "读 events 失败：这次施法的等待照旧"})
            return None
        since, self.read_t = self.read_t, self.clock()
        match, ignored = None, []
        for f in parse(lines):
            if not _same(f["spell"], p["spell"]):
                ignored.append((f, "not_pending"))
            elif match is not None:
                ignored.append((f, "repeat"))
            elif self._other_cast(f["spell"], p, since):
                ignored.append((f, "ambiguous"))
            else:
                match = f
        self.stats["ignored"] += len(ignored)
        for f, why in ignored[:IGNORED_LOG_MAX]:
            self.log({"cast_failed": f["spell"], "reason": f["reason"], "ignored": why, "pending": p["spell"],
                      "read": which})
        self.casts = [c for c in self.casts
                      if c is p["cast"] or c["t"] + c["bar_s"] + LINE_SLACK_S > self.read_t]
        if match is None:
            return None
        self.pending = None   # it failed: nothing more to look for
        key = reason_key(match["reason"])
        self.stats["matched"][key] = self.stats["matched"].get(key, 0) + 1
        cancelled = ex.cancel_cast(p["accept"], now) if p.get("accept") else []
        return {"spell": p["spell"], "reason": match["reason"], "kind": kind(match["reason"]), "key": key,
                "t": p["t"], "after_s": round(self.read_t - p["t"], 2), "read": which, "cancelled": cancelled}

    def _other_cast(self, spell, p, since):
        """An earlier cast of `spell` by this guard whose line could be in this read: its bar (+ LINE_SLACK_S) ran past
        the read before (since; None: no read yet, every one remembered counts)."""
        return any(c is not p["cast"] and _same(c["spell"], spell)
                   and (since is None or c["t"] + c["bar_s"] + LINE_SLACK_S > since) for c in self.casts)

    def take_stats(self):
        """The counts since the last summary (then reset), or None when there were none."""
        s, self.stats = self.stats, _new_stats()
        return s if (s["calls"] or s["matched"] or s["ignored"] or s["expired"]) else None
