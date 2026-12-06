"""longmove/config.json: every key optional, defaults below. A bad value (wrong type or out of its range) falls back
to its default and is reported."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = Path(__file__).resolve().parent / "config.json"

# key: (default, min, max); a list default: a list of non-empty strings
DEFAULTS_RANGED = {
    "port": (8772, 1024, 65535),       # 127.0.0.1 only
    "tick_s": (1.0, 0.5, 5.0),         # one decision a second (the collector reads every second)
    "step_yd": (40.0, 5.0, 140.0),     # a move_to goes this far ahead along the path (bounds the run-on after a fight)
    "swim_step_yd": (8.0, 3.0, 40.0),  # shorter steps while the main swims (navmesh holes at the shore)
    "reach_yd": (6.0, 2.0, 20.0),      # the main this close to its step point: the next one is sent
    "resend_s": (2.0, 1.0, 10.0),      # the main stopped this long short of its step point: the step is sent again
    "stuck_yd": (2.0, 0.5, 10.0),      # the main moved less than this ...
    "stuck_s": (6.0, 3.0, 30.0),       # ... over this long while walking: a strike (plan again)
    "max_strikes": (3, 1, 10),         # this many strikes without stuck_reset_yd of progress between: stop
    "stuck_reset_yd": (20.0, 5.0, 200.0),
    "follow_yd": (8.0, 3.0, 30.0),     # a member farther than this from the main is told to follow it
    "follow_every_s": (5.0, 1.0, 30.0),
    "group_yd": (30.0, 10.0, 80.0),    # a member farther than this: the main stops and waits for him
    "straggle_max_s": (40.0, 5.0, 300.0),
    "calm_s": (3.0, 1.0, 30.0),        # a fight is over after this long without a sign of one
    "hold_grace_s": (2.0, 0.0, 10.0),  # hit while module 2 still says travelling: no orders this long (its verdict)
    "rest_hp_pct": (70, 0, 100),       # after a fight: wait while a living member is below this hp (the healer guard
    "rest_mana_pct": (40, 0, 100),     # heals out of combat below 70 %) or the healer below this mana ...
    "rest_max_s": (120.0, 0.0, 900.0),  # ... but not longer than this
    "snapshot_max_age_s": (5.0, 2.0, 30.0),
    "stale_max_s": (25.0, 5.0, 300.0),  # no fresh data this long: stop (the collector / module 2 stopped)
    "unread_max_s": (5.0, 1.0, 60.0),  # a member the collector could not read this long: stop
    "arrive_dz": (15.0, 2.0, 60.0),    # a walk end this far above / below the target (5 yd across) counts as arrived
    "fm_near_yd": (40.0, 5.0, 100.0),  # a flight master must be seen this close to the main
    "fm_gather_yd": (5.0, 2.0, 10.0),  # every member this close to the flight master before flight_map / fly
    "gather_max_s": (30.0, 5.0, 300.0),
    "takeoff_max_s": (15.0, 5.0, 120.0),   # every member seen flying this soon after the fly (at least 2 status reads)
    "flight_max_s": (600.0, 60.0, 3600.0),  # landed by then (or 1.5 x the plan's seconds + 60), else stop
    "max_replans": (3, 0, 10),          # a hop someone lacks: plan again (avoiding it) at most this often a move
    "events_kept": (60, 10, 1000),
}
DEFAULTS = {k: v[0] for k, v in DEFAULTS_RANGED.items()}
DEFAULTS["healer"] = "Owenheal"
DEFAULTS["follow_skip"] = ["Owenheal", "Owenfrost"]   # their guards follow the main out of combat themselves


def _ok(k, v):
    d = DEFAULTS[k]
    if isinstance(d, list):
        return isinstance(v, list) and all(isinstance(x, str) and x for x in v)
    if isinstance(d, str):
        return isinstance(v, str) and bool(v)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    if isinstance(d, int) and not float(v).is_integer():
        return False
    _, lo, hi = DEFAULTS_RANGED[k]
    return lo <= v <= hi


def load(path=CONFIG):
    cfg = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULTS.items()}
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
        elif _ok(k, v):
            cfg[k] = int(v) if isinstance(DEFAULTS[k], int) and not isinstance(DEFAULTS[k], bool) else v
        else:
            bad.append(f"bad value for {k}: {v!r}")
    return cfg, bad
