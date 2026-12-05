"""Walk destinations from real points only (user 2026-12-04: "优先用真实的点位，不要自己算，真实的点位是走过的，后退只能用
走过的，不能用没走过的").

A real point is a place a party member really stood on, as the game reported it (x, y, z of its look), so it is
walked ground the server can route to. No point is computed: no circle around somebody, no point on a line, no
offset. Before this, a point on a circle around the tank took the tank's z (live 2026-12-04 17:43: the healer's
"no line of sight" spot was off the navmesh and the server walked it 37 yd past the tank).

Sources:
  own     this character's own trail (data/guards/<me>.json "trail").
  trail   another member's trail (common/pipeline.py "party_trails"): where that member walked.
          A retreat (the healer's C3 safe spot, the mage's survive and walk-off) uses walked points only, its own and
          the teammates' (RETREAT; user 2026-12-04 "后退只能用走过的，队友的也算"), never where somebody merely stands.
  member  where another living member stands now.
Trail points are recorded only while alive and on its own feet (not on a flight path, a ship, a tram, an elevator).

gather() lists the points of the chosen sources; choose() keeps the ones a test accepts (the test names why it drops
one) and takes the shortest walk; it also returns the candidate counts for the positioning log (spotlog)."""
import math

from . import spotlog
from .shared import dist, same_map

RETREAT = ("own", "trail")   # walked points: its own trail and the teammates' trails
ANY = ("own", "trail", "member")
LEVEL_YD = 6.0        # a point more than this above / below both here and the target is on another floor
CLIMB_COST = 3.0      # a yard up or down counts as this many yards of walk when ordering the candidates


def gather(c, sources=ANY, members=None):
    """[{"pos", "map", "source", "member", "n"}] of the sources (n: 1 = the most recent point of that trail).
    members: only these other members (None: all)."""
    out = []
    if "own" in sources:
        for n in range(1, len(c.trail) + 1):
            p = c.trail.nth(n)
            out.append({"pos": p["pos"], "map": p.get("map"), "source": "own", "member": c.name, "n": n})
    names = [n for n in c.members if n != c.name and (members is None or n in members)]
    if "trail" in sources:
        for name in names:
            tr = c.party_trail(name)
            for n in range(1, len(tr) + 1):
                p = tr.nth(n)
                out.append({"pos": p["pos"], "map": p.get("map"), "source": "trail", "member": name, "n": n})
    if "member" in sources:
        for name in names:
            i = c.members.get(name) or {}
            if i.get("state") == "alive" and i.get("pos"):
                out.append({"pos": i["pos"], "map": i.get("map"), "source": "member", "member": name, "n": None})
    return out


def source(cands):
    """The source of the point choose() picked ("own", "trail", "member"), for spotlog.pick."""
    return ((cands or {}).get("picked") or {}).get("source")


def ref(p):
    """How a chosen point is named in the log: {"source", "member", "n"}."""
    return {"source": p["source"], "member": p["member"], "n": p["n"]} if p else None


def dz(a, b):
    return abs((a[2] if len(a) > 2 and a[2] is not None else 0.0) - (b[2] if len(b) > 2 and b[2] is not None else 0.0))


def other_level(pos, here, target):
    """True when pos is more than LEVEL_YD above / below both where it stands and the target (review: Deadmines has
    floors stacked over each other; a point on the floor above is near in a straight line, far by the ramp)."""
    return dz(pos, here) > LEVEL_YD and (target is None or dz(pos, target) > LEVEL_YD)


def walk_cost(p, here):
    """How far a point is to walk to, for ordering: the flat distance plus CLIMB_COST per yard up or down."""
    return math.hypot(p["pos"][0] - here[0], p["pos"][1] - here[1]) + CLIMB_COST * dz(p["pos"], here)


def choose(c, pts, test, rank=None):
    """test(point dict) -> None when the point will do, else the reason it is dropped. -> (the accepted point with
    the lowest rank(point) (default 0 for all), then the shortest walk from here (walk_cost: climbing counts
    triple; own trail first on a tie), or None; the candidate counts for spotlog)."""
    why, ok = {}, []
    here, mymap = c.my["pos"], c.my.get("map")
    for p in pts:
        bad = "other_map" if not same_map(p.get("map"), mymap) else test(p)
        if bad:
            why[bad] = why.get(bad, 0) + 1
            continue
        ok.append(p)
    ok.sort(key=lambda p: ((rank(p) if rank else 0), walk_cost(p, here), p["source"] != "own", p["n"] or 0))
    best = ok[0] if ok else None
    by_source = {}
    for p in pts:
        by_source[p["source"]] = by_source.get(p["source"], 0) + 1
    cands = spotlog.candidates(len(pts), len(ok), why, sources=by_source)
    if best:
        cands["picked"] = ref(best)
    return best, cands
