"""Position queue: one per character. It knows nothing about the collector or its poll period. It only:
  - records a coordinate it is given (add), unless it repeats the most recent one (is_repeat);
  - gives the n-th most recent coordinate (nth);
  - given a current coordinate and a number of yards, picks the queue coordinate to go to (back).

Points are {"t": time given, "pos": [x, y, z], "map": map id or None}, oldest first, at most max_points.

    from common import trail
    q = trail.of(info)                  # info = the parsed data/guards/<name>.json
    q.nth(1)                            # the most recent coordinate
    q.back(here, 30)                    # a coordinate of the way in, at least 30 yd from here
"""
import math
from collections import deque

SAME_YD = 2.0       # a coordinate within this many yards of the most recent one is a repeat (0: identical only)
MAX_POINTS = 100
JUMP_YD = 60.0      # two neighbouring points farther apart than this are not one path (teleport, hearthstone)


def xyz(pos):
    if isinstance(pos, dict):
        pos = [pos.get("x"), pos.get("y"), pos.get("z")]
    if not isinstance(pos, (list, tuple)) or len(pos) < 2 or pos[0] is None or pos[1] is None:
        return None
    return [pos[0], pos[1], pos[2] if len(pos) > 2 else None]


def dist(a, b):
    dz = a[2] - b[2] if a[2] is not None and b[2] is not None else 0.0
    return math.hypot(a[0] - b[0], a[1] - b[1], dz)


def _other_map(a, b):
    return a is not None and b is not None and a != b


class Trail:
    def __init__(self, same_yd=SAME_YD, max_points=MAX_POINTS, jump_yd=JUMP_YD, points=()):
        self.same_yd, self.jump_yd = float(same_yd), float(jump_yd)
        self.points = deque((dict(p) for p in points), maxlen=int(max_points))

    def __len__(self):
        return len(self.points)

    def is_repeat(self, pos, map_=None):
        """True when pos is within same_yd of the most recent coordinate (on the same map)."""
        p = xyz(pos)
        if p is None or not self.points:
            return False
        last = self.points[-1]
        return not _other_map(map_, last.get("map")) and dist(last["pos"], p) <= self.same_yd

    def add(self, pos, t=None, map_=None):
        """Record a coordinate unless it repeats the most recent one. -> True when it was recorded."""
        p = xyz(pos)
        if p is None or self.is_repeat(p, map_):
            return False
        self.points.append({"t": t, "pos": p, "map": map_})
        return True

    def nth(self, n=1):
        """The n-th most recent coordinate (1 = the most recent), or None when the queue is shorter."""
        if not isinstance(n, int) or n < 1 or n > len(self.points):
            return None
        return dict(self.points[-n])

    def back(self, pos, yd, map_=None):
        """The queue coordinate to go to for standing `yd` yards (straight line) from `pos` on the way in.

        From the most recent coordinate to older ones, the first one at least `yd` from pos. The scan stops at a
        break in the path (two neighbouring points more than jump_yd apart, or on different maps) and needs pos
        within jump_yd of the most recent coordinate. When no coordinate is far enough: the farthest one, with
        enough False.
        -> {"t", "pos", "map", "n" (1 = most recent), "distance_yd", "enough"}, or None (empty queue, yd <= 0,
        or pos not on this queue's path)."""
        here = xyz(pos)
        if here is None or not self.points or yd <= 0:
            return None
        newest = self.points[-1]
        if _other_map(map_, newest.get("map")) or dist(here, newest["pos"]) > self.jump_yd:
            return None
        best, prev = None, None
        for n, p in enumerate(reversed(self.points), start=1):
            if prev is not None and (dist(prev["pos"], p["pos"]) > self.jump_yd or _other_map(prev.get("map"), p.get("map"))):
                break
            d = dist(here, p["pos"])
            hit = {**p, "n": n, "distance_yd": round(d, 1), "enough": d >= yd}
            if hit["enough"]:
                return hit
            if best is None or d > best["distance_yd"]:
                best = hit
            prev = p
        return best

    def resize(self, max_points):
        if int(max_points) != self.points.maxlen:
            self.points = deque(self.points, maxlen=int(max_points))

    def to_json(self):
        return {"points": [dict(p) for p in self.points]}


def of(info):
    """This guard's own queue from its parsed data/guards/<name>.json, with the settings it was recorded with."""
    s = (info or {}).get("trail_settings") or {}
    pts = ((info or {}).get("trail") or {}).get("points") or []
    return Trail(s.get("same_yd", SAME_YD), s.get("max_points", MAX_POINTS), s.get("jump_yd", JUMP_YD), pts)
