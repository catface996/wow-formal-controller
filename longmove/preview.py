"""Trip preview (wow commander 2026-12-13 msg_ca18b11a0fe1: compare candidate zones' trips before going; POST
/api/longmove/start sets off at once). Read-only and no game call: route's graph (flight nodes, ships, links.json:
route's and the long move's, portals and the tram included) with verify off, the flight nodes all five have
(data/longmove/nodes.json, as a start plans with known_nodes_only), and on each walk's straight line the kept no-go
zones (data/longmove/zones.json + zones_seed.json) and the water memory (data/longmove/water.json). Nothing moves.

  python3 -m longmove.preview --from "0:-11625,-45,15" --to "1:-6225,-3865,-58" [--to node:Stonard ...]
                              [--avoid Booty] [--allow Gadgetzan] [--json]
  GET /api/longmove/preview?from=0:-11625,-45,15&to=1:-6225,-3865,-58   (the service, after its next restart)

from / to: "<map>:x,y,z" or "node:<name>" (a character's position needs a game read: give its coordinates). Times are
route's (its run speed, the flights' own times, the ships' waits), without the long move's fight allowance; the walks
are straight-line estimates (path_plan checks them when the move walks), so a zone or water named on a walk is where
its straight line passes, and the move goes round it as it walks (zones.detour_line; water: water_detour)."""
import argparse
import json
import sys
import threading
from pathlib import Path

from . import config, water, zones
from .engine import KIND_ZH, point_of
from .live import ROOT, known_only, make_route

NODES = ROOT / "data" / "longmove" / "nodes.json"
ZONES = ROOT / "data" / "longmove" / "zones.json"
WATER = ROOT / "data" / "longmove" / "water.json"

_svc, _lock = None, threading.Lock()


class NoGame:
    """route's prober for a preview: any game read is a mistake (verify is off and no character is named)."""
    calls = 0

    def positions(self):
        return {}

    def __getattr__(self, name):
        raise RuntimeError(f"preview makes no game call ({name})")


def service():
    """route's planner with the long move's links, made once (its data loads in about a second)."""
    global _svc
    with _lock:
        if _svc is None:
            svc = make_route()
            svc.prober = NoGame()
            _svc = svc
        return _svc


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def usable_nodes(raw):
    """nodes.json -> (the nodes every member is known to have, every node someone is known to lack)."""
    disc = (raw or {}).get("discovered") or {}
    sets = [set(v) for v in disc.values() if isinstance(v, list)]
    lack = set().union(*[set(v) for v in ((raw or {}).get("undiscovered") or {}).values() if isinstance(v, list)]) \
        if (raw or {}).get("undiscovered") else set()
    return (sorted(set.intersection(*sets)) if sets else []), sorted(lack)


