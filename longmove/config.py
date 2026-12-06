"""longmove/config.json: every key optional, defaults below. A bad value falls back to its default (logged)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = Path(__file__).resolve().parent / "config.json"

DEFAULTS = {
    "port": 8772,              # 127.0.0.1 only
    "tick_s": 1.0,             # one decision a second (the collector reads every second)
    "step_yd": 40.0,           # a move_to goes this far ahead along the path (a fight stops the main within ~6 s)
    "swim_step_yd": 8.0,       # shorter steps while the main swims (navmesh holes at the shore)
    "reach_yd": 6.0,           # the main this close to its step point: the next one is sent
    "resend_s": 2.0,           # the main stopped this long short of its step point: the step is sent again
    "stuck_yd": 2.0,           # the main moved less than this ...
    "stuck_s": 6.0,            # ... over this long while walking: a strike (plan again); max_strikes -> stop
    "max_strikes": 3,
    "follow_yd": 8.0,          # a member farther than this from the main is told to follow it
    "follow_every_s": 5.0,     # not more often than this per member
    "group_yd": 30.0,          # a member farther than this: the main waits for him
    "straggle_max_s": 40.0,    # waited this long for one member: stop (he is stuck somewhere)
    "calm_s": 3.0,             # a fight is over after this long without a sign of one
    "hold_grace_s": 2.0,       # hit while module 2 still says travelling: wait this long for its hold verdict
    "rest_hp_pct": 60,         # after a fight: wait while a living member is below this hp ...
    "rest_mana_pct": 40,       # ... or the healer below this mana
    "rest_max_s": 120.0,       # ... but not longer than this
    "healer": "Owenheal",
    "snapshot_max_age_s": 5.0,
    "arrive_dz": 60.0,         # a walk end this far above / below the target (5 yd across) counts as arrived
    "fm_near_yd": 40.0,        # a flight master must be seen this close to the main
    "fm_gather_yd": 5.0,       # every member this close to the flight master before flight_map / fly
    "gather_max_s": 30.0,
    "takeoff_max_s": 10.0,     # every member must be seen flying this soon after its fly
    "flight_max_s": 600.0,     # landed by then, else stop
    "events_kept": 60,
}


def load(path=CONFIG):
    cfg = dict(DEFAULTS)
    bad = []
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raw = {}
    except (OSError, ValueError) as e:
        return cfg, [f"{path}: {e}"]
    if not isinstance(raw, dict):
        return cfg, [f"{path}: a JSON object is expected"]
    for k, v in raw.items():
        if k not in DEFAULTS:
            bad.append(f"unknown key {k}")
            continue
        d = DEFAULTS[k]
        if isinstance(d, bool) or type(v) is bool:
            ok = type(v) is type(d)
        elif isinstance(d, (int, float)):
            ok = isinstance(v, (int, float)) and v >= 0
        else:
            ok = isinstance(v, type(d)) and bool(v)
        if ok:
            cfg[k] = v
        else:
            bad.append(f"bad value for {k}: {v!r}")
    return cfg, bad
