"""The long move's real surroundings (engine.Walker's deps): the collector's snapshot and API, the game's MCP
servers, the route planner, the log file.

  view()            data/snapshot.json (members: pos, map, life, combat, attacked, flying, transport, swimming, hp %,
                    mana %, id) + module 2 through the collector's GET /api/party (main, travel state, retreat).
                    None when either cannot be read (the walker then waits).
  call(m, tool, a)  one MCP call for member m (its server from collector/config.json, one session each, reopened
                    once on a transport error). An isError answer, an {"ok": false} answer or an "ERR ..." text
                    raises GameError.
  plan(req)         route.service.RouteService.route (made on first use: it loads the client data and opens its own
                    path_plan sessions; its links are route/links.json plus longmove/links.json: the Deeprun Tram). req["avoid"] (flight node ids or name fragments the party has not discovered)
                    becomes route's "known": every flight node of the faction except those.
  clock()           time.time.
  load_nodes() / save_nodes(d)   what the walker learnt about the five's flight nodes, data/longmove/nodes.json.
  load_fights() / save_fights(s) the fight seconds of the last walk segments (the fight estimate),
                    data/longmove/fights.json.
  flight_masters(m) GET /api/sightings?role=flightmaster&near=m (what the five have seen in the last 10 minutes).
  log(e)            logs/longmove.jsonl, rotated like every module log (collector/logfile.py)."""
import http.client
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from collector import logfile, mcp, snapshot
from collector import config as collector_config

from .config import ROOT

API = "http://127.0.0.1:{port}"
HTTP_TIMEOUT_S = 1.5
RETRY_TOOLS = {"path_plan", "flight_map", "move_to", "follow", "look", "status"}   # safe to send twice; fly is not


class GameError(Exception):
    pass


def utc(ts=None):
    return datetime.fromtimestamp(time.time() if ts is None else ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-5] + "Z"


def member_view(m):
    m = m if isinstance(m, dict) else {}
    hp, pw = m.get("hp") or {}, m.get("power") or {}
    return {"id": m.get("id"), "pos": m.get("pos"), "map": m.get("map"), "zone": m.get("zone"), "life": m.get("life"),
            "combat": bool(m.get("combat")), "attacked": bool(m.get("attacked") or m.get("attackers")),
            "flying": bool(m.get("flying")), "transport": bool(m.get("transport")),
            "swimming": bool(m.get("swimming")), "hp_pct": hp.get("pct") if isinstance(hp, dict) else None,
            "mana_pct": pw.get("pct") if isinstance(pw, dict) and pw.get("type") == "mana" else None,
            "transports": [t for t in m.get("transports") or [] if isinstance(t, dict)]}


LINKS = ROOT / "longmove" / "links.json"


def make_route(links_path=LINKS):
    """route's planner with route's own links and the long move's (the tram)."""
    from route import config as route_config
    from route.service import RouteService
    from route.world import load_links
    rcfg = route_config.load()
    links = load_links(route_config.path_of(rcfg, "links")) + load_links(links_path)
    return RouteService(cfg=rcfg, links=links)


def known_without(nodes, faction, avoid):
    """-> (the ids of this faction's flight nodes except the avoided ones, the avoided names). avoid: ids or name
    fragments (any case); a fragment that names no node raises ValueError."""
    out, names = set(), []
    for a in avoid:
        if isinstance(a, int) and not isinstance(a, bool) or (isinstance(a, str) and a.strip().isdigit()):
            hit = [n for n in nodes if n["id"] == int(a)]
        else:
            q = str(a).strip().lower()
            hit = [n for n in nodes if q and q in n["name"].lower()]
        if not hit:
            raise ValueError(f"avoid: 没有叫 {a!r} 的飞行点")
        for n in hit:
            if n["id"] not in out:
                out.add(n["id"])
                if n["name"] not in names:
                    names.append(n["name"])
    known = sorted(n["id"] for n in nodes if n.get("faction") in (faction, "both") and n["id"] not in out)
    return known, names


def compose(rec, party, max_age_s):
    """The walker's view from a fresh snapshot record and /api/party, or None when module 2's output is missing or
    older than max_age_s (module 2 stopped: its main / travel / retreat would be frozen)."""
    if not isinstance(party, dict) or not party.get("ok"):
        return None
    age = party.get("age_s")
    if not isinstance(age, (int, float)) or age > max_age_s:
        return None
    return {"ts": float(rec.get("ts") or 0), "status_s": rec.get("status_s"),
            "members": {n: member_view(m) for n, m in (rec.get("members") or {}).items()},
            "main": party.get("main"), "travel": (party.get("travel") or {}).get("state"),
            "retreat": bool((party.get("retreat") or {}).get("on")),
            "retreat_why": (party.get("retreat") or {}).get("why")}


