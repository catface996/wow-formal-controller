"""common/config.json: the lead order, the main hold time, the queue settings and the travel hold. Re-read on change."""
import json
from pathlib import Path

from . import trail

CONFIG = Path(__file__).with_name("config.json")
LEAD_ORDER = ["Owentank", "Owenlight", "Owenblade"]
NUMBERS = {  # name: (default, lowest, highest, whole number)
    "main_hold_s": (6.0, 0.0, 600.0, False),              # an unreadable lead member stays eligible this long
    "hp_rate_window_s": (4.0, 1.0, 60.0, False),          # hp loss per second is measured over this many seconds
    "trail_same_yd": (trail.SAME_YD, 0.0, 50.0, False),   # within this (3D) of the most recent coordinate: a repeat
    "trail_climb_yd": (trail.CLIMB_YD, 0.5, 50.0, False),  # ... unless it is more than this above / below it
    "trail_return_yd": (trail.RETURN_YD, 0.0, 50.0, False),  # back this near an older point (flat): an out-and-back, 0 off
    "trail_max_points": (trail.MAX_POINTS, 2, 10000, True),
    "trail_jump_yd": (trail.JUMP_YD, 5.0, 5000.0, False),  # neighbouring points farther apart: a break in the path
    # travelling, hold fire (travel.py, user 2026-12-06): an attacked member below this hp % -> the party fights
    "travel_hold_hp_pct": (50.0, 0.0, 100.0, False),
    # this many different mobs on the party -> it fights (1: any mob, the hold is off)
    "travel_max_attackers": (3, 1, 40, True),
    # 1: hold fire while travelling inside instances too (0, default: open world only; no leash in dungeons)
    "travel_hold_in_instances": (0, 0, 1, True),
}


def number(x, lo, hi, whole=False):
    if isinstance(x, bool):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    v = min(max(v, lo), hi)
    return int(round(v)) if whole else v


def defaults():
    return {"lead_order": list(LEAD_ORDER), **{k: d for k, (d, _, _, _) in NUMBERS.items()}}


def parse(raw, current=None):
    """-> the settings; a missing or bad value keeps the current one."""
    out = dict(current or defaults())
    lo = raw.get("lead_order")
    if isinstance(lo, list) and lo and all(isinstance(x, str) and x for x in lo) and len(set(lo)) == len(lo):
        out["lead_order"] = list(lo)
    for k, (_, a, b, whole) in NUMBERS.items():
        v = number(raw.get(k), a, b, whole) if k in raw else None
        if v is not None:
            out[k] = v
    return out


def load(path=CONFIG):
    """-> the settings; defaults when the file is missing. Raises ValueError when it is not a JSON object."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return defaults()
    if not isinstance(raw, dict):
        raise ValueError("config: a JSON object is expected")
    return parse(raw)
