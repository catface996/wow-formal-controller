"""python -m route <command>   (run from the project root)

  plan  --from P --to P [--char NAME] [--no-verify] [--hearth] [--known 2,4,26] [--faction alliance|horde]
        [--max-walk YD] [--fresh] [--json] [--detail] [--server [URL]]
  serve [--port N]                      keep everything in memory, answer POST /plan on 127.0.0.1
  nodes [TEXT] [--map M] [--faction F]  list flight points / docks / links (to find a name or coordinates)
  cache [--clear]                       the path_plan verdicts remembered so far

A point P is  <map>:x,y,z  (map = 0 / 1 / ek / kalimdor / a map name),  node:<name part>  (a flight point, dock or
link), or  char:<name>  / @<name>  (where that character stands now)."""
import argparse
import json
import os
import sys
import urllib.request

from . import config as route_config

KIND = {"walk": "步行", "fly": "飞行", "boat": "坐船", "link": "连接", "hearth": "炉石"}
CHECK = {"verified": "已验证", "connected": "可达(连通)", "portal": "需穿传送门", "likely": "大概率可达",
         "unreachable": "不可达", "unknown": "未能验证", "unchecked": "未验证"}


def mmss(s):
    s = int(round(s))
    return f"{s // 60}分{s % 60:02d}秒" if s >= 60 else f"{s}秒"


def money(c):
    if not c:
        return ""
    g, s, cu = c // 10000, c // 100 % 100, c % 100
    return "".join(f"{v}{u}" for v, u in ((g, "金"), (s, "银"), (cu, "铜")) if v)


def where(p):
    x, y, z = p["pos"]
    return f"{p['name']} [{p['map']}: {x:.1f}, {y:.1f}, {z:.1f}]"