class Live:
    def __init__(self, cfg, collector_cfg_path=None, log_path=None, client_factory=None):
        self.cfg = cfg
        self.client_factory = client_factory or (lambda server: mcp.Client(server, self.mcp_config, timeout=5.0))
        ccfg = collector_config.load(collector_cfg_path) if collector_cfg_path else collector_config.load()
        self.members = {n: m["server"] for n, m in ccfg["members"].items()}
        self.mcp_config = ccfg.get("mcp_config") or str(mcp.DEFAULT_CONFIG)
        self.api = API.format(port=ccfg.get("sightings_port") or 8771)
        self.log_path = log_path or ROOT / "logs" / "longmove.jsonl"
        self.clients = {}
        self.locks = {n: threading.Lock() for n in self.members}
        self.route = None
        self.route_lock = threading.Lock()
        self.nodes_path = ROOT / "data" / "longmove" / "nodes.json"
        self.fights_path = ROOT / "data" / "longmove" / "fights.json"

    def clock(self):
        return time.time()

    @staticmethod
    def _read_json(path, kind):
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            return d if isinstance(d, kind) else kind()
        except (OSError, ValueError):
            return kind()

    @staticmethod
    def _write_json(path, d):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            pass

    def load_nodes(self):
        return self._read_json(self.nodes_path, dict)

    def save_nodes(self, d):
        self._write_json(self.nodes_path, d)

    def load_fights(self):
        return self._read_json(self.fights_path, list)

    def save_fights(self, samples):
        self._write_json(self.fights_path, samples)

    # --- reading -------------------------------------------------------------------------------------------------
    def _get(self, path, **q):
        url = self.api + path + ("?" + urllib.parse.urlencode(q) if q else "")
        with urllib.request.urlopen(url, timeout=HTTP_TIMEOUT_S) as r:
            return json.loads(r.read().decode("utf-8"))

    def view(self):
        rec = snapshot.read()
        if not rec or snapshot.is_stale(rec):
            return None
        try:
            party = self._get("/api/party")
        except (OSError, ValueError, http.client.HTTPException):
            return None
        return compose(rec, party, self.cfg["snapshot_max_age_s"])

    def flight_masters(self, member):
        r = self._get("/api/sightings", role="flightmaster", near=member, alive=1, limit=5)
        return [{"id": x.get("id"), "pos": x.get("pos"), "name": x.get("name"), "distance": x.get("distance")}
                for x in r.get("items") or []]

    # --- the game ------------------------------------------------------------------------------------------------
    def call(self, member, tool, **args):
        if member not in self.members:
            raise GameError(f"unknown member {member}")
        with self.locks[member]:
            for attempt in (1, 2):
                c = self.clients.get(member)
                try:
                    if c is None:
                        c = self.clients[member] = self.client_factory(self.members[member])
                    out = c.call(tool, **args)
                    break
                except mcp.ToolError as e:
                    raise GameError(str(e)) from None
                except (mcp.McpError, OSError, ValueError, http.client.HTTPException) as e:
                    self.clients.pop(member, None)
                    if c is not None:
                        mcp.discard(c)
                    # a fly whose answer was lost may have started the flight: never sent twice
                    if attempt == 2 or tool not in RETRY_TOOLS:
                        raise GameError(f"{member} {tool}: {str(e)[:160]}") from None
        if isinstance(out, dict) and out.get("ok") is False:
            raise GameError(f"{tool}: {str(out.get('error') or out)[:200]}")
        if isinstance(out, str) and out.strip().upper().startswith("ERR"):
            raise GameError(f"{tool}: {out.strip()[:200]}")
        return out

    def plan(self, req):
        """route's plan. req["walk_yd_s"] (the walker's walk_cost): route's run speed for this plan only, so its walks
        cost what they really take and flights win where they save time; route's own speed is back afterwards."""
        with self.route_lock:
            if self.route is None:
                self.route = make_route()
        req = dict(req)
        avoid = req.pop("avoid", None)
        walk = req.pop("walk_yd_s", None)
        note = None
        if avoid:
            try:
                req["known"], names = known_without(self.route.data["flight_nodes"], self.route.cfg["faction"], avoid)
            except ValueError as e:
                return {"ok": False, "error": str(e)}
            note = "按避开这些飞行点规划（其余的当作五个人都开过）：" + "、".join(names)
        speeds = self.route.cfg["speeds"]
        with self.route_lock:              # one plan at a time: the speed belongs to this request
            own = speeds["run_yd_s"]
            if isinstance(walk, (int, float)) and not isinstance(walk, bool) and 0.5 <= walk <= own:
                speeds["run_yd_s"] = float(walk)
            try:
                out = self.route.route(req)
            finally:
                speeds["run_yd_s"] = own
        if note and isinstance(out, dict):
            out.setdefault("warnings", []).insert(0, note)
        return out

    def log(self, e):
        logfile.append(self.log_path, json.dumps({"t": utc(), **{k: v for k, v in e.items() if k != "t"}},
                                                 ensure_ascii=False))

    def close(self):
        for c in list(self.clients.values()):
            mcp.discard(c)
        self.clients.clear()
