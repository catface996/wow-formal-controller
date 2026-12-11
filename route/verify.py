"""Checking a planned walk A -> B with the game's own path_plan (read-only, never moves anyone).

path_plan only starts where a character stands, so:
  - direct: a character stands at A (within AT_YD): path_plan(B) from it gives the real route and its length;
  - connected: otherwise the nearest character on that map plans to A and to B. Both reached -> A and B are on one
    connected part of the navmesh (the walk is possible; its length is at most the two routes added up). Exactly one
    reached and the other one definitely not -> A and B are not connected: the walk is impossible.
Anything else (no character on that map, both out of reach, a route longer than one plan) stays unknown.

Positions come from the collector's data/snapshot.json when it is fresh (no extra game reads), else from status.
Conclusions (verified / connected / portal / unreachable) are cached in memory and in data/route/verify_cache.json:
the navmesh does not change, so they hold until the cache is cleared."""
import json
import os
import threading
import time
from pathlib import Path

from .planner import SAME_SPOT_YD
from .world import Place, dist, flat

AT_YD = 5.0          # a character this close to A plans from A itself
DECK_LIFT_YD = 6.0   # an off-mesh dock is tried again this much higher
DOCK_FAR_YD = 500.0  # a route to an off-mesh dock that ends farther than this never reached the harbour
                     # (seen: a wrong snap ended 267 yd away from a reachable pier, a real dead end 1,949 yd)
Z_GUESS_YD = 60.0    # a start / end point whose z is this far off the ground straight below / above still counts
                     # (seen 2026-12-05: (7246,-661) given with z 0, the ground there is at z 34.8)
ON_POINT_YD = 2.0    # a cached off_side verdict whose actual_end lies this close to its point did not show it off the
                     # ground (the check before 2026-12-11 judged no_path alone): it marks nothing dead. Keys are
                     # rounded to whole yards (<= 0.87 yd off); the misjudged entries lay 0.0-0.54 yd from their
                     # points, the nearest real gap seen is 22.2 yd; below every place's tolerance (5 yd and up), so
                     # an old entry is never spared where a new check would still say off
CONCLUSIVE = ("verified", "connected", "portal", "unreachable")


def trim(r):
    """The parts of a path_plan answer we keep (checkpoints can be hundreds of points)."""
    if not isinstance(r, dict):
        return {"status": "error", "error": str(r)[:200]}
    cps = r.get("checkpoints") or []
    out = {k: r.get(k) for k in ("status", "reachable", "total_yd", "legs", "actual_end", "portal") if k in r}
    out["checkpoints_n"] = len(cps)
    out["checkpoints"] = [[round(c.get("x", 0), 1), round(c.get("y", 0), 1), round(c.get("z", 0), 1)] for c in cps]
    return out


def end_of(r):
    e = r.get("actual_end")
    if isinstance(e, dict) and all(k in e for k in ("x", "y", "z")):
        return (float(e["x"]), float(e["y"]), float(e["z"]))
    return None


def reached(r, place, max_dz=None):
    """yes / portal / off / no / far / unknown: did this path_plan answer get to the place?"""
    st = r.get("status")
    if st == "complete":
        return "yes"
    end = end_of(r)
    if st in ("partial", "truncated") and end is not None and dist(end, place.pos) <= place.tol and \
            (max_dz is None or abs(end[2] - place.z) <= max_dz):
        return "yes"
    if st in ("partial", "truncated") and end is not None and place.kind in ("start", "end") and \
            flat(end, place.pos) <= place.tol and abs(end[2] - place.z) <= Z_GUESS_YD:
        return "yes"      # a given point with a guessed z (from map percent): the ground right there counts
    if st in ("partial", "no_path") and r.get("portal"):
        return "portal"
    if st == "no_path" and place.exact:
        if end is not None and dist(end, place.pos) <= place.tol:
            # no_path answers a straight two-point line from the probe to the point asked for, z moved onto the
            # ground there (longmove logs 2026-12-07: total_yd = that line; cache: z 0 -> 722.9, 80 -> 102.2). An
            # end on the point says the point is on the ground, not what failed (2026-12-08 22:16: five no_paths
            # from one probe spot, one to the Ironforge flight master 0.5 yd away): proves nothing
            return "unknown"
        return "off"      # the point itself is not on walkable ground (in the air, inside a rock): nobody gets there
    if st in ("partial", "no_path", "shortcut"):
        # shortcut: a straight line through geometry, not a ground route. A point off the navmesh (a ship's stop)
        # is never reached exactly: ending a little short of it says nothing about the pier next to it, but a
        # route that ends far away (DOCK_FAR_YD) never got near the harbour at all.
        if place.exact:
            return "no"
        return "no" if end is not None and dist(end, place.pos) > DOCK_FAR_YD else "unknown"
    if st == "truncated":
        return "far"      # real and still closing in, longer than one plan covers
    return "unknown"      # too_long, error, ...


