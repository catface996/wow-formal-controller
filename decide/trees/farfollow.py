"""The paladin's and the rogue's walk back to the main out of combat (wow commander 2026-12-13 msg_89a4076ab030,
option c, default on: "圣骑士和盗贼脱战，离主力超过 40 码，而且 loot+ 没有待拾的尸体时，就 follow 主力（40 码内照旧，
不影响 loot+）"; that night three stragglers caused trouble).

v1 has no out-of-combat follow for Owenlight / Owenblade (loot+ walks them to corpses; longmove follows them on a long
move). Now, after the travel hold and before their B_out_of_combat HOLD:
  - start: out of the fight, the party's main (module 2's, also one beyond context.AREA_YD) is someone else on this map,
    not on a flight path / transport, more than FAR_YD away and at most MAX_YD (farther: the operator's business), not
    in the water (breath.main_wet), this character not stuck under water, and loot+ has nothing waiting (pending);
  - then a walk to where the main stands (shared.go, re-sent every shared.FOLLOW_MOVE_S, at once when the main moved
    more than shared.MOVE_SAME_YD), until it is within STOP_YD (memory["far_follow"] ends; a lingering server follow
    would move it under loot+'s Y3 "moved by someone else" sign, a guard move every 1.5 s is GUARD_MOVES for loot+);
  - it ends too as soon as a fight starts, loot+ has something waiting, the main changes or is gone, or the switch
    goes off. Within FAR_YD and without a walk going: HOLD as before (the tree's own next rule).
loot+ has something waiting (pending) when its corpse request (data/lootplus/corpse_request.json, written by loot+ for a
live run: until in the future, at most REQUEST_MAX_S after the file's mtime, as collector/runner.py reads it) holds,
or the collector's record (data/snapshot.json) has its corpse window open (loot_window.until in the future) with a
corpse someone can still loot (its "can" not empty). A file that exists but cannot be read counts as waiting this
round (the next one reads again); a missing file says nothing waits. The files are read only when the walk would go.
Switch: decide/config.json "<member>": {"far_follow": false} turns it off (re-read without a restart); missing = on.
Log node: <member>/far_follow/walk, a move "far follow: walk to Owentank 52 yd", or HOLD while that walk goes on (no
re-send due) or could not be sent (shared.go: stuck); nothing below it runs meanwhile (the paladin's buffs wait)."""
import json
import os
from pathlib import Path

from collector import snapshot
from decide.tree import HOLD, Group, Rule
from . import breath
from . import shared as S

FAR_YD = 40.0          # the commander's 40 yd: farther than this from the main -> walk to him
STOP_YD = 8.0          # ... until this close (then HOLD as before; within FAR_YD no new walk starts)
MAX_YD = 400.0         # farther than this (as the retreat's FAR_YD): not walked, the operator's business
REQUEST_MAX_S = 120.0  # collector/runner.py: a corpse request holds until its file's mtime + this at most
REQUEST_PATH = snapshot.ROOT / "data" / "lootplus" / "corpse_request.json"
SNAPSHOT_PATH = snapshot.SNAPSHOT


def on(c):
    return c.setting("far_follow", True) is not False


def _read(path):
    """-> (data, mtime) / (None, None) for a missing file; raises for one that cannot be read."""
    p = Path(path)
    try:
        mtime = os.stat(p).st_mtime
    except FileNotFoundError:
        return None, None
    return json.loads(p.read_text(encoding="utf-8")), mtime


def pending(c):
    """Why loot+ has something waiting, or None (module docstring). Once a pass (flags["loot_pending"])."""
    if "loot_pending" in c.flags:
        return c.flags["loot_pending"]
    why = None
    try:
        req, mtime = _read(REQUEST_PATH)
        if isinstance(req, dict) and isinstance(req.get("until"), (int, float)) \
                and min(req["until"], mtime + REQUEST_MAX_S) > c.now:
            why = f"loot+ run {req.get('run')} ({req.get('why')})"
        if why is None:
            rec, _ = _read(SNAPSHOT_PATH)
            lw = (rec or {}).get("loot_window") if isinstance(rec, dict) else None
            if isinstance(lw, dict) and isinstance(lw.get("until"), (int, float)) and lw["until"] > c.now:
                n = sum(1 for x in rec.get("corpses") or () if isinstance(x, dict) and x.get("can"))
                if n:
                    why = f"{n} corpse(s) to loot"
    except (OSError, ValueError) as e:
        why = f"loot state unreadable ({type(e).__name__})"
    c.flags["loot_pending"] = why
    return why


def party_main(c):
    """The party's main (module 2), also beyond context.AREA_YD: {"name", "id", "pos"} when it is someone else on this
    map, alive, not flying / on a transport, with a position; else None."""
    m = c.info.get("main") or {}
    name = m.get("name")
    if not name or name == c.name:
        return None
    i = ((c.info.get("indicators") or {}).get("members") or {}).get(name) or {}
    me = c.my
    pos = i.get("pos") or m.get("pos")
    if not pos or not me.get("pos") or i.get("flying") or i.get("transport") or i.get("state", "alive") != "alive":
        return None
    if not S.same_map(i.get("map"), me.get("map")):
        return None
    return {"name": name, "id": m.get("id") or i.get("id"), "pos": pos}


def _end(c, why):
    c.memory.pop("far_follow", None)
    c.flags["far_follow_end"] = why


def want(c):
    """The rule's condition: a walk to the main goes on or starts (module docstring). Keeps memory["far_follow"] =
    {"id", "t"} while it goes; flags["far_main"], flags["far_d"] for the action."""
    m = c.memory
    f = m.get("far_follow")
    if not on(c) or c.flags.get("fight"):
        if f:
            _end(c, "fight" if c.flags.get("fight") else "switch off")
        return False
    main = party_main(c)
    if not main or (f and f["id"] != main["id"]):
        if f:
            _end(c, "no main" if not main else "another main")
        return False
    d = S.dist(c.my["pos"], main["pos"])
    if d > MAX_YD or (f and d <= STOP_YD) or (not f and d <= FAR_YD):
        if f:
            _end(c, "arrived" if d <= STOP_YD else "too far")
        return False
    if breath.stuck(c) or breath.main_wet(c, main["name"]):
        if f:
            _end(c, "water")
        return False
    why = pending(c)
    if why:
        if f:
            _end(c, why)
        return False
    if not f:
        m["far_follow"] = {"id": main["id"], "t": c.now}
    c.flags["far_main"], c.flags["far_d"] = main, d
    return True


def walk(c):
    main, d = c.flags["far_main"], c.flags["far_d"]
    return S.go(c, main["pos"], f"far follow: walk to {main['name']} {d:.0f} yd", S.FOLLOW_MOVE_S)


GROUP = Group("far_follow",
              Rule("walk", lambda c: True, lambda c: walk(c) or HOLD),
              when=want)
