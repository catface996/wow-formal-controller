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
call of anyone (at most MAX_LINES lines a call, no timestamps). A second reader would take lines from this one. Only this
guard reads its character's queue; no other module, script or agent may call it, nor cast with this character, while the
guard runs (a line of another hand's cast of the same spell would count as this guard's).

When a guard reads (never in a dry run, never in a round the no-action gate stops, never otherwise):
  drain   the queue holds lines of unknown age: at the guard's start and when a stop of the gate ends (dead / ghost /
          unreadable / flying / transport / paused_legacy / no_position, then a round it lets through; review-events-d
          item 1, Supervisor msg_5cce61623b71) one read in that round, its lines are only cleared (they match nothing,
          the cast of before the stop is no longer watched). Only a stop that lasted more than STOP_DRAIN_MIN_S
          (Supervisor msg_b58c6bbc6e8c item 1: a one-round "unreadable" blip, about 12-56 % of the stops a day, is no
          drain): a shorter one is a late round, its pending cast stays watched under the usual rules below. After a
          failed read, or a drain that came back full (MAX_LINES: more may wait), the next read that is due anyway
          clears instead of matching (no extra call).
  first   once, in the next round after one of its own casts answered OK (the round's first or second action); a next
          round that comes later than FIRST_READ_WITHIN_S (the gate stopped the rounds between) reads nothing
  mid     a cast bar of MID_READ_BAR_S (1.5 s) or more: one more read, in the first later round in the bar's second half
          (from its middle to its end); an instant gets no second read. At most two reads a cast.
A failure found ends the reads of that cast; a newer accepted cast replaces it. The call has a short timeout
(EVENTS_TIMEOUT_S; a timeout keeps the executor's session, Executor.read_events); a failed call changes nothing (the
waits run on as before) and stops the reads for READ_BACKOFF_S, doubled with every failure in a row up to
READ_BACKOFF_MAX_S, back to none after a read that answers (review item 2): a read due meanwhile is skipped (counted).

Matching: only "cast failed: <spell> (<reason>)" lines count, every other line is skipped. A line counts for the pending
cast when it names the same spell (the executor's spellbook name). Ignored (logged, at most IGNORED_LOG_MAX a read):
  not_pending  another spell (another hand's cast, an older cast of this guard)
  ambiguous    an earlier cast of the same spell by this guard could have sent it too: its cast bar (+ LINE_SLACK_S) was
               still running after the read before (a Heal's end-of-bar failure, or the old bar a new cast cut, comes
               in the next Heal's first read). Taking it for the new cast would free the new bar and let the tree cast
               again, which cuts it: a loop of cut bars. The mid read of the new cast still counts.
  start        a read whose read before answered within START_LINES_S of the guard's start (review-events-d-followup
               F1): a guard restarted while its previous process's cast bar ran gets that bar's line (cut by the new
               process's first cast of the same spell, or failed at its end) after the start's drain; taken for the new
               cast it would free the new bar, and the next cast cuts it. The previous process is gone before this one
               starts, so its last line comes by the start + the longest bar (3.5 s) + LINE_SLACK_S.
  repeat       a second line for the pending cast in the same read
A failure matched cancels THIS cast's waits (the executor's marks here, Executor.cancel_cast; the tree's in its prepare,
shared.undo_failed_cast, from ctx.cast_failed): the tree's global cooldown back to what it was before this cast (a hold a
refusal reported stays), its cast bar, the executor's backstop (cast_ok_t) and the own-cooldown mark set on acceptance
(a failed Desperate Prayer is not locked 10 minutes). The next round may cast again. "interrupted" (the bar had begun:
the global cooldown ran from its start, review item 4): only the cast bar and the own-cooldown mark, the global cooldown
(the tree's and the executor's backstop) stays. AURA_BOUNCED: the waits as any failure, and the target counts as having
it: the trees' own "he has it" bookkeeping (Renew / shield timers, buff landing checks, the self_buff checks) is left as
the acceptance set it, so the guard does not cast it again at once. Any other reason: the waits, and the trees take back
what a failed cast of theirs must not leave (shared.failed_cast, Supervisor msg_5cce61623b71 / msg_47c5b9dc2542 /
msg_777e679c135d: the mage's sheep mark, the paladin's stun mark, Forbearance window and Lay on Hands' cooldown record,
the healer's Renew / shield timer and Shadow Word: Pain's dot mark). The same spell failing on the same target the
second time in a row (shared.undo_failed_cast "repeat", Supervisor msg_b58c6bbc6e8c item 2): the healer's own timers
on him end in shared.REPEAT_WAIT_S instead of going (no replay every round of a cast the server keeps failing).

Logs (the guard's log): {"cast_failed": spell, "reason", "kind" (bounced / interrupted / other), "key", "after_s",
"read" (first / mid), "cancelled": [...], "repeat" (true: the second failure in a row), "wait_s" / "waited" (what a
tree made wait instead)} once per matched failure (written by the runner after the tree ran);
{"cast_failed": spell, "reason", "ignored": why, "pending", "read"} per ignored line; {"events": "drained", "why"
(start / stop / read_error / full), "lines", "failures": [{"spell", "key"}]} when a clearing read took any line;
{"events": "read_error", "error", "count", "backoff_s"} per failed call. The minute summary counts the calls:
"events": {"calls" (all, clearing ones too), "errors", "matched": {key: n}, "ignored", "expired", "drains", "skipped"}."""
import re

EVENTS_TIMEOUT_S = 1.0     # one events call waits at most this long (an action call takes ~70-150 ms)
FIRST_READ_WITHIN_S = 5.0  # the first read only this long after the cast (later the waits are long over)
MID_READ_BAR_S = 1.5       # a cast bar this long or longer gets one more read, in its second half
LINE_SLACK_S = 0.5         # a cast's failure line comes at most this long after its bar ends (an instant: after it)
KEEP_CASTS = 20            # own casts remembered for the ambiguity check (each until a read after its last line)
IGNORED_LOG_MAX = 5        # ignored failure lines logged per read (the rest only counted)
MAX_LINES = 30             # the server answers at most this many lines a call (a full answer: more may be waiting)
READ_BACKOFF_S = 30.0      # no read for this long after a failed one (review item 2) ...
READ_BACKOFF_MAX_S = 300.0  # ... doubled with every failure in a row, up to this
STOP_DRAIN_MIN_S = 3.0     # a stop of the gate this long or shorter ends without a drain (Supervisor msg_b58c6bbc6e8c 1)
START_LINES_S = 4.0        # no failure line matched until this long after the start (the longest bar 3.5 s + slack; F1)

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
    return {"calls": 0, "errors": 0, "matched": {}, "ignored": 0, "expired": 0, "drains": 0, "skipped": 0}


class CastWatch:
    """The guard's watch over its own accepted casts: when to read events, and which failure is the pending cast's."""

    def __init__(self, log, clock):
        self.log, self.clock = log, clock
        self.pending = None   # {"spell", "id", "t", "bar_s", "reads", "accept"}: the cast whose failure is looked for
        self.casts = []       # own casts the server may still report on: {"spell", "t", "bar_s"}
        self.read_t = None    # when the last events read answered (the next read's lines are those since); None: none
        self.errors = 0       # failed events calls since the guard started
        self.fails = 0        # failed events calls in a row (the back-off doubles with it; 0 after a read that answers)
        self.backoff_until = None   # no read before this (a failed read); None: reads as due
        self.unclean = "start"      # why the next read only clears the queue (start / stop / read_error / full); None: clean
        self.drain_due = True       # that clearing read comes in the next round the gate lets through, cast or not
        # a read whose read before answered earlier than this may hold the previous process's line (ignored "start")
        self.start_until = clock() + START_LINES_S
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

    def stop_ended(self, lasted_s):
        """A stop of the no-action gate ended (dead / ghost / unreadable / flying / transport / paused_legacy /
        no_position) after lasted_s seconds (from its first stopped round to this round, whatever stops it went
        through): meanwhile someone else may have cast with this character, and the lines of before are of unknown
        age. The cast of before is no longer watched; this round reads once to clear the queue. A stop of
        STOP_DRAIN_MIN_S or less (Supervisor msg_b58c6bbc6e8c item 1: mostly one "unreadable" round) changes nothing:
        a late round, the pending cast keeps its reads (the first one only within FIRST_READ_WITHIN_S of the cast,
        the mid one only in its bar's second half), a drain still due (the start's) stays due. -> True when it
        made a drain due."""
        if lasted_s <= STOP_DRAIN_MIN_S:
            return False
        self.pending = None
        self.unclean, self.drain_due = "stop", True
        return True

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
        drain = self.unclean is not None
        if which is None and not (drain and self.drain_due):
            return None
        p = self.pending if which is not None else None
        if self.backoff_until is not None and now < self.backoff_until:
            if p is not None:     # its read slot goes by unread
                p["reads"] += 1
                self.stats["skipped"] += 1
            return None
        if p is not None:
            p["reads"] += 1
        self.stats["calls"] += 1
        got = ex.read_events(EVENTS_TIMEOUT_S)
        if got is None:          # a dry run (never reached: the runner does not ask then)
            return None
        ok, lines = got
        if not ok:
            self.stats["errors"] += 1
            self.errors += 1
            self.fails += 1
            wait = min(READ_BACKOFF_S * 2 ** (self.fails - 1), READ_BACKOFF_MAX_S)
            self.backoff_until = now + wait
            if self.unclean is None:   # the call may have taken lines, and more come meanwhile
                self.unclean = "read_error"
            self.log({"events": "read_error", "error": str(lines)[:160], "count": self.errors, "backoff_s": wait,
                      "read": "drain" if drain else which, "pending": p["spell"] if p else None,
                      "text": f"读 events 失败（清旧行的读）：{round(wait)} 秒内不再读" if drain
                      else f"读 events 失败：这次施法的等待照旧，{round(wait)} 秒内不再读"})
            return None
        self.fails, self.backoff_until = 0, None
        since, self.read_t = self.read_t, self.clock()
        if drain:
            self._drained(lines, p)
            self._trim(p)
            return None
        match, ignored = None, []
        for f in parse(lines):
            if not _same(f["spell"], p["spell"]):
                ignored.append((f, "not_pending"))
            elif match is not None:
                ignored.append((f, "repeat"))
            elif since is None or since < self.start_until:   # may be the previous process's (F1)
                ignored.append((f, "start"))
            elif self._other_cast(f["spell"], p, since):
                ignored.append((f, "ambiguous"))
            else:
                match = f
        self.stats["ignored"] += len(ignored)
        for f, why in ignored[:IGNORED_LOG_MAX]:
            self.log({"cast_failed": f["spell"], "reason": f["reason"], "ignored": why, "pending": p["spell"],
                      "read": which})
        self._trim(p)
        if match is None:
            return None
        self.pending = None   # it failed: nothing more to look for
        key = reason_key(match["reason"])
        k = kind(match["reason"])
        self.stats["matched"][key] = self.stats["matched"].get(key, 0) + 1
        cancelled = ex.cancel_cast(p["accept"], now, keep_gcd=k == "interrupted") if p.get("accept") else []
        return {"spell": p["spell"], "reason": match["reason"], "kind": k, "key": key,
                "t": p["t"], "after_s": round(self.read_t - p["t"], 2), "read": which, "cancelled": cancelled}

    def _trim(self, p):
        """After a read: the casts whose lines can no longer come (bar + LINE_SLACK_S over before it answered) go."""
        self.casts = [c for c in self.casts
                      if (p is not None and c is p["cast"]) or c["t"] + c["bar_s"] + LINE_SLACK_S > self.read_t]

    def _drained(self, lines, p):
        """A clearing read: its lines match nothing (logged when there were any). A full answer: the next read that is
        due anyway clears too."""
        why = self.unclean
        self.stats["drains"] += 1
        self.drain_due = False
        self.unclean = "full" if len(lines) >= MAX_LINES else None
        if lines:
            failed = parse(lines)
            self.log({"events": "drained", "why": why, "lines": len(lines),
                      "failures": [{"spell": f["spell"], "key": reason_key(f["reason"])}
                                   for f in failed[:IGNORED_LOG_MAX]],
                      **({"failures_n": len(failed)} if len(failed) > IGNORED_LOG_MAX else {}),
                      **({"pending": p["spell"]} if p is not None else {})})

    def _other_cast(self, spell, p, since):
        """An earlier cast of `spell` by this guard whose line could be in this read: its bar (+ LINE_SLACK_S) ran past
        the read before (since; None: no read yet, every one remembered counts)."""
        return any(c is not p["cast"] and _same(c["spell"], spell)
                   and (since is None or c["t"] + c["bar_s"] + LINE_SLACK_S > since) for c in self.casts)

    def take_stats(self):
        """The counts since the last summary (then reset), or None when there were none."""
        s, self.stats = self.stats, _new_stats()
        return s if (s["calls"] or s["matched"] or s["ignored"] or s["expired"] or s["skipped"]) else None
