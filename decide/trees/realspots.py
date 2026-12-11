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

For a retreat walk (choose(retreat=True): the healer's C3 safe spot, the mage's C2_survive and C3_walk_off with its
"less" variant) a teammate's trail point counts only when that trail connects to the walker (Supervisor
msg_3430340156c4 C, after 2026-12-11 07:04 Gnomeregan: Owenfrost on a ramp walked off to a point of Owenlight's trail
on the lower path beside it, 40.9 yd away in a straight line and 0.2 yd lower, ~90 yd round by the east end where the
two join; "walk stuck" 28.5 yd short, it stayed by two mobs and died). The walker's way = where it stands, then its own
trail back (newest to oldest); a teammate's trail joins it where the two pass within JOIN_YD on the flat and JOIN_DZ in
height. Both are looked at as walked lines, every LINE_STEP_YD along the legs between neighbouring points (live trail
points are ~10 yd apart: common/config.json trail_same_yd; two members who walked the same corridor rarely left points
within 4 yd of each other); this is only for judging the way, a destination is still one of the real points. The walk
to the point is estimated as: back along its own way to the junction + the gap there + along the teammate's trail to
the point (either direction), the shortest over every junction. No junction -> "not_joined"; an estimate longer than
both ROUTE_FACTOR x the straight line and the straight line + ROUTE_SLACK_YD -> "detour" (the way round). A leg longer
than the trail's jump_yd (a teleport) or onto another map breaks a line. Own trail points and members' positions are
not judged so. Every other walk (the healer's C2_danger / C4_heal approach, the mage's C4_step_in, C3_rescue / C5_wand
step-in, the rogue's C4_threat walk to the tank) is not filtered (review-spot-trail-cd-20261211 item 1: there no point
left means no walk at all, and a long way round still gets nearer to whom it must reach).