class Components:
    """What path_plan has shown about which points share one walkable area: joined (union-find), apart (pairs of
    areas shown to be separate) and dead (a point not on walkable ground at all). Points are EdgeCache.point keys.
    safe (protect): flight nodes, docks and link ends, never dead."""

    def __init__(self, safe=None):
        self.parent = {}
        self.apart = set()
        self.dead = set()
        self.safe = {} if safe is None else safe   # map id -> [(pos, tolerance)]

    def find(self, x):
        root = x
        while self.parent.get(root, root) != root:
            root = self.parent[root]
        while self.parent.get(x, x) != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def join(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb

    def joined(self, a, b):
        return a == b or self.find(a) == self.find(b)

    def blocked(self, a, b):
        if a in self.dead or b in self.dead:
            return True
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        return any({self.find(x), self.find(y)} == {ra, rb} for x, y in self.apart)

    def note(self, a, b, verdict):
        st = verdict.get("state")
        if st in ("verified", "connected", "portal"):
            self.join(a, b)
        elif st == "unreachable":
            side = verdict.get("off_side")
            if side:
                p = a if side == "a" else b
                if not on_point(p, verdict.get("actual_end")) and not self.spared(p):
                    self.dead.add(p)
            else:
                self.apart.add((a, b))

    def protect(self, places):
        """Flight nodes, docks and link ends (and any point within their tolerance of one) are never dead, whatever
        the cache says: a flight master, a pier or a link's end is where people stand (2026-12-11: one wrong verdict
        on the Ironforge flight master blocked every route to and from it; the same misjudged batch left the Deeprun
        Tram entrance dead, no actual_end to judge it by). Dead points already noted there are dropped."""
        for p in places:
            self.safe.setdefault(p.map_id, []).append((p.pos, p.tol))
        self.dead = {k for k in self.dead if not self.spared(k)}

    def spared(self, point):
        c = coords(point)
        return c is not None and any(dist(c[1], q) <= tol for q, tol in self.safe.get(c[0], ()))


def coords(point):
    """An EdgeCache.point key '<map>:x,y,z' -> (map, (x, y, z)), or None for anything else."""
    try:
        m, xyz = point.split(":", 1)
        x, y, z = (float(v) for v in xyz.split(","))
        return int(m), (x, y, z)
    except (AttributeError, TypeError, ValueError):
        return None


def on_point(point, end):
    """True when a verdict's actual_end lies within ON_POINT_YD of the point (an EdgeCache.point key)."""
    c = coords(point)
    try:
        return c is not None and end is not None and dist(c[1], tuple(float(v) for v in end)) <= ON_POINT_YD
    except (TypeError, ValueError):
        return False


class EdgeCache:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.lock = threading.Lock()
        self.items = {}
        self.comp = Components()
        if self.path and self.path.exists():
            try:
                self.items = json.loads(self.path.read_text(encoding="utf-8")).get("edges", {})
            except (OSError, ValueError):
                self.items = {}
        for k, v in self.items.items():
            a, b = self.split(k)
            self.comp.note(a, b, v)

    @staticmethod
    def point(p):
        return f"{p.map_id}:{p.x:.0f},{p.y:.0f},{p.z:.0f}"

    @classmethod
    def key(cls, a, b):
        return f"{cls.point(a)}>{cls.point(b).split(':', 1)[1]}"

    @staticmethod
    def split(key):
        m, rest = key.split(":", 1)
        a, b = rest.split(">", 1)
        return f"{m}:{a}", f"{m}:{b}"

    def get(self, a, b):
        return self.items.get(self.key(a, b))

    def blocked(self, a, b):
        """True when the walk a -> b (or any chain of walks between them) is known to be impossible. A walk shorter
        than SAME_SPOT_YD (to node:X from X itself) is no step at all: nothing known blocks it, not even a dead
        point (2026-12-11: the 0 yd walk onto the Ironforge flight master was refused)."""
        if a.map_id == b.map_id and dist(a.pos, b.pos) < SAME_SPOT_YD:
            return False
        return self.comp.blocked(self.point(a), self.point(b))

    def joined(self, a, b):
        return self.comp.joined(self.point(a), self.point(b))

    def protect(self, places):
        """Places (flight nodes, docks, link ends) never marked dead here: Components.protect."""
        with self.lock:
            self.comp.protect(places)

    def put(self, a, b, verdict):
        if verdict.get("state") not in CONCLUSIVE:
            return
        keep = {k: verdict[k] for k in ("state", "yd", "bound_yd", "probe", "portal", "actual_end", "off_side")
                if k in verdict}
        keep["ts"] = round(time.time())
        with self.lock:
            self.items[self.key(a, b)] = keep
            self.comp.note(self.point(a), self.point(b), keep)
            if verdict["state"] in ("connected", "unreachable") and not keep.get("off_side"):  # symmetric
                back = dict(keep)
                back.pop("actual_end", None)
                self.items.setdefault(self.key(b, a), back)
            self._save()

    def clear(self):
        with self.lock:
            self.items = {}
            self.comp = Components(self.comp.safe)
            self._save()

    def _save(self):
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"edges": self.items}, ensure_ascii=False, indent=0), encoding="utf-8")
        for i in range(5):
            try:
                os.replace(tmp, self.path)
                return
            except PermissionError:
                time.sleep(0.05 * (i + 1))


