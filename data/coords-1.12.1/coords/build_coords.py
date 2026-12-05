"""从 1.12.1 客户端 DBC 整理坐标数据。

用法：python3 -I coords/build_coords.py
输入：coords/dbc/*.dbc（按 patch-2 > patch > dbc 优先级从 MPQ 提取）
输出：coords/out/ 下的 JSON 和 CSV，说明见 coords/README.md
"""
import csv
import json
import math
import struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
DBC = HERE / "dbc"
OUT = HERE / "out"

INSTANCE_TYPE = {0: "world", 1: "dungeon", 2: "raid", 3: "battleground"}
# TaxiNodes 第 14 列是部落坐骑、第 15 列是联盟坐骑（creature 模板 id）。
# 部落：2224 双足飞龙、3574 蝙蝠（幽暗城一带）；联盟：541 狮鹫、3837 角鹰兽（卡利姆多）。
# 其他值（308、15665、17660，或坐骑放错了列）是未启用的测试节点。
HORDE_MOUNTS = {2224, 3574}
ALLIANCE_MOUNTS = {541, 3837}
TEAM = {0: "contested", 2: "alliance", 4: "horde", 6: "sanctuary"}


def load(name):
    b = (DBC / f"{name}.dbc").read_bytes()
    if b[:4] != b"WDBC":
        raise ValueError(f"{name}.dbc is not a WDBC file")
    count, fields, size, _ = struct.unpack("<4I", b[4:20])
    if size != fields * 4:
        raise ValueError(f"{name}.dbc: record size {size} != {fields} x 4")
    strings = b[20 + count * size:]
    rows = []
    for i in range(count):
        raw = b[20 + i * size:20 + (i + 1) * size]
        rows.append((struct.unpack(f"<{fields}I", raw), struct.unpack(f"<{fields}f", raw)))

    def text(offset):
        if offset <= 0 or offset >= len(strings):
            return ""
        return strings[offset:strings.index(b"\0", offset)].decode("utf-8", "replace")

    return rows, text


def r1(v):
    return round(v, 2)


def maps():
    rows, text = load("Map")
    return {u[0]: {"id": u[0], "internal_name": text(u[1]), "name": text(u[4]),
                   "type": INSTANCE_TYPE.get(u[2], str(u[2]))} for u, _ in rows}


def areas():
    rows, text = load("AreaTable")
    return {u[0]: {"id": u[0], "map_id": u[1], "parent_zone_id": u[2], "name": text(u[11]),
                   "team": TEAM.get(u[20], str(u[20]))} for u, _ in rows}


def zone_bounds(map_names, area_names):
    rows, text = load("WorldMapArea")
    out = []
    for u, f in rows:
        out.append({"id": u[0], "map_id": u[1], "map": map_names.get(u[1], ""), "area_id": u[2],
                    "zone": area_names.get(u[2], "") or text(u[3]), "internal_name": text(u[3]),
                    # 世界坐标：x 向北、y 向西。left/right 是 y 的范围，top/bottom 是 x 的范围
                    "y_left": r1(f[4]), "y_right": r1(f[5]), "x_top": r1(f[6]), "x_bottom": r1(f[7])})
    return out


def locate(bounds, map_id, x, y, hint=""):
    """坐标所在区域和地图百分比，返回 (区域名, 百分比 x, 百分比 y, 来源)。

    区域地图的矩形互相重叠（比如费伍德的矩形盖住了奥伯丁），只看矩形会认错区域。
    名称里带区域名时（"Auberdine, Darkshore"、"Mulgore, Red Cloud Mesa"）以名称为准，
    来源记为 name；否则只能在重叠的矩形里猜，来源记为 bounds_guess，并列出所有候选。
    """
    hits = [z for z in bounds if z["map_id"] == map_id and z["area_id"] != 0
            and z["x_bottom"] <= x <= z["x_top"] and z["y_right"] <= y <= z["y_left"]]
    if not hits:
        return "", None, None, "none", []
    named = [z for z in hits if z["zone"] and z["zone"].lower() in hint.lower()]
    if named:
        z, source = max(named, key=lambda z: len(z["zone"])), "name"
    else:
        z = min(hits, key=lambda z: (z["x_top"] - z["x_bottom"]) * (z["y_left"] - z["y_right"]))
        source = "bounds_guess" if len(hits) > 1 else "bounds"
    px = (z["y_left"] - y) / (z["y_left"] - z["y_right"]) * 100
    py = (z["x_top"] - x) / (z["x_top"] - z["x_bottom"]) * 100
    return z["zone"], round(px, 1), round(py, 1), source, sorted(h["zone"] for h in hits)


