"""The travel network in memory, built once from the 1.12.1 client data (data/coords-1.12.1, see its README).

Places (graph vertices):
  f:<node>          a flight point (TaxiNodes), only this faction's (and, when a known list is given, only those)
  d:<path>:<index>  a dock: a stop (waypoint with a delay) of a ship's / zeppelin's loop (TaxiPathNode)
  l:<n>:a / l:<n>:b the two ends of an extra link from route/links.json (portal, elevator, tram, ...)
Edges between them: fly (TaxiPath, kind 'flight'), boat (between two stops of one loop, forward only) and link.
Walking edges are not stored: the planner makes them on the fly between any two places on one map."""
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCK_MERGE_YD = 30.0   # two stops of one loop this close are the same dock (a loop that starts and ends there)


@dataclass(frozen=True)
class Place:
    key: str
    kind: str          # start / end / home / flight / dock / link
    name: str
    map_id: int
    x: float
    y: float
    z: float
    tol: float         # a walk that ends this close (yd, 3D) has arrived
    ref: int = 0       # flight node id, transport path id or link number
    member: str = ""   # start only: the character standing here (its own path_plan starts here)
    exact: bool = True # False: the point itself is off the navmesh (a ship's stop at sea), so a route that ends
                       # short of it proves nothing

    @property
    def pos(self):
        return (self.x, self.y, self.z)


@dataclass
class Edge:
    kind: str          # fly / boat / link
    a: str
    b: str
    seconds: float
    yd: float = 0.0
    copper: int = 0
    info: dict = field(default_factory=dict)


def dist(p, q):
    return math.dist(p, q)


def flat(p, q):
    return math.hypot(p[0] - q[0], p[1] - q[1])