class Prober:
    """Reads where the characters stand and runs path_plan for one of them. client_factory(server) -> an object
    with .call(tool, **args); the default is collector.mcp.Client.

    Thread-safe: each call borrows an idle session of that character (opening one more, up to sessions_per_member,
    when all are busy), so path_plans run in parallel even for one character (measured: 4 parallel calls ~60-110 ms
    against ~240-290 ms one after another)."""

    def __init__(self, members, mcp_config, timeout_s=15.0, snapshot_path=None, max_age_s=10.0,
                 client_factory=None, snapshot_reader=None, sessions_per_member=4):
        self.members = dict(members)          # name -> MCP server
        self.mcp_config = mcp_config
        self.timeout_s = timeout_s
        self.max_age_s = max_age_s
        self.snapshot_path = snapshot_path
        self._factory = client_factory
        self._read_snapshot = snapshot_reader
        self.max_sessions = max(1, int(sessions_per_member))
        self._idle = {}
        self._open = {}
        self._cv = threading.Condition()
        self.calls = 0

    def _new_client(self, name):
        if self._factory is None:
            from collector.mcp import Client
            return Client(self.members[name], self.mcp_config, timeout=self.timeout_s)
        return self._factory(self.members[name])

    def _checkout(self, name):
        with self._cv:
            while True:
                idle = self._idle.setdefault(name, [])
                if idle:
                    return idle.pop()
                if self._open.get(name, 0) < self.max_sessions:
                    self._open[name] = self._open.get(name, 0) + 1
                    break
                self._cv.wait()
        try:
            return self._new_client(name)
        except Exception:
            with self._cv:
                self._open[name] -= 1
                self._cv.notify_all()
            raise

    def _checkin(self, name, client, healthy):
        with self._cv:
            if healthy:
                self._idle.setdefault(name, []).append(client)
            else:
                self._open[name] -= 1
            self._cv.notify_all()
        if not healthy:
            try:
                from collector.mcp import discard
                discard(client)
            except Exception:  # noqa: BLE001
                pass

    def call(self, name, tool, **args):
        with self._cv:
            self.calls += 1
        c = self._checkout(name)
        try:
            out = c.call(tool, **args)
        except Exception as e:  # noqa: BLE001  ToolError: the session is fine; anything else: start a new one
            self._checkin(name, c, type(e).__name__ == "ToolError")
            raise
        self._checkin(name, c, True)
        return out

    def positions(self):
        """-> {name: {"map", "pos", "usable", "why"}} for every configured character."""
        rec = None
        if self._read_snapshot is not None:
            rec = self._read_snapshot()
        else:
            from collector import snapshot
            rec = snapshot.read(self.snapshot_path) if self.snapshot_path else snapshot.read()
            age = snapshot.age_s(rec) if rec else None
            if age is None or age > self.max_age_s or age < -1:
                rec = None
        out = {}
        missing = [n for n in self.members if not (rec and (rec.get("members") or {}).get(n))]
        read = dict(zip(missing, parallel([lambda n=n: self._status(n) for n in missing])))  # collector not running
        for name in self.members:
            m = (rec or {}).get("members", {}).get(name) if rec else None
            if m is None:
                m = read.get(name)
            if not m or m.get("pos") is None or m.get("map") is None or m.get("ok") is False:
                out[name] = {"usable": False, "why": (m or {}).get("error") or "no position", "read_error": True}
                continue
            pos = tuple(float(v) for v in m["pos"][:3])
            why = ""
            if m.get("alive") is False or m.get("life") not in (None, "alive"):
                why = "not alive"
            elif m.get("flying"):
                why = "on a flight"
            elif m.get("transport"):
                why = "on a transport"
            out[name] = {"map": int(m["map"]), "pos": pos, "usable": not why, "why": why}
        return out

    def _status(self, name):
        try:
            s = self.call(name, "status", fields=["map", "pos", "life", "flying", "transport"])
        except Exception as e:  # noqa: BLE001
            return {"error": str(e)[:200]}
        if not isinstance(s, dict) or not isinstance(s.get("pos"), dict):
            return {"error": "status without a position"}
        p = s["pos"]
        tr = s.get("transport")
        life = s.get("life") or {}
        return {"map": s.get("map"), "pos": [p.get("x"), p.get("y"), p.get("z")],
                "life": life.get("state") if isinstance(life, dict) else life, "flying": bool(s.get("flying")),
                "transport": bool(tr.get("on")) if isinstance(tr, dict) else bool(tr)}

    def home(self, name):
        """-> the character's hearthstone bind point {map, x, y, z} or None."""
        s = self.call(name, "status", fields=["home"])
        h = s.get("home") if isinstance(s, dict) else None
        return h if isinstance(h, dict) and h.get("map") is not None else None

    def path_plan(self, name, pos):
        x, y, z = pos
        return trim(self.call(name, "path_plan", x=round(x, 2), y=round(y, 2), z=round(z, 2)))