Path check (behaviour switch spot_path_check in decide/config.json, default off; Supervisor msg_3430340156c4 C2):
only when the connectivity filter leaves no point at all for a retreat walk (choose(retreat=True)), the best of the
points it dropped is asked of the server's path_plan (read-only, through the executor: at most one call per
PATH_EVERY_S per guard, answers cached per point, decide/execute.py Executor.path_plan); a complete route no longer
than the detour limit takes it back (candidates["path_check"] says what was asked and answered; such a pick has no
picked["way_yd"]: its length is path_check's total_yd).

gather() lists the points of the chosen sources; choose() keeps the ones a test accepts (the test names why it drops
one) and takes the shortest walk; it also returns the candidate counts for the positioning log (spotlog)."""
import math

from . import spotlog
from .shared import dist, same_map

RETREAT = ("own", "trail")   # walked points: its own trail and the teammates' trails
ANY = ("own", "trail", "member")
LEVEL_YD = 6.0        # a point more than this above / below both here and the target is on another floor
CLIMB_COST = 3.0      # a yard up or down counts as this many yards of walk when ordering the candidates
JOIN_YD = 4.0         # a teammate's trail joins the walker's way where the two pass this near on the flat ...
JOIN_DZ = 3.0         # ... and this near in height (the floors of the Deadmines are ~6 yd apart)
ROUTE_FACTOR = 1.5    # the estimated walk to a teammate's trail point longer than this x the straight line ...
ROUTE_SLACK_YD = 10.0  # ... and than the straight line + this: a detour, dropped
LINE_STEP_YD = 2.0    # the walked lines are judged every this many yards along their legs
JUMP_YD = 60.0        # neighbouring trail points farther apart than this are not one walk (common/trail.py JUMP_YD)
SWITCH = "spot_path_check"   # decide/config.json, per character, default off: the path_plan fallback
WAYS = "trail_ways"   # c.flags: this pass's walked lines (one build per pass: here and the trails do not change in it)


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


# ---------- is a teammate's trail connected to the walker ----------
def _xyz(p):
    return (float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 and p[2] is not None else 0.0)


def _d3(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _stations(line):
    """line: [(x, y, z)] neighbouring walked points. -> ([(x, y, z, s)] every LINE_STEP_YD along the legs (s: yards along
    the line from its first point; every point of the line is one), [station index of each point of the line])."""
    out, at = [], []
    s = 0.0
    for i, p in enumerate(line):
        if i:
            q = line[i - 1]
            leg = _d3(q, p)
            k = int(leg // LINE_STEP_YD)
            for j in range(1, k + (1 if leg - k * LINE_STEP_YD > 1e-6 else 0)):   # the stations inside the leg
                u = j * LINE_STEP_YD / leg
                out.append((q[0] + (p[0] - q[0]) * u, q[1] + (p[1] - q[1]) * u, q[2] + (p[2] - q[2]) * u,
                            s + j * LINE_STEP_YD))
            s += leg
        at.append(len(out))
        out.append((p[0], p[1], p[2], s))
    return out, at


def _pieces(points, mymap, jump_yd):
    """[(index of the first point, [(x, y, z)])]: runs of neighbouring points on this map with no leg longer than
    jump_yd (points: [{"pos", "map"}], in walk order)."""
    runs, cur, start, prev = [], [], 0, None
    for i, p in enumerate(points):
        pos = _xyz(p["pos"])
        if not same_map(p.get("map"), mymap):
            if cur:
                runs.append((start, cur))
            cur, prev = [], None
            continue
        if prev is not None and _d3(prev, pos) > jump_yd:
            runs.append((start, cur))
            cur = []
        if not cur:
            start = i
        cur.append(pos)
        prev = pos
    if cur:
        runs.append((start, cur))
    return runs


def _jump_yd(c):
    return float((c.info.get("trail_settings") or {}).get("jump_yd", JUMP_YD))


def _cell(x, y):
    return (int(math.floor(x / JOIN_YD)), int(math.floor(y / JOIN_YD)))


def _walker(c):
    """The walker's way as a grid of stations {cell: [(x, y, z, yd back along its way from here)]}: where it stands,
    then its own trail from the newest point to the oldest, up to the first break (jump_yd, another map)."""
    here, mymap = c.my["pos"], c.my.get("map")
    pts = [{"pos": here, "map": mymap}] + [c.trail.nth(n) for n in range(1, len(c.trail) + 1)]
    runs = _pieces(pts, mymap, _jump_yd(c))
    line = runs[0][1] if runs and runs[0][0] == 0 else [_xyz(here)]
    grid = {}
    for st in _stations(line)[0]:
        grid.setdefault(_cell(st[0], st[1]), []).append(st)
    return grid


def _ways(c, name):
    """{n: the estimated walk (yd) from here to point n of `name`'s trail along walked ground, math.inf when its trail
    does not join the walker's way}; built once per pass and teammate (c.flags[WAYS])."""
    cache = c.flags.get(WAYS)
    here = tuple(c.my["pos"])
    if cache is None or cache.get("here") != here:
        cache = c.flags[WAYS] = {"here": here, "walker": None, "est": {}}
    if name in cache["est"]:
        return cache["est"][name]
    if cache["walker"] is None:
        cache["walker"] = _walker(c)
    grid = cache["walker"]
    tr = c.party_trail(name)
    pts = list(tr.points)              # oldest first; n = len - index
    est = {}
    for start, line in _pieces(pts, c.my.get("map"), _jump_yd(c)):
        st, at = _stations(line)
        f = [math.inf] * len(st)
        for i, (x, y, z, _s) in enumerate(st):
            cx, cy = _cell(x, y)
            for gx in (cx - 1, cx, cx + 1):
                for gy in (cy - 1, cy, cy + 1):
                    for w in grid.get((gx, gy), ()):
                        if math.hypot(w[0] - x, w[1] - y) <= JOIN_YD and abs(w[2] - z) <= JOIN_DZ:
                            v = w[3] + math.hypot(w[0] - x, w[1] - y, w[2] - z)
                            if v < f[i]:
                                f[i] = v
        for i in range(1, len(st)):                 # along the teammate's trail one way ...
            v = f[i - 1] + (st[i][3] - st[i - 1][3])
            if v < f[i]:
                f[i] = v
        for i in range(len(st) - 2, -1, -1):        # ... and the other
            v = f[i + 1] + (st[i + 1][3] - st[i][3])
            if v < f[i]:
                f[i] = v
        for k, i in enumerate(at):
            est[len(pts) - (start + k)] = f[i]
    cache["est"][name] = est
    return est


def way_yd(c, p):
    """The estimated walk to a teammate's trail point p along walked ground (math.inf: its trail does not join)."""
    return _ways(c, p["member"]).get(p["n"], math.inf)


def detour_limit(straight):
    """The longest estimated walk a point `straight` yd away (3D) may take."""
    return max(ROUTE_FACTOR * straight, straight + ROUTE_SLACK_YD)


def joined(c, p):
    """None when p may be walked to as far as the walked lines tell (own trail and member points always; a teammate's
    trail point when that trail joins the walker's way and the walk round is no detour), else "not_joined" /
    "detour". choose() asks it for retreat walks only."""
    if p["source"] != "trail":
        return None
    est = way_yd(c, p)
    if est == math.inf:
        return "not_joined"
    if est > detour_limit(dist(c.my["pos"], p["pos"])):
        return "detour"
    return None


# ---------- the path_plan fallback (switch spot_path_check) ----------
def _p(pos):
    return [round(float(v), 1) for v in pos[:3] if v is not None] if pos else None


def path_check(c, held, rank, here):
    """The connectivity filter left no point for a retreat walk: the best of the points it dropped (held), in the
    order choose() sorts, asked of the server's path_plan (ctx.path_plan: one call per PATH_EVERY_S per guard, cached
    per point). -> (the point it takes back or None, the record for candidates["path_check"] or None when nothing was
    asked)."""
    held = sorted(held, key=lambda p: ((rank(p) if rank else 0), walk_cost(p, here), p["n"] or 0))
    rec = None
    for p in held:
        ans = c.path_plan(p["pos"])
        if ans is None:              # nothing asked (no executor, a dry run, the rate limit) and nothing cached
            return None, rec or {"to": _p(p["pos"]), "asked": False}
        straight = dist(here, p["pos"])
        total = ans.get("total_yd")
        ok = (ans.get("reachable") is True and ans.get("status") == "complete" and isinstance(total, (int, float))
              and not isinstance(total, bool) and total <= detour_limit(straight))
        rec = {"to": _p(p["pos"]), "asked": True, "status": ans.get("status"),
               "total_yd": round(total, 1) if isinstance(total, (int, float)) and not isinstance(total, bool) else None,
               "limit_yd": round(detour_limit(straight), 1), "ok": ok, "cached": bool(ans.get("cached"))}
        if ans.get("error"):
            rec["error"] = ans["error"]
        if ok:
            return p, rec
        if not ans.get("cached"):
            return None, rec         # one real call per round: the rest wait for the next one
    return None, rec


def choose(c, pts, test, rank=None, retreat=False):
    """test(point dict) -> None when the point will do, else the reason it is dropped. -> (the accepted point with the
    lowest rank(point) (default 0 for all), then the shortest walk from here (walk_cost: climbing counts triple; own
    trail first on a tie), or None; the candidate counts for spotlog). retreat: a retreat walk (the healer's safe spot,
    the mage's survive / walk-off and its "less"): only then must a teammate's trail point that passes the test also
    join the walker's way (joined: "not_joined" / "detour"; picked gets way_yd), and with spot_path_check on and no
    point left, the path_plan fallback (path_check). Every other walk (approach, step-in, the rogue's walk to the tank)
    chooses as before the filter (review-spot-trail-cd-20261211 item 1: there a dropped point is no walk at all)."""
    why, ok, held = {}, [], []
    here, mymap = c.my["pos"], c.my.get("map")
    for p in pts:
        bad = "other_map" if not same_map(p.get("map"), mymap) else test(p)
        if not bad and retreat:
            bad = joined(c, p)
            if bad:
                held.append(p)
        if bad:
            why[bad] = why.get(bad, 0) + 1
            continue
        ok.append(p)
    ok.sort(key=lambda p: ((rank(p) if rank else 0), walk_cost(p, here), p["source"] != "own", p["n"] or 0))
    best = ok[0] if ok else None
    checked = None
    if best is None and held and retreat and c.setting(SWITCH, False) is True:
        best, checked = path_check(c, held, rank, here)
        if best is not None:
            r = joined(c, best)
            why[r] -= 1
            if not why[r]:
                del why[r]
            ok.append(best)
    by_source = {}
    for p in pts:
        by_source[p["source"]] = by_source.get(p["source"], 0) + 1
    cands = spotlog.candidates(len(pts), len(ok), why, sources=by_source)
    if checked is not None:
        cands["path_check"] = checked
    if best:
        cands["picked"] = ref(best)
        if retreat and best["source"] == "trail" and checked is None:
            # the walked lines' estimate; a point path_plan took back has its route in path_check (total_yd) instead
            # (review-spot-trail-cd-20261211 item 7: the console showed both)
            way = way_yd(c, best)
            cands["picked"]["way_yd"] = None if way == math.inf else round(way, 1)
    return best, cands
