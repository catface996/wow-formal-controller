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

from .world import dist

AT_YD = 5.0          # a character this close to A plans from A itself
DECK_LIFT_YD = 6.0   # an off-mesh dock is tried again this much higher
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
    """yes / portal / no / far / unknown: did this path_plan answer get to the place?"""
    st = r.get("status")
    if st == "complete":
        return "yes"
    end = end_of(r)
    if st in ("partial", "truncated") and end is not None and dist(end, place.pos) <= place.tol and \
            (max_dz is None or abs(end[2] - place.z) <= max_dz):
        return "yes"
    if st in ("partial", "no_path") and r.get("portal"):
        return "portal"
    if st in ("partial", "no_path", "shortcut"):
        # shortcut: a straight line through geometry, not a ground route. A point off the navmesh (a ship's stop)
        # is never reached exactly: ending short of it says nothing about the pier next to it.
        return "no" if place.exact else "unknown"
    if st == "truncated":
        return "far"      # real and still closing in, longer than one plan covers
    return "unknown"      # too_long, error, ...


class EdgeCache:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.lock = threading.Lock()
        self.items = {}
        if self.path and self.path.exists():
            try:
                self.items = json.loads(self.path.read_text(encoding="utf-8")).get("edges", {})
            except (OSError, ValueError):
                self.items = {}

    @staticmethod
    def key(a, b):
        r = lambda p: f"{p.x:.0f},{p.y:.0f},{p.z:.0f}"  # noqa: E731
        return f"{a.map_id}:{r(a)}>{r(b)}"

    def get(self, a, b):
        return self.items.get(self.key(a, b))

    def put(self, a, b, verdict):
        if verdict.get("state") not in CONCLUSIVE:
            return
        keep = {k: verdict[k] for k in ("state", "yd", "bound_yd", "probe", "portal", "actual_end") if k in verdict}
        keep["ts"] = round(time.time())
        with self.lock:
            self.items[self.key(a, b)] = keep
            if verdict["state"] in ("connected", "unreachable"):  # symmetric conclusions
                back = dict(keep)
                back.pop("actual_end", None)
                self.items.setdefault(self.key(b, a), back)
            self._save()

    def clear(self):
        with self.lock:
            self.items = {}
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
    with .call(tool, **args); the default is collector.mcp.Client."""

    def __init__(self, members, mcp_config, timeout_s=15.0, snapshot_path=None, max_age_s=10.0,
                 client_factory=None, snapshot_reader=None):
        self.members = dict(members)          # name -> MCP server
        self.mcp_config = mcp_config
        self.timeout_s = timeout_s
        self.max_age_s = max_age_s
        self.snapshot_path = snapshot_path
        self._factory = client_factory
        self._read_snapshot = snapshot_reader
        self.clients = {}
        self.calls = 0
        self.lock = threading.Lock()

    def _client(self, name):
        c = self.clients.get(name)
        if c is None:
            if self._factory is None:
                from collector.mcp import Client
                c = Client(self.members[name], self.mcp_config, timeout=self.timeout_s)
            else:
                c = self._factory(self.members[name])
            self.clients[name] = c
        return c

    def call(self, name, tool, **args):
        with self.lock:
            self.calls += 1
            try:
                return self._client(name).call(tool, **args)
            except Exception as e:  # noqa: BLE001  ToolError: the session is fine; anything else: start a new one
                if type(e).__name__ != "ToolError":
                    old = self.clients.pop(name, None)
                    if old is not None:
                        try:
                            from collector.mcp import discard
                            discard(old)
                        except Exception:  # noqa: BLE001
                            pass
                raise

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
        for name in self.members:
            m = (rec or {}).get("members", {}).get(name) if rec else None
            if m is None:
                m = self._status(name)
            if not m or m.get("pos") is None or m.get("map") is None:
                out[name] = {"usable": False, "why": (m or {}).get("error") or "no position"}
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
                if reached(lifted, place, dz(place)) == "yes":
                    memo[k] = lifted
        return memo[k]

    def _plan(name, pos):
        try:
            return prober.path_plan(name, pos)
        except Exception as e:  # noqa: BLE001
            return {"status": "error", "error": str(e)[:200]}

    on_map = [(n, p) for n, p in positions.items() if p.get("usable") and p.get("map") == a.map_id]
    if not on_map:
        return {"state": "unknown", "detail": "no usable character on this map"}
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
        elif c == "no":
            v.update(state="unreachable", actual_end=end_of(r), detail=f"path_plan {r.get('status')}, ends short")
        elif c == "far":
            v.update(state="likely", yd=float(r.get("total_yd") or 0.0),
                     detail="route longer than one plan (truncated): real so far")
        else:
            v.update(state="unknown", detail=f"path_plan {r.get('status')}: {r.get('error', '')}".strip())
        return v
    name, p = min(on_map, key=lambda np: dist(np[1]["pos"], a.pos))
    ra, rb = plan(name, a), plan(name, b)
    ca, cb = reached(ra, a, dz(a)), reached(rb, b, dz(b))
    v = {"probe": name, "detail": f"from {name}: to start {ra.get('status')} ({ca}), to end {rb.get('status')} ({cb})"}
    if ca == "yes" and cb == "yes":
        v.update(state="connected", bound_yd=float(ra.get("total_yd") or 0) + float(rb.get("total_yd") or 0))
    elif (ca, cb) in (("yes", "no"), ("no", "yes")):
        v.update(state="unreachable")
    elif "portal" in (ca, cb) and "yes" in (ca, cb):
        v.update(state="portal", portal=(ra if ca == "portal" else rb).get("portal"))
    else:
        v.update(state="unknown")
    return v
