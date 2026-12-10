"""Stage 3b: a member whose own map flips back and forth (Supervisor msg_1a21e54db47f D).

Live 2026-12-09 16:28-16:32 UTC: Owenfrost's own reported position jumped between map 90 (-329.1, -3.2, -152.9,
inside Gnomeregan) and map 0 (-5162.57, 927.841, 257.177, its exit, where the four others stood), as if a teleport
had not finished. The Supervisor: when a member's own map changes back and forth >= 2 times within 60 s, one log
line and the console text "位置在两地来回跳，像传送没走完，建议炉石（刚进出副本可忽略）"; it does NOT stop actions.

Why here (module 2) and not in the guards or the collector: this one process sees every member's map in every
collector round (stage 1's indicators, the same map the guards judge "away" by), also in rounds a guard's no-action
gate skips (the repro had 15 s unreadable in the middle); it already keeps per-member state across rounds (the
queues per map of stage 3, which such a flip switches back and forth); it decides nothing, so the alert cannot stop
an action; and the collector stays a reader.

The rule: a member's map changes (one reading with a map to the next one with another; a reading without a map, or
a member not read, changes nothing) are kept for WINDOW_S. A flip episode begins when the last WINDOW_S hold at least
CHANGES of them and one of them goes back to a map an earlier one in the window left, at most STAY_MAX_S after it
left it (A -> B -> A with B held at most 5 s: back and forth; A -> B -> C, an instance's exit and a hearthstone, is no
flip). The stay counts from the change that left the map (its last one in the window) to the change back to it, as
the readings saw them; on a chain A -> B -> C -> A it is the time on B and C together. Supervisor msg_69aed679c9ad
(review-small1-20261210 issue 2, choice a): a real exit and re-entry within 60 s (a reset, a wrong portal) mostly
stays longer than that on the other map (the walk back to the portal), and "建议炉石" would waste a hearthstone (1 h
cooldown); the live flips stayed one round on map 0, once two rounds (0.83 s apart in the log). A portal itself
shows no loading screen (review-small1-followup-20261210 issue 1: the collector logs "loading" only at logins, 2-4 s),
so stepping into an instance and straight back out within 5 s still alerts: hence the text's "刚进出副本可忽略"
(Supervisor msg_41b8035e4b9a, choice b).
One {"map_flip": member, ...} line at its start; the episode is over once WINDOW_S pass without a change (then a new
one can begin). No game calls, no files."""

WINDOW_S = 60.0
CHANGES = 2
STAY_MAX_S = 5.0   # the other map held at most this long: a flip (Supervisor msg_69aed679c9ad a)
TEXT = "位置在两地来回跳，像传送没走完，建议炉石（刚进出副本可忽略）"


class MapFlips:
    def __init__(self):
        self.last = {}      # member -> its last map read (not None)
        self.changes = {}   # member -> [(ts, from map, to map)] of the last WINDOW_S
        self.on = set()     # members in a flip episode (its line logged)

    def step(self, ind, ts):
        """Stage 1's indicators of one record -> the map_flip lines of this round (one per member whose episode
        begins now)."""
        lines = []
        for name, i in (ind.get("members") or {}).items():
            mp = i.get("map") if isinstance(i, dict) else None
            ch = [c for c in self.changes.get(name, []) if ts - c[0] <= WINDOW_S]
            if mp is not None:
                was = self.last.get(name)
                if was is not None and mp != was:
                    ch.append((ts, was, mp))
                self.last[name] = mp
            self.changes[name] = ch
            if not ch:
                self.on.discard(name)       # WINDOW_S without a change: the episode is over
                continue
            if name in self.on or len(ch) < CHANGES:
                continue
            left = {}       # map -> when the window's changes last left it
            back = False
            for t, frm, to in ch:
                back = back or (to in left and t - left[to] <= STAY_MAX_S)
                left[frm] = t
            if not back:
                continue
            self.on.add(name)
            maps = []
            for _t, frm, to in ch:
                maps += [m for m in (frm, to) if m not in maps]
            lines.append({"map_flip": name, "text": TEXT, "maps": maps, "changes": len(ch),
                          "within_s": round(ts - ch[0][0], 1), "window_s": WINDOW_S, "map": mp,
                          "pos": [round(v, 1) for v in (i.get("pos") or []) if v is not None]})
        return lines