class World:
    def __init__(self, data, cfg, links=(), known=None):
        """data: the parsed coords.json; cfg: route config (faction, speeds, tolerance_yd, transports);
        links: entries of route/links.json; known: flight node ids this character has discovered (None = all)."""
        self.cfg = cfg
        self.faction = cfg["faction"]
        self.known = None if known is None else {int(k) for k in known}
        sp, tol = cfg["speeds"], cfg["tolerance_yd"]
        self.maps = {m["id"]: m for m in data["maps"]}
        self.places = {}
        self.by_map = {}
        self.out = {}
        self.nodes = {n["id"]: n for n in data["flight_nodes"]}

        for n in data["flight_nodes"]:
            if self.flight_ok(n):
                self._add(Place(f"f:{n['id']}", "flight", n["name"], n["map_id"], n["x"], n["y"], n["z"],
                                tol["flight"], ref=n["id"]))
        for p in data["flight_paths"]:
            a, b = f"f:{p['from_id']}", f"f:{p['to_id']}"
            if p["kind"] == "flight" and a in self.places and b in self.places:
                self._edge(Edge("fly", a, b, p["length_yd"] / sp["flight_yd_s"] + sp["flight_overhead_s"],
                                yd=p["length_yd"], copper=p["price_copper"],
                                info={"path": p["id"], "node": p["to_id"]}))
        for p in data["flight_paths"]:
            t = cfg["transports"].get(str(p["id"]))
            if p["kind"] == "transport" and t and t.get("faction") in (self.faction, "both"):
                self._transport(p, t, sp, tol["dock"])
        for i, ln in enumerate(links):
            self._link(i, ln, tol["link"])

    def flight_ok(self, n):
        return n["faction"] in (self.faction, "both") and (self.known is None or n["id"] in self.known)

    def _add(self, place):
        self.places[place.key] = place
        self.by_map.setdefault(place.map_id, []).append(place.key)

    def _edge(self, e):
        self.out.setdefault(e.a, []).append(e)

    def nearest_flight_name(self, map_id, pos, within=1500.0):
        best = min((n for n in self.nodes.values() if n["map_id"] == map_id and n["faction"] != "none"),
                   key=lambda n: flat(pos, (n["x"], n["y"])), default=None)
        if best and flat(pos, (best["x"], best["y"])) <= within:
            return best["name"]
        return ""

    def _transport(self, path, t, sp, tol):
        """One loop: a dock per stop, and a boat edge from every stop to every other one, going forward."""
        w = path["waypoints"]
        if len(w) < 2:
            return
        stops = []
        for i, q in enumerate(w):
            if q["delay"] > 0 and not any(w[j]["map_id"] == q["map_id"] and
                                          dist((w[j]["x"], w[j]["y"], w[j]["z"]), (q["x"], q["y"], q["z"])) <= DOCK_MERGE_YD
                                          for j in stops):
                stops.append(i)
        if len(stops) < 2:
            return
        n = len(w)

        def step(i):  # the leg from waypoint i to the next one: (yd on one map, map changes)
            a, b = w[i], w[(i + 1) % n]
            if a["map_id"] != b["map_id"]:
                return 0.0, 1
            return dist((a["x"], a["y"], a["z"]), (b["x"], b["y"], b["z"])), 0

        loop_yd = sum(step(i)[0] for i in range(n))
        period = loop_yd / sp["boat_yd_s"] + sum(q["delay"] for q in w)
        wait = sp["boat_wait_s"] if sp.get("boat_wait_s") is not None else period / 2
        piers = self.cfg.get("dock_points") or {}
        for i in stops:
            q = w[i]
            near = self.nearest_flight_name(q["map_id"], (q["x"], q["y"]))
            name = f"{t['name']} 码头" + (f"（{near} 附近）" if near else "")
            pier = piers.get(f"{path['id']}:{i}")
            if pier:   # a measured point on the pier: walk there, judged like any other real point
                self._add(Place(f"d:{path['id']}:{i}", "dock", name, q["map_id"], *map(float, pier[:3]),
                                self.cfg["tolerance_yd"]["flight"], ref=path["id"]))
            else:      # the ship's own stop, out on the water
                self._add(Place(f"d:{path['id']}:{i}", "dock", name, q["map_id"], q["x"], q["y"], q["z"], tol,
                                ref=path["id"], exact=False))
        for i in stops:
            for j in stops:
                if i == j:
                    continue
                yd, jumps, delays, k = 0.0, 0, 0, i
                while k != j:
                    s, jm = step(k)
                    yd += s
                    jumps += jm
                    k = (k + 1) % n
                    if k != j:
                        delays += w[k]["delay"]
                secs = wait + yd / sp["boat_yd_s"] + delays + jumps * sp["map_change_s"] + sp["boat_overhead_s"]
                pens = self.cfg.get("boat_penalty_s") or {}
                pen = sum(v for v in (pens.get(str(path["id"])), pens.get(f"{path['id']}:{j}"))
                          if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0)
                self._edge(Edge("boat", f"d:{path['id']}:{i}", f"d:{path['id']}:{j}", secs, yd=yd,
                                info={"path": path["id"], "transport": t["name"], "wait_s": round(wait),
                                      "period_s": round(period), "map_changes": jumps,
                                      **({"penalty_s": float(pen)} if pen > 0 else {})}))

    def _link(self, i, ln, tol):
        if ln.get("faction", "both") not in (self.faction, "both"):
            return
        ends = []
        for side in ("a", "b"):
            e = ln[side]
            p = Place(f"l:{i}:{side}", "link", e.get("name") or f"{ln['name']} {side}", int(e["map"]),
                      float(e["x"]), float(e["y"]), float(e["z"]), float(e.get("tol", tol)), ref=i)
            self._add(p)
            ends.append(p.key)
        info = {"link": ln["name"], "type": ln.get("type", "link"), "how": ln.get("how", "")}
        self._edge(Edge("link", ends[0], ends[1], float(ln["seconds"]), info=info))
        if ln.get("both_ways", True):
            self._edge(Edge("link", ends[1], ends[0], float(ln["seconds"]), info=info))

    def find(self, query, kinds=("flight", "dock", "link")):
        """Places whose name contains the query (case-insensitive), flight points first."""
        q = query.lower()
        hits = [p for p in self.places.values() if p.kind in kinds and q in p.name.lower()]
        order = {k: i for i, k in enumerate(kinds)}
        return sorted(hits, key=lambda p: (order[p.kind], p.name))

    def map_id(self, text):
        """A map from its id or (part of) its name: 0, 1, 'Kalimdor', 'Eastern Kingdoms', 'ek'."""
        t = str(text).strip().lower()
        if t.lstrip("-").isdigit():
            if int(t) not in self.maps:
                raise ValueError(f"unknown map id {t}")
            return int(t)
        alias = {"ek": 0, "eastern": 0, "azeroth": 0, "kal": 1, "kalimdor": 1}
        if t in alias:
            return alias[t]
        hits = [m["id"] for m in self.maps.values() if t in m["name"].lower() or t in m["internal_name"].lower()]
        if len(hits) == 1:
            return hits[0]
        raise ValueError(f"unknown map {text!r}")


def load_data(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_links(path):
    p = Path(path)
    if not p.exists():
        return []
    raw = json.loads(p.read_text(encoding="utf-8"))
    return [ln for ln in raw.get("links", []) if isinstance(ln, dict) and ln.get("a") and ln.get("b")]