def parallel(fns, workers=8):
    """Run the callables at once (threads; the work is waiting on the game server) -> their results in order.
    A callable that raises gives that exception back as its result, so one failure never hides the others."""
    fns = list(fns)
    if len(fns) <= 1:
        out = []
        for f in fns:
            try:
                out.append(f())
            except Exception as e:  # noqa: BLE001
                out.append(e)
        return out
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(workers, len(fns)), thread_name_prefix="route-plan") as ex:
        futs = [ex.submit(f) for f in fns]
        out = []
        for f in futs:
            try:
                out.append(f.result())
            except Exception as e:  # noqa: BLE001
                out.append(e)
        return out


def fact(me, place, r, c):
    """What one path_plan from a character told us, as an edge verdict (me -> place), or None."""
    if c == "yes":
        return me, place, {"state": "verified", "yd": float(r.get("total_yd") or 0.0), "probe": me.name}
    if c == "portal":
        return me, place, {"state": "portal", "portal": r.get("portal"), "probe": me.name}
    if c in ("no", "off"):
        return me, place, {"state": "unreachable", "probe": me.name, **({"off_side": "b"} if c == "off" else {})}
    return None


def check_walk(prober, positions, a, b, memo=None, dock_max_dz=None):
    """-> verdict {"state", "probe", "yd"?, "bound_yd"?, "portal"?, "actual_end"?, "plan"?, "detail"}:
    verified (real route, yd = its length), connected (possible, yd unknown, bound_yd = upper bound), portal (needs a
    portal on the way, see "portal"), likely (a real route longer than one plan), unreachable, unknown."""
    memo = {} if memo is None else memo
    dz = lambda p: dock_max_dz if p.kind == "dock" else None  # noqa: E731

    def plan(name, place):
        k = (name, place.key, place.pos)
        if k not in memo:
            memo[k] = _plan(name, place.pos)
            if not place.exact and reached(memo[k], place, dz(place)) != "yes":
                # a ship's stop sits at the waterline; a pier is a few yards higher and often only snaps from there
                lifted = _plan(name, (place.x, place.y, place.z + DECK_LIFT_YD))
                first, second = reached(memo[k], place, dz(place)), reached(lifted, place, dz(place))
                if second == "yes" or (first == "no" and second != "no"):   # the less damning answer wins
                    memo[k] = lifted
        return memo[k]

    def _plan(name, pos):
        try:
            return prober.path_plan(name, pos)
        except Exception as e:  # noqa: BLE001
            return {"status": "error", "error": str(e)[:200]}

    on_map = [(n, p) for n, p in positions.items() if p.get("usable") and p.get("map") == a.map_id]
    if not on_map:
        bad = [f"{n}: {p.get('why')}" for n, p in positions.items() if p.get("read_error")]
        v = {"state": "unknown", "detail": "no usable character on this map"}
        if bad and len(bad) == len(positions):
            v["error"] = "读不到任何角色的位置（" + "；".join(bad)[:160] + "）"
        return v
    v = _judge(plan, positions, on_map, a, b, dz)
    errs = [r.get("error") for (n, key, pos), r in list(memo.items())
            if key in (a.key, b.key) and r.get("status") == "error"]
    if errs and v.get("state") == "unknown":
        v["error"] = errs[0]   # the game did not answer: say so instead of a bare "unknown"
    return v