def text(ans, detail=False):
    if not ans.get("ok"):
        lines = [f"没有路线：{ans.get('error')}"]
        for v in ans.get("unreachable", []):
            lines.append(f"  不可达：{v.get('walk', '')}  （{v.get('detail', '')}）")
    else:
        segs = ans["segments"]
        checked = sum(1 for s in segs if s["kind"] == "walk" and s["check"].get("state") in ("verified", "connected"))
        walks = sum(1 for s in segs if s["kind"] == "walk")
        lines = [f"{where(ans['from'])}  →  {where(ans['to'])}",
                 f"共 {len(segs)} 段，预计 {mmss(ans['total_s'])}" + (f"，花费 {money(ans['copper'])}" if ans["copper"] else "")
                 + (f"；步行 {walks} 段，确认可达 {checked} 段" if ans.get("verified") else "；未做 path_plan 验证")]
        for s in segs:
            head = f"{s['n']}. {KIND.get(s['kind'], s['kind'])}  {s['from']['name']} → {s['to']['name']}"
            meta = [mmss(s["seconds"])]
            if s["yd"]:
                meta.append(f"{s['yd']} 码")
            if s["copper"]:
                meta.append(money(s["copper"]))
            if s["kind"] == "walk":
                c = s["check"]
                st = CHECK.get(c.get("state"), c.get("state"))
                by = f"，{c['probe']}" if c.get("probe") else ""
                meta.append(f"{'实测' if s['basis'] in ('verified', 'likely') else '估算'}距离；{st}{by}")
            lines.append(f"{head}   （{'，'.join(meta)}）")
            tx, ty, tz = s["to"]["pos"]
            lines.append(f"     终点坐标 {tx:.1f}, {ty:.1f}, {tz:.1f}")
            lines.append(f"     做法：{s['how']}")
            if detail and s["kind"] == "walk":
                c = s["check"]
                if c.get("detail"):
                    lines.append(f"     验证：{c['detail']}")
                if c.get("checkpoints"):
                    cps = c["checkpoints"]
                    step = max(1, len(cps) // 12)
                    pick = cps[::step] + ([cps[-1]] if (len(cps) - 1) % step else [])
                    lines.append("     路点：" + "  ".join(f"({x},{y},{z})" for x, y, z in pick))
    for w in ans.get("warnings", []):
        lines.append(f"注意：{w}")
    lines.append(f"（耗时 {ans.get('elapsed_ms')} ms，path_plan/status 调用 {ans.get('path_plan_calls')} 次"
                 + (f"，规划 {ans['rounds']} 轮" if ans.get("rounds") else "") + "）")
    return "\n".join(lines)


def request_of(args):
    req = {"from": args.src, "to": args.dst, "verify": not args.no_verify, "hearth": args.hearth,
           "fresh": args.fresh}
    if args.char:
        req["char"] = args.char
    if args.faction:
        req["faction"] = args.faction
    if args.known:
        req["known"] = [int(v) for v in args.known.replace(" ", "").split(",") if v]
    if args.max_walk is not None:
        req["max_walk_yd"] = None if args.max_walk <= 0 else args.max_walk
    return req


def post(url, req):
    data = json.dumps(req).encode("utf-8")
    r = urllib.request.Request(url.rstrip("/") + "/plan", data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=180) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cfg = route_config.load()
    ap = argparse.ArgumentParser(prog="python -m route", description="WoW 1.12.1 route planner (flight, boats, walks "
                                 "checked with path_plan).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="plan one route")
    p.add_argument("--from", dest="src", required=True)
    p.add_argument("--to", dest="dst", required=True)
    p.add_argument("--char", help="whose discovered flight points / hearthstone to use (default: the char in --from)")
    p.add_argument("--no-verify", action="store_true", help="graph only, no path_plan calls")
    p.add_argument("--hearth", action="store_true", help="allow the hearthstone (needs a character)")
    p.add_argument("--known", help="discovered flight node ids, comma separated (overrides config known_nodes)")
    p.add_argument("--faction", choices=("alliance", "horde"))
    p.add_argument("--max-walk", type=float, help="longest straight-line walk in yd (0 = no limit)")
    p.add_argument("--fresh", action="store_true", help="ignore the remembered path_plan verdicts")
    p.add_argument("--json", action="store_true", help="print the whole answer as JSON")
    p.add_argument("--detail", action="store_true", help="also print how each walk was checked and its waypoints")
    p.add_argument("--server", nargs="?", const=f"http://127.0.0.1:{cfg['port']}",
                   help="ask a running `python -m route serve` instead of loading here")
    s = sub.add_parser("serve", help="keep the data in memory and answer POST /plan")
    s.add_argument("--port", type=int, default=cfg["port"])
    n = sub.add_parser("nodes", help="list places")
    n.add_argument("query", nargs="?", default="")
    n.add_argument("--map")
    n.add_argument("--faction", choices=("alliance", "horde"))
    c = sub.add_parser("cache", help="show or clear the path_plan verdict cache")
    c.add_argument("--clear", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "plan":
        req = request_of(args)
        if args.server:
            try:
                ans = post(args.server, req)
            except OSError as e:
                print(f"route server {args.server} not answering: {e}", file=sys.stderr)
                return 2
        else:
            from .service import RouteService
            ans = RouteService(cfg).route(req)
        if not args.json and not args.detail:
            for sg in ans.get("segments", []):
                sg.get("check", {}).pop("checkpoints", None)
        print(json.dumps(ans, ensure_ascii=False, indent=1) if args.json else text(ans, args.detail))
        return 0 if ans.get("ok") else 1

    if args.cmd == "serve":
        from .service import RouteService, make_server
        svc = RouteService(cfg)
        w = svc.world()
        srv = make_server(svc, args.port)
        print(f"route serve: 127.0.0.1:{args.port}, {len(w.places)} places, {sum(len(v) for v in w.out.values())} "
              f"edges ({w.faction}), pid {os.getpid()}; POST /plan, GET /health; Ctrl+C to stop", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0

    if args.cmd == "nodes":
        from .world import World, load_data, load_links
        w = World(load_data(route_config.path_of(cfg, "data")), dict(cfg, faction=args.faction or cfg["faction"]),
                  load_links(route_config.path_of(cfg, "links")))
        mid = w.map_id(args.map) if args.map else None
        rows = [pl for pl in (w.find(args.query) if args.query else w.places.values()) if mid is None or pl.map_id == mid]
        for pl in sorted(rows, key=lambda q: (q.map_id, q.kind, q.name)):
            ref = f"node={pl.ref}" if pl.kind == "flight" else f"path={pl.ref}" if pl.kind == "dock" else ""
            print(f"{pl.kind:6} {pl.map_id:>3}:{pl.x:.1f},{pl.y:.1f},{pl.z:.1f}  {pl.name}  {ref}")
        print(f"({len(rows)} places, faction {w.faction})")
        return 0

    if args.cmd == "cache":
        from .verify import EdgeCache
        ec = EdgeCache(route_config.path_of(cfg, "cache"))
        if args.clear:
            ec.clear()
            print("cleared")
        else:
            from collections import Counter
            print(json.dumps({"edges": len(ec.items), "states": Counter(v.get("state") for v in ec.items.values())},
                             ensure_ascii=False))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
