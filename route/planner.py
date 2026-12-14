"""Fastest route over the World graph plus the request's own places (start, end, hearthstone home).

Walking edges are made on the fly between any two places on one map; walk_cost(a, b) prices them
(-> (seconds, yd, basis) or None when the walk is known to be impossible). A walk longer than max_walk_yd in a
straight line is left out (None = no limit): on a whole continent most long straight lines cross water or mountains.
Chains of walks are allowed (what is known about connectivity, verify.Components, keeps them honest), except through
a dock: one reached on foot is left only by ship; and except through a link end (a portal, an elevator, the tram's
entrance): one reached on foot is left only by its link (2026-12-12 11:35 Stormwind: a walk to the bank went through
the Deeprun Tram entrance 14 yd from the main, and the five stepped into the tram's instance)."""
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

    first = (start.key, "start", frozenset())
    best = {first: 0.0}
    back = {}
    heap = [(0.0, 0, first)]
    tick = 1
    goal = None
    # state = (place, how it was reached, ships used). A dock reached on foot is only for boarding: no walking on
    # from it (a ship's stop is out on the water, so a walk "through" it would rest on a point nobody can check).
    # A dock reached by ship is left on foot: sailing on is staying aboard, not a step of its own. Each ship is
    # taken at most once: going out and back never gets anyone anywhere.
    while heap:
        cost, _, state = heapq.heappop(heap)
        k, came, ships = state
        if k == end.key:
            goal = state
            break
        if cost > best.get(state, float("inf")):
            continue
        u = place(k)
        for seg in neighbours(u):
            if u.kind == "dock" and ((came == "walk" and seg.kind == "walk") or (came == "boat" and seg.kind == "boat")):
                continue
            if u.kind == "link" and came == "walk" and seg.kind == "walk":
                continue          # walked into a link end: only its link goes on (a portal's area takes you through)
            used = ships
            if seg.kind == "boat":
                if seg.info["path"] in ships:
                    continue
                used = ships | {seg.info["path"]}
            nxt = (seg.b.key, seg.kind, used)
            c = cost + seg.seconds + (seg.info.get("penalty_s") or 0.0)   # msg_83ec6073f7f4: a ship not preferred
            if c < best.get(nxt, float("inf")) - 1e-9:
                best[nxt] = c
                back[nxt] = (seg, state)
                heapq.heappush(heap, (c, tick, nxt))
                tick += 1
    if start.key == end.key:
        return []
    if goal is None:
        return None
    out = []
    state = goal
    while state != first:
        seg, state = back[state]
        if not (seg.kind == "walk" and dist(seg.a.pos, seg.b.pos) < SAME_SPOT_YD):  # e.g. to node:X from X itself
            out.append(seg)
    return out[::-1]


__all__ = ["Edge", "Segment", "plan"]