def preview(frm, to, avoid=None, allow=None, cfg=None, svc=None, nodes=None, zone_store=None, water_mem=None,
            max_walk_yd=None, alternative=True):
    """-> {"ok", "from", "to", "total_s", "segments": [{n, kind, kind_zh, from, to, seconds, yd, copper, zones,
    water}], "warnings"} or {"ok": false, "error"}."""
    for p in (frm, to):
        if str(p or "").startswith(("char:", "@")):
            return {"ok": False, "error": "预览不读游戏：起点 / 终点写坐标（<地图>:x,y,z）或 node:<名字>"}
    if not frm or not to:
        return {"ok": False, "error": "from 和 to 都要写"}
    cfg = cfg or config.load()[0]
    svc = svc or service()
    req = {"from": frm, "to": to, "verify": False}
    if max_walk_yd:
        req["max_walk_yd"] = float(max_walk_yd)
    warns = []
    if cfg["known_nodes_only"]:
        disc, lack = usable_nodes(_read(NODES) if nodes is None else nodes)
        start = point_of(frm)
        try:
            known, note = known_only(svc.data["flight_nodes"], svc.cfg["faction"], disc, allow,
                                     list(avoid or []) + lack, start, cfg["depart_new_yd"])
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        req["known"] = known
        warns.append(note)
    out = svc.route(req)
    if not out.get("ok"):
        return {"ok": False, "error": out.get("error") or "没有路线", "warnings": warns + list(out.get("warnings") or [])}
    zs = zone_store if zone_store is not None else zones.Store(ZONES)
    wm = water_mem if water_mem is not None else water.Memory(_read(WATER))
    segs = []
    for s in out.get("segments") or []:
        a, b = (s.get("from") or {}), (s.get("to") or {})
        row = {"n": s.get("n"), "kind": s.get("kind"), "kind_zh": KIND_ZH.get(s.get("kind"), s.get("kind")),
               "from": a.get("name"), "from_pos": a.get("pos"), "to": b.get("name"), "to_pos": b.get("pos"),
               "map": b.get("map", a.get("map")), "seconds": s.get("seconds"), "yd": s.get("yd"),
               "copper": s.get("copper"), "zones": [], "water": []}
        info = s.get("info") or {}
        if s.get("kind") == "link" and info.get("type"):
            row["kind_zh"] = {"portal": "传送门", "teleport": "传送门"}.get(info["type"], row["kind_zh"])
        if s.get("kind") == "walk" and a.get("pos") and b.get("pos"):
            line = [list(a["pos"]), list(b["pos"])]
            for z in zones.line_hits(line[0], line[1], zs.on(row["map"])):
                row["zones"].append(zones.label(z))
            for h in wm.hits(row["map"], [line], cfg["water_route_yd"]):
                row["water"].append({"id": h["id"], "at": h["at"], "yd": h["yd"]})
        segs.append(row)
    total = out.get("total_s")
    ans = {"ok": True, "from": frm, "to": to, "total_s": total, "copper": out.get("copper"), "segments": segs,
           "warnings": warns + list(out.get("warnings") or [])}
    # what the move falls back to when its longest walk's path_plan cannot get there (engine._walk_fallback, wow
    # commander msg_e419e2e5559b: 80 % of that walk's length at most)
    walks = [((x["from_pos"][0] - x["to_pos"][0]) ** 2 + (x["from_pos"][1] - x["to_pos"][1]) ** 2) ** 0.5
             for x in segs if x["kind"] == "walk" and x.get("from_pos") and x.get("to_pos")]   # straight, 2-D
    if alternative and walks and max(walks) >= cfg["walk_fallback_min_yd"] and \
            not any(x["kind"] in ("fly", "boat", "link") for x in segs):
        alt = preview(frm, to, avoid, allow, cfg, svc, nodes, zs, wm, max_walk_yd=0.8 * max(walks), alternative=False)
        if alt.get("ok") and any(x["kind"] in ("fly", "boat", "link") for x in alt["segments"]):
            ans["fallback"] = {k: alt[k] for k in ("total_s", "segments")}
    return ans


def text(p):
    if not p.get("ok"):
        return f"没有路线：{p.get('error')}"
    t = p["total_s"] or 0
    lines = [f"{p['from']} → {p['to']}：约 {t // 60:.0f} 分 {t % 60:.0f} 秒，{len(p['segments'])} 段"
             + (f"，花费 {p['copper'] / 100:g} 银" if p.get("copper") else "")]
    for s in p["segments"]:
        extra = ""
        if s["zones"]:
            extra += f"；直线穿过禁行区 {'、'.join(s['zones'])}（走时绕开）"
        if s["water"]:
            extra += "；直线经过水下记忆 " + "、".join(f"第 {w['id']} 处（{w['yd']} 码）" for w in s["water"]) + "（走时绕开）"
        lines.append(f"  {s['n']}. {s['kind_zh']} {s['from']} → {s['to']}：约 {(s['seconds'] or 0) / 60:.1f} 分钟"
                     + (f"，{s['yd']} 码" if s.get("yd") else "") + extra)
    fb = p.get("fallback")
    if fb:
        t2 = fb["total_s"] or 0
        lines.append(f"  步行走不通时 longmove 会改走（约 {t2 // 60:.0f} 分 {t2 % 60:.0f} 秒）："
                     + " → ".join(f"{s['kind_zh']} {s['to']}" for s in fb["segments"]))
    for w in p.get("warnings") or []:
        lines.append(f"  注意：{w}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m longmove.preview", description=__doc__.split("\n\n")[0])
    ap.add_argument("--from", dest="frm", required=True, help="<地图>:x,y,z 或 node:<名字>")
    ap.add_argument("--to", action="append", required=True, help="可以写多次，逐个比较")
    ap.add_argument("--avoid", action="append", default=[], help="不飞的飞行点（id 或名字片段）")
    ap.add_argument("--allow", action="append", default=[], help="当作五人都开过的飞行点")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    got = [preview(a.frm, t, a.avoid, a.allow) for t in a.to]
    if a.json:
        print(json.dumps(got if len(got) > 1 else got[0], ensure_ascii=False, indent=1))
    else:
        print("\n\n".join(text(p) for p in got))
        if len(got) > 1:
            ok = sorted((p for p in got if p.get("ok")), key=lambda p: p["total_s"] or 0)
            print("\n按时间：" + " < ".join(f"{p['to']}（{(p['total_s'] or 0) / 60:.0f} 分钟）" for p in ok))
    return 0 if all(p.get("ok") for p in got) else 1


if __name__ == "__main__":
    sys.exit(main())
