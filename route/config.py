"""route/config.json, with defaults for anything missing. Paths in it are relative to the project root."""
import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path(__file__).with_name("config.json")

DEFAULTS = {
    "data": "data/coords-1.12.1/coords/out/coords.json",
    "links": "route/links.json",
    "cache": "data/route/verify_cache.json",
    "members_from": "collector/config.json",
    "faction": "alliance",
    "port": 8770,
    "speeds": {"run_yd_s": 7.0, "walk_detour": 1.3, "flight_yd_s": 30.0, "flight_overhead_s": 15,
               "boat_yd_s": 30.0, "boat_overhead_s": 10, "boat_wait_s": None, "map_change_s": 10, "hearth_s": 30},
    "tolerance_yd": {"point": 5, "flight": 10, "dock": 40, "link": 8},
    "dock_max_dz": 15,
    "max_walk_yd": 3000,
    "max_rounds": 12,
    "parallel": 8,
    "sessions_per_member": 4,
    "plan_timeout_s": 15,
    "snapshot_max_age_s": 10,
    "known_nodes": {},
    "dock_points": {},
    "transports": {},
    # wow commander msg_83ec6073f7f4: extra planning cost (seconds, added to the cost only, not to the time shown) of a
    # ship's legs: "<path>" every leg of it, "<path>:<stop>" the legs that land at that stop. 295:7 lands at Menethil's
    # Auberdine berth, under the hull (Owenheal 17.7 s of air, 2026-12-14 08:19); 800 s: the Theramore ship and a
    # flight (+711 s shown) win the direct Auberdine -> Menethil crossing too (review-penalty 3/4)
    "boat_penalty_s": {"295:7": 800},
}


def merged(raw, base=DEFAULTS):
    out = copy.deepcopy(base)
    for k, v in (raw or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k not in ("known_nodes", "transports",
                                                                              "dock_points"):
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    if out["faction"] not in ("alliance", "horde"):
        raise ValueError("config: faction must be alliance or horde")
    return out


def load(path=CONFIG):
    p = Path(path)
    raw = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    return merged(raw)


def path_of(cfg, key):
    p = Path(cfg[key])
    return p if p.is_absolute() else ROOT / p


def members(cfg):
    """-> ({name: server}, mcp_config path) from the collector's config (the five characters and their servers)."""
    from collector import config as collector_config   # its config.local.json too (wow commander 2026-12-12)
    raw = collector_config.read_raw(path_of(cfg, "members_from"))
    ms = {name: m["server"] for name, m in (raw.get("members") or {}).items() if isinstance(m, dict) and m.get("server")}
    return ms, str(Path(raw.get("mcp_config") or "~/.kiro/settings/mcp.json").expanduser())