def _judge(plan, positions, on_map, a, b, dz):
    at = [n for n, p in on_map if (a.member and n == a.member) or dist(p["pos"], a.pos) <= AT_YD]
    at.sort(key=lambda n: (n != a.member, dist(positions[n]["pos"], a.pos)))
    if at:
        name = at[0]
        r = plan(name, b)
        c = reached(r, b, dz(b))
        v = {"probe": name, "plan": r}
        if c == "yes":
            v.update(state="verified", yd=float(r.get("total_yd") or 0.0), actual_end=end_of(r),
                     detail=f"path_plan {r.get('status')}")
        elif c == "portal":
            v.update(state="portal", portal=r.get("portal"), detail="the route goes through a portal")
        elif c in ("no", "off"):
            v.update(state="unreachable", actual_end=end_of(r), detail=f"path_plan {r.get('status')}, ends short")
            if c == "off":
                v["off_mesh"], v["off_side"] = b.key, "b"
        elif c == "far":
            v.update(state="likely", yd=float(r.get("total_yd") or 0.0), actual_end=end_of(r),
                     detail="route longer than one plan (truncated): real so far, the rest estimated")
        else:
            v.update(state="unknown", detail=f"path_plan {r.get('status')}: {r.get('error', '')}".strip())
        return v
    name, p = min(on_map, key=lambda np: dist(np[1]["pos"], a.pos))
    ra, rb = parallel([lambda: plan(name, a), lambda: plan(name, b)])
    ca, cb = reached(ra, a, dz(a)), reached(rb, b, dz(b))
    v = {"probe": name, "detail": f"from {name}: to start {ra.get('status')} ({ca}), to end {rb.get('status')} ({cb})"}
    me = Place("P", "probe", name, a.map_id, *p["pos"], tol=AT_YD)
    v["facts"] = [f for f in (fact(me, a, ra, ca), fact(me, b, rb, cb)) if f]
    if "off" in (ca, cb):
        v.update(state="unreachable", off_mesh=a.key if ca == "off" else b.key, off_side="a" if ca == "off" else "b")
    elif ca == "yes" and cb == "yes":
        v.update(state="connected", bound_yd=float(ra.get("total_yd") or 0) + float(rb.get("total_yd") or 0))
    elif (ca, cb) in (("yes", "no"), ("no", "yes")):
        v.update(state="unreachable")
    elif "portal" in (ca, cb) and "yes" in (ca, cb):
        v.update(state="portal", portal=(ra if ca == "portal" else rb).get("portal"))
    else:
        v.update(state="unknown")
    return v
