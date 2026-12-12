"""Position queue: one per character and map (MapTrails). It knows nothing about the collector or its poll period. A
Trail only:
  - records a coordinate it is given (add), unless it repeats the most recent one (is_repeat);
  - gives the n-th most recent coordinate (nth);
  - given a current coordinate and a number of yards, picks the queue coordinate to go to (back).

Points are {"t": time given, "pos": [x, y, z], "map": map id or None, "swim": true (only when it was swimming
there)}, oldest first, at most max_points.

User 2026-12-06 ("每次加入队列新的坐标的时候，要计算下，是否超过10 ... 不仅要考虑平面，还要考虑垂直，可能平面没变，但是垂直
发生变化了，最多保留100个点位 ... 每个地图一个点位队列也是可以的，这样可以保证跨地图的时候，点位也是连续的"; agreed: a height
change of its own counts, one queue per map): a new coordinate is recorded when it is more than SAME_YD (10 yd, x y z
together) from the most recent point, or more than CLIMB_YD (5 yd) above or below it (a floor of the Deadmines is
~6 yd over the next: the walk up a ramp gets a point on each floor). Measured 2026-12-06 on the old 2 yd setting:
100 points covered ~630 yd, gaps 5.6 yd median (a run read once a second); at 10 yd the same walk kept ~45 points.

Only the way forward is kept (user 2026-12-06: "往返跑的不能计入，比如a到b，再到a，有折返的不要记录，当如如果平面有折返，
但是高度有变化，说明在爬升，是可以的。本质上，就是要记录前进的过程，排除掉折返的线路"): a new coordinate within RETURN_YD on
the flat (and CLIMB_YD in height) of an older point of the queue means the walk came back there; the points after that
one are dropped (the out-and-back) and the new coordinate is not added, so the queue goes on from the point it came
back to. The oldest such point counts (the whole loop goes). Back on the flat but higher or lower (a ramp that turns,
a spiral stair) is no return: it is recorded. last_cut says what was dropped (module 2 logs it).

    from common import trail
    q = trail.of(info)                  # info = the parsed data/guards/<name>.json: its queue on the map it is on
    q.nth(1)                            # the most recent coordinate
    q.back(here, 30)                    # a coordinate of the way in, at least 30 yd from here
"""
import math
from collections import deque

SAME_YD = 10.0      # a coordinate within this many yards (3D) of the most recent one is a repeat (0: identical only)
CLIMB_YD = 5.0      # ... unless it is more than this above or below it (a new floor)
RETURN_YD = 5.0     # back within this on the flat (and CLIMB_YD in height) of an older point: an out-and-back (0: off)
MAX_POINTS = 100    # per map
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


def _dz(a, b):
    return abs(a[2] - b[2]) if a[2] is not None and b[2] is not None else 0.0


class Trail:
    def __init__(self, same_yd=SAME_YD, max_points=MAX_POINTS, jump_yd=JUMP_YD, points=(), climb_yd=CLIMB_YD,
                 return_yd=RETURN_YD):
        self.same_yd, self.jump_yd, self.climb_yd = float(same_yd), float(jump_yd), float(climb_yd)
        self.return_yd = float(return_yd)
        self.points = deque((dict(p) for p in points), maxlen=int(max_points))
        self.last_cut = None   # the last out-and-back dropped: {"dropped", "back_to", "t"}

    def __len__(self):
        return len(self.points)

    def is_repeat(self, pos, map_=None):
        """True when pos is within same_yd (3D) of the most recent coordinate, on the same map, and not more than
        climb_yd above or below it."""
        p = xyz(pos)
        if p is None or not self.points:
            return False
        last = self.points[-1]
        return not _other_map(map_, last.get("map")) and dist(last["pos"], p) <= self.same_yd \
            and _dz(last["pos"], p) <= self.climb_yd

    def returns_to(self, pos, map_=None):
        """The index of the oldest point (not the most recent) that pos comes back to: within return_yd on the flat and
        climb_yd in height, on the same map; None when it comes back to none (or return_yd is 0)."""
        if self.return_yd <= 0 or len(self.points) < 2:
            return None
        for i, q in enumerate(self.points):
            if i == len(self.points) - 1:
                break
            if not _other_map(map_, q.get("map")) and math.hypot(q["pos"][0] - pos[0], q["pos"][1] - pos[1]) \
                    <= self.return_yd and _dz(q["pos"], pos) <= self.climb_yd:
                return i
        return None

    def add(self, pos, t=None, map_=None, swim=False):
        """Record a coordinate unless it repeats the most recent one, or it comes back to an older point (then the
        points after that one are dropped, last_cut). swim: it was swimming there (the retreat skips such points).
        -> True when it was recorded."""
        p = xyz(pos)
        if p is None:
            return False
        # the return first: back near A, a reading can still be within same_yd of B (A-B ~10 yd apart)
        back = self.returns_to(p, map_)
        if back is not None:
            dropped = len(self.points) - 1 - back
            for _ in range(dropped):
                self.points.pop()
            self.last_cut = {"dropped": dropped, "back_to": list(self.points[-1]["pos"]), "t": t}
            return False
        if self.is_repeat(p, map_):
            return False
        self.points.append({"t": t, "pos": p, "map": map_, **({"swim": True} if swim else {})})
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


