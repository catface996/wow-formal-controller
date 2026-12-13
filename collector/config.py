"""collector/config.json: the five members, the poll period and the mob range.

poll_s / status_s / range_yd / bags_s / bags_low_free / quest_look_s / loot_window_s / quests_s / equip_s / skills_s
are re-read every round (a change applies without a restart); members, mcp_config,
exclusive_with and sightings_port (the sightings view, collector/sightings_http.py; 0 = no wide looks, no cache, no
page) are read once at start."""
import json
from pathlib import Path

CONFIG = Path(__file__).with_name("config.json")
# this machine's own settings (git-ignored; wow commander 2026-12-12): e.g. the MCP server names and mcp_config of a
# Linux host, exclusive_with [] where no old teamfight scripts exist. Layered over config.json (read_raw)
LOCAL_CONFIG = CONFIG.with_name("config.local.json")
SIGHTINGS_PORT = 8771   # the sightings page / API on 127.0.0.1
TUNABLES = {  # name: (default, lowest, highest), whole numbers
    "poll_s": (1, 1, 60),        # seconds between two rounds
    "status_s": (2, 1, 600),     # seconds between two status reads of one member (<= poll_s: every round)
    "range_yd": (100, 1, 500),   # mobs farther than this from every member are left out
    # bag space (user 2026-12-07: "只检查包裹是不是快满了", "剩4格子"): each member's inventory every bags_s
    # seconds (0 = never), one member a round, not while it fights; bags_low_free free slots or fewer = low
    "bags_s": (120, 0, 3600),   # 300 until 2026-12-13 (commander msg_32e795e65d63: the bag watch)
    "bags_low_free": (4, 0, 100),
    # quest givers and the hostile NPCs' early warning (Supervisor 2026-12-08): each member's NPC-only look at most
    # every quest_look_s seconds (0 = never), QUEST_PER_ROUND members a round, not while it fights
    "quest_look_s": (2, 0, 600),
    # loot+ phase 0 (docs/design-loot-plus-20261209.md 3.6, 4, 11.1 item 2; Supervisor msg_2dcfee364331): the corpse
    # window, loot_window_s seconds after the last fight sign while the whole party is out of it, the every-round look
    # without alive: true (0 = off); each member's quest_log / equipment / skills every quests_s / equip_s / skills_s
    # seconds (0 = never), one of them for one member a round at most, into data/party_items.json
    "loot_window_s": (0, 0, 600),
    "quests_s": (0, 0, 86400),
    "equip_s": (0, 0, 86400),
    "skills_s": (0, 0, 86400),
}


def whole(x, lo, hi):
    """x as a whole number within [lo, hi], or None when it is not a number."""
    if isinstance(x, bool):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return int(min(max(round(v), lo), hi))


def tunables(raw, current=None):
    """-> {poll_s, status_s, range_yd} from a parsed config; a missing or bad value keeps the current one."""
    out = {}
    for k, (default, lo, hi) in TUNABLES.items():
        keep = (current or {}).get(k, default)
        v = whole(raw.get(k), lo, hi) if k in raw else None
        out[k] = keep if v is None else v
    return out


def members_of(raw):
    """-> {name: {"server", "id"}} in config order. Raises ValueError on a bad list."""
    ms = raw.get("members")
    if not isinstance(ms, dict) or not ms:
        raise ValueError("config: 'members' must map each character name to {server, id}")
    out = {}
    for name, m in ms.items():
        if not isinstance(m, dict) or not m.get("server") or m.get("id") in (None, ""):
            raise ValueError(f"config: member {name!r} needs 'server' and 'id'")
        out[str(name)] = {"server": str(m["server"]), "id": str(m["id"])}
    if len({m["id"] for m in out.values()}) != len(out):
        raise ValueError("config: two members share one id")
    return out


def source_paths(path=CONFIG):
    """The files a config comes from: the canonical config.json also has its optional config.local.json."""
    path = Path(path)
    return (path, LOCAL_CONFIG) if path.resolve() == CONFIG.resolve() else (path,)


def _merge(base, over):
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(out.get(k), dict) and isinstance(v, dict) else v
    return out


def read_raw(path=CONFIG):
    """The parsed config: path's JSON object, with config.local.json layered over the canonical one (nested objects
    merged key by key, e.g. members.<name>.server; anything else replaced). A missing overlay is none. Raises
    OSError / ValueError when a file cannot be read or is not a JSON object."""
    paths = source_paths(path)
    raw = json.loads(Path(paths[0]).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("config: a JSON object is expected")
    for extra in paths[1:]:
        try:
            over = json.loads(Path(extra).read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        if not isinstance(over, dict):
            raise ValueError(f"{Path(extra).name}: a JSON object is expected")
        raw = _merge(raw, over)
    return raw


def load(path=CONFIG):
    """The whole config at start (read_raw: config.local.json over config.json). Raises OSError / ValueError when it
    is missing or invalid."""
    raw = read_raw(path)
    ex = raw.get("exclusive_with") or []
    port = whole(raw.get("sightings_port", SIGHTINGS_PORT), 0, 65535)
    return {**tunables(raw), "members": members_of(raw), "sightings_port": SIGHTINGS_PORT if port is None else port,
            "mcp_config": str(raw.get("mcp_config") or "~/.kiro/settings/mcp.json"),
            "exclusive_with": [str(p) for p in ex] if isinstance(ex, list) else []}
