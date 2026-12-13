"""The no-action gate: every case in which a guard does nothing this round, judged first and in one place.

User 2026-12-06: "应该是先根据数据判断是否不需要动作，不需要动作的情况少，而且容易判断，封装到一个方法中或者责任链中，容易维护";
"不需要做动作的判断，是熔断逻辑，只要有一种情况满足，就不需要再判断其他不需要做动作的场景了，比如死亡，就不需要再判断是否在飞行".

A chain of responsibility: CHAIN lists the checks in order. Each looks at the guard and this round's data and either
stops the round (a Stop) or passes it on (None). The first Stop wins and nothing after it is asked (a short circuit:
a dead character is never asked whether it flies). Only when every check passes does the decision tree run.

  1 stale          the guard file, or the collector round it was made from (source.ts, when the collector sent its
                   reads), is older than collector.snapshot.is_stale allows: the round is skipped, no decision record
  2 paused_legacy  an old teamfight script runs (a pid file or the team lock of collector/config.json exclusive_with
                   has a live holder): the old scripts never run beside the new guards (user rule)
  3 dead / ghost   the character is dead or a ghost (user 2026-12-03: only watch): the tree's memory is forgotten
  4 unreadable     its read failed this round (timeout, loading): memory kept, forgotten after UNREADABLE_FORGET_S
  5 flying         on a flight path (status, or the server refused the last action for one less than
                   FLYING_PROBE_S ago; user 2026-12-04 "在飞行模式，就不要做决策了")
  6 transport      aboard a ship, zeppelin, tram or elevator (user 2026-12-04 "坐船，坐电梯等都不需要决策"); its note: its own
                   breath bar draining there, one {"breath": "aboard"} line an episode (small-3 item 3)
  7 no_position    its own position is unknown this round (was each tree's A_no_pos node)

A Stop says what happens to the tree's memory: "now" (forgotten at once), "after" (forgotten once the same stop has
lasted UNREADABLE_FORGET_S), "keep" (never). decide/runner.py carries it out and logs {"observe": why} once when the
stop begins and {"observe": "end"} when the rounds go on again (no line for a stale round). A Stop may carry a note:
one log line the runner writes once an episode while that stop lasts (it never changes what is done: nothing); the
transport check's note is its own breath bar draining aboard (small-3 item 3, Supervisor msg_e1fbdb931e51 /
msg_62793c5505ad: 2026-12-10 02:09:31-02:12:03 all five guards were in this stop while Owenlight and Owenblade rode
under the ship's deck, their breath draining, and nothing said so).

To add a case: write a check (guard, info, now) -> Stop or None and put it into CHAIN where it belongs."""
from collections import namedtuple

from collector import snapshot

from .trees import breath

UNREADABLE_FORGET_S = 6.0      # unreadable this long without a break: forgotten as after a death
FLYING_PROBE_S = 5.0           # a refusal that names the flight path counts as flying this long (the flag can lag)

# why: the stop's name; memory: now / after / keep; extra: log fields of its line; note: None or one log line for the
# runner to write once an episode of this stop (Guard.gate_note), never an action
Stop = namedtuple("Stop", "why memory extra note", defaults=(None,))


def _me(info, guard):
    return (info.get("indicators") or {}).get("members", {}).get(guard.name) or {}


def source_stale(info, now):
    """The collector round behind a guard file is too old (or its time is missing / in the future)."""
    src = info.get("source") or {}
    return snapshot.is_stale({"ts": src.get("ts"), "poll_s": src.get("poll_s") or info.get("poll_s")}, now)


def stale(guard, info, now):
    if snapshot.is_stale(info, now) or source_stale(info, now):
        return Stop("stale", "keep", {})
    return None


def paused_legacy(guard, info, now):
    legacy = guard.legacy_running(now)
    if legacy:
        return Stop("paused_legacy", "keep", {"why": "旧 teamfight 脚本在运行：只观察，不发任何动作", "legacy": legacy})
    return None


def dead(guard, info, now):
    state = _me(info, guard).get("state")
    if state in ("dead", "ghost"):
        return Stop(state, "now", {})
    return None


def unreadable(guard, info, now):
    if _me(info, guard).get("state", "unreadable") != "alive":
        return Stop("unreadable", "after", {})
    return None


def flying(guard, info, now):
    if _me(info, guard).get("flying"):
        return Stop("flying", "keep", {})
    last = guard.last or {}
    err = str(((last.get("result") or {}).get("error")) or "")
    if "flight path" in err and now - (last.get("t") or 0.0) < FLYING_PROBE_S:
        return Stop("flying", "keep", {})
    return None


def transport(guard, info, now):
    """Aboard: the stop, as always (no decision on a ship / tram / elevator) -- unless its own breath bar drains (a
    fresh status): then the round goes on to the tree and only its A_breath may act (runner.Guard.step:
    guard.aboard_drain), which leaves the transport and surfaces (wow commander 2026-12-13 msg_368187ba1c48 /
    msg_617efcead327: 08:19:11-08:20:21 Owenfrost left the ship at Menethil into the water at z -12.6, the flag went on
    again at 08:19:24, this stop held every round and the bar ran out)."""
    guard.aboard_drain = None
    if _me(info, guard).get("transport"):
        try:
            note = aboard_breath(guard, info, now)
        except Exception as e:  # noqa: BLE001  a note never changes the stop
            note = {"breath": "log_error", "event": "aboard", "error": f"{type(e).__name__}: {str(e)[:160]}"}
        if note and note.get("breath") == "aboard":
            guard.aboard_drain = note
            return None
        return Stop("transport", "keep", {}, note)
    return None


def aboard_breath(guard, info, now):
    """The transport stop's note (small-3 item 3): its own breath bar draining (decide/trees/breath.py bar: a status at
    most breath.STALE_S old, the seconds left counted down by its age) -> {"breath": "aboard", ...}, else None. The
    stop stays: aboard, no move (move_to is refused while it sails); the line only says so, once an episode."""
    col = ((info.get("collected") or {}).get("members") or {}).get(guard.name) or {}
    r = breath.bar(col, info, now)
    if not r or not r.get("draining"):                 # no bar, recovering, or a status too old ({"stale": True})
        return None
    pos = _me(info, guard).get("pos")
    return {"breath": "aboard", "gate": "transport", "level": breath.LEVEL[breath.stage_of(r["left_s"])][1],
            "stage": breath.stage_of(r["left_s"]), "left_s": r["left_s"], "max_s": r["max_s"], "age_s": r["age_s"],
            "swimming": r["swimming"], "at": [round(float(v), 1) for v in pos[:3]] if pos else None}


def no_position(guard, info, now):
    if not _me(info, guard).get("pos"):
        return Stop("no_position", "keep", {})
    return None


CHAIN = (stale, paused_legacy, dead, unreadable, flying, transport, no_position)


def first_stop(guard, info, now, chain=CHAIN):
    """The first check of the chain that stops this round, or None: then the decision tree runs."""
    for check in chain:
        stop = check(guard, info, now)
        if stop is not None:
            return stop
    return None
