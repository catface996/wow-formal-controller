"""Fastest route over the World graph plus the request's own places (start, end, hearthstone home).

Walking edges are made on the fly between any two places on one map; walk_cost(a, b) prices them
(-> (seconds, yd, basis) or None when the walk is known to be impossible). A walk longer than max_walk_yd in a
straight line is left out (None = no limit): on a whole continent most long straight lines cross water or mountains."""
import heapq
from dataclasses import dataclass, field

from .world import Edge, dist, flat

SAME_SPOT_YD = 1.0   # a walk shorter than this is no step at all (dropped from the answer)


@dataclass
class Segment:
    kind: str           # walk / fly / boat / link / hearth
    a: object           # Place
    b: object           # Place
    seconds: float
    yd: float = 0.0
    copper: int = 0
    basis: str = ""     # walk: estimate / verified / connected
    info: dict = field(default_factory=dict)
    check: dict = None  # walk: the path_plan verdict (see verify.check_walk)


def plan(world, start, end, walk_cost, max_walk_yd=None, home=None, hearth_s=30.0):
    """-> [Segment] from start to end, or None when no route exists in the graph."""
    extra = {start.key: start, end.key: end}
    if home is not None:
        extra[home.key] = home

    def place(key):
        return extra.get(key) or world.places[key]

    def walk_targets(u):
        keys = list(world.by_map.get(u.map_id, ()))
        if end.map_id == u.map_id:
            keys.append(end.key)
        if home is not None and home.map_id == u.map_id and u.key != start.key:
            keys.append(home.key)
        return [k for k in keys if k != u.key and k != start.key]

    def neighbours(u):
        for k in walk_targets(u):
            v = place(k)
            if max_walk_yd is not None and flat(u.pos, v.pos) > max_walk_yd:
                continue
            c = walk_cost(u, v)
            if c is not None:
                secs, yd, basis = c
                yield Segment("walk", u, v, secs, yd=yd, basis=basis)
        for e in world.out.get(u.key, ()):
            yield Segment(e.kind, u, place(e.b), e.seconds, yd=e.yd, copper=e.copper, info=dict(e.info))
        if home is not None and u.key == start.key:
            yield Segment("hearth", u, home, hearth_s, info={"item": "Hearthstone"})

    best = {start.key: 0.0}
    back = {}
    heap = [(0.0, 0, start.key)]
    tick = 1
    while heap:
        cost, _, k = heapq.heappop(heap)
        if k == end.key:
            break
        if cost > best.get(k, float("inf")):
            continue
        for seg in neighbours(place(k)):
            c = cost + seg.seconds
            if c < best.get(seg.b.key, float("inf")) - 1e-9:
                best[seg.b.key] = c
                back[seg.b.key] = seg
                heapq.heappush(heap, (c, tick, seg.b.key))
                tick += 1
    if end.key not in back and start.key != end.key:
        return None
    out = []
    k = end.key
    while k != start.key:
        seg = back[k]
        if not (seg.kind == "walk" and dist(seg.a.pos, seg.b.pos) < SAME_SPOT_YD):  # e.g. to node:X from X itself
            out.append(seg)
        k = seg.a.key
    return out[::-1]


__all__ = ["Edge", "Segment", "plan"]