def main():
    OUT.mkdir(exist_ok=True)
    m = maps()
    a = areas()
    map_names = {k: v["name"] for k, v in m.items()}
    area_names = {k: v["name"] for k, v in a.items()}
    for v in a.values():
        v["map"] = map_names.get(v["map_id"], "")
        v["parent_zone"] = area_names.get(v["parent_zone_id"], "")
    bounds = zone_bounds(map_names, area_names)

    rows, text = load("TaxiNodes")
    nodes = []
    for u, f in rows:
        zone, px, py, src, cands = locate(bounds, u[1], f[2], f[3], text(u[5]))
        sides = ({"horde"} if u[14] in HORDE_MOUNTS else set()) | ({"alliance"} if u[15] in ALLIANCE_MOUNTS else set())
        faction = "both" if len(sides) == 2 else sides.pop() if sides else "none"
        nodes.append({"id": u[0], "name": text(u[5]), "map_id": u[1], "map": map_names.get(u[1], ""),
                      "x": r1(f[2]), "y": r1(f[3]), "z": r1(f[4]), "zone": zone, "zone_source": src,
                      "zone_candidates": "|".join(cands), "map_x_pct": px, "map_y_pct": py,
                      "faction": faction})
    node_by_id = {n["id"]: n for n in nodes}

    rows, _ = load("TaxiPathNode")
    points = {}
    for u, f in rows:
        points.setdefault(u[1], []).append({"index": u[2], "map_id": u[3], "x": r1(f[4]), "y": r1(f[5]),
                                            "z": r1(f[6]), "flags": u[7], "delay": u[8]})
    rows, _ = load("TaxiPath")
    paths = []
    for u, _f in rows:
        pts = sorted(points.get(u[0], []), key=lambda p: p["index"])
        length = sum(math.dist((p["x"], p["y"], p["z"]), (q["x"], q["y"], q["z"]))
                     for p, q in zip(pts, pts[1:]) if p["map_id"] == q["map_id"])
        names = node_by_id.get(u[1], {}).get("name", "") + node_by_id.get(u[2], {}).get("name", "")
        sides = {node_by_id.get(u[1], {}).get("faction"), node_by_id.get(u[2], {}).get("faction")}
        # 船、飞艇和测试用的航线也存在 TaxiPath 里，起点不在飞行点上，不能当飞行路线用
        kind = ("transport" if "Transport" in names else "special" if "Generic" in names or "none" in sides
                or not pts else "flight")
        paths.append({"id": u[0], "kind": kind, "from_id": u[1], "from": node_by_id.get(u[1], {}).get("name", ""),
                      "to_id": u[2], "to": node_by_id.get(u[2], {}).get("name", ""), "price_copper": u[3],
                      "length_yd": round(length, 1), "waypoint_count": len(pts), "waypoints": pts})

    rows, text = load("WorldSafeLocs")
    graveyards = []
    for u, f in rows:
        zone, px, py, src, cands = locate(bounds, u[1], f[2], f[3], text(u[5]))
        graveyards.append({"id": u[0], "name": text(u[5]), "map_id": u[1], "map": map_names.get(u[1], ""),
                           "x": r1(f[2]), "y": r1(f[3]), "z": r1(f[4]), "zone": zone, "zone_source": src,
                           "zone_candidates": "|".join(cands), "map_x_pct": px, "map_y_pct": py})

    rows, _ = load("AreaTrigger")
    triggers = []
    for u, f in rows:
        zone, _, _, src, cands = locate(bounds, u[1], f[2], f[3])
        triggers.append({"id": u[0], "map_id": u[1], "map": map_names.get(u[1], ""), "x": r1(f[2]),
                         "y": r1(f[3]), "z": r1(f[4]), "radius": r1(f[5]), "box_x": r1(f[6]),
                         "box_y": r1(f[7]), "box_z": r1(f[8]), "box_o": r1(f[9]), "zone": zone,
                         "zone_source": src, "zone_candidates": "|".join(cands)})

    data = {
        "source": "WoW 1.12.1 client DBC (patch-2.MPQ > patch.MPQ > dbc.MPQ)",
        "coordinate_system": "world coords: x = north, y = west, z = up; map_*_pct = in-game map percent (0-100)",
        "maps": list(m.values()), "areas": list(a.values()), "zone_bounds": bounds,
        "flight_nodes": nodes, "flight_paths": paths, "graveyards": graveyards, "area_triggers": triggers,
    }
    (OUT / "coords.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))
    for key, rows_ in data.items():
        if not isinstance(rows_, list):
            continue
        flat = [{k: v for k, v in r.items() if k != "waypoints"} for r in rows_]
        with open(OUT / f"{key}.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(flat[0].keys()))
            w.writeheader()
            w.writerows(flat)
    with open(OUT / "flight_path_waypoints.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["path_id", "from", "to", "index", "map_id", "x", "y", "z", "flags", "delay"])
        for p in paths:
            for q in p["waypoints"]:
                w.writerow([p["id"], p["from"], p["to"], q["index"], q["map_id"], q["x"], q["y"], q["z"],
                            q["flags"], q["delay"]])
    print(json.dumps({k: len(v) for k, v in data.items() if isinstance(v, list)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