class MapTrails:
    """One character's queues, one Trail per map (user 2026-12-06: "每个地图一个点位队列也是可以的，这样可以保证跨地图
    的时候，点位也是连续的"): out of a dungeon and back on the continent, the continent's queue goes on from the
    dungeon's door where it ended; inside, the dungeon's own queue. A coordinate whose map is not known goes to the
    map of the last one."""

    def __init__(self, same_yd=SAME_YD, max_points=MAX_POINTS, jump_yd=JUMP_YD, climb_yd=CLIMB_YD, return_yd=RETURN_YD):
        self.same_yd, self.max_points, self.jump_yd, self.climb_yd = same_yd, max_points, jump_yd, climb_yd
        self.return_yd = return_yd
        self.queues = {}     # map id -> Trail
        self.map = None      # the map of the most recent coordinate given

    def settings(self, same_yd, max_points, jump_yd, climb_yd, return_yd=RETURN_YD):
        """A config change applies to every queue."""
        self.same_yd, self.max_points, self.jump_yd, self.climb_yd = same_yd, max_points, jump_yd, climb_yd
        self.return_yd = return_yd
        for q in self.queues.values():
            q.same_yd, q.jump_yd, q.climb_yd, q.return_yd = float(same_yd), float(jump_yd), float(climb_yd), \
                float(return_yd)
            q.resize(max_points)

    def queue(self, map_=None):
        """The queue of this map (the map of the last coordinate when None), made when it is new."""
        key = self.map if map_ is None else map_
        q = self.queues.get(key)
        if q is None:
            q = self.queues[key] = Trail(self.same_yd, self.max_points, self.jump_yd, climb_yd=self.climb_yd,
                                         return_yd=self.return_yd)
        return q

    def add(self, pos, t=None, map_=None, swim=False):
        if map_ is not None:
            self.map = map_
        return self.queue(self.map).add(pos, t, self.map, swim)

    def take_cut(self):
        """The out-and-back the last add dropped on the current map ({"dropped", "back_to", "t", "map"}), once."""
        q = self.queue()
        cut, q.last_cut = q.last_cut, None
        return {**cut, "map": self.map} if cut else None

    def __len__(self):
        return len(self.queue())

    def to_json(self):
        """The queue of the map it is on (what its guard file carries)."""
        return self.queue().to_json()


def of(info):
    """This guard's own queue from its parsed data/guards/<name>.json (the map it is on), with the settings it was
    recorded with."""
    s = (info or {}).get("trail_settings") or {}
    pts = ((info or {}).get("trail") or {}).get("points") or []
    return Trail(s.get("same_yd", SAME_YD), s.get("max_points", MAX_POINTS), s.get("jump_yd", JUMP_YD), pts,
                 climb_yd=s.get("climb_yd", CLIMB_YD), return_yd=s.get("return_yd", RETURN_YD))
