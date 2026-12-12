"""common/config.json: the lead order, the main hold time, the queue settings, the travel hold and the retreat.
Re-read on change. 撤退 a's danger lines come from longmove's config at start-up (longmove_lines)."""
import json
from pathlib import Path

from . import retreat, trail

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
    # the party retreats (retreat.py, user 2026-12-06) when the threat reaches this x strength / full strength
    "retreat_threat": (6.0, 0.5, 100.0, False),
    "retreat_in_instances": (0, 0, 1, True),   # 1: inside instances too (0: open world only)
    # 撤退 a (retreat.py "chased", Supervisor msg_55b3a13596e0 for the user, scorecard 2026-12-08 #3): the same mob on the
    # same member this many seconds in a retreat ends it, the party fights
    "retreat_chase_s": (retreat.CHASE_S, 5.0, 600.0, False),
    # ... but not while the threat is still at least this many times the line (a fight that cannot be won: 2026-12-12
    # 17:41 north Dustwallow, 10 Mirefin murlocs, threat 9.8 against 6.0 when 撤退 a ended it, the five died; wow
    # commander msg_d65f7a852fe8); 0: off (撤退 a as before)
    "retreat_chase_hopeless": (1.5, 0.0, 10.0, False),
    # 1: every member retreats along the main's way back (retreat.join_route; wow commander 2026-12-12 msg_bed3986416f3,
    # 17:55 the five split up on their own trails); 0: each along his own trail as before
    "retreat_one_route": (1, 0, 1, True),
    # 1: the way back leaves out the trail points where the member swam (retreat.route_of dry; wow commander 2026-12-12
    # msg_9ef44d8b2db5: 17:41 the retreat through shallow water made 17 yd in 20 s); 0: every point as before
    "retreat_skip_water": (1, 0, 1, True),
    # the members within this many yd of the main make the party's strength and walk the retreat with it (retreat.py
    # "here"; 100 before 2026-12-12, wow commander msg_143ab8e4e5f9); farther ones up to retreat.FAR_YD run to the main
    "retreat_here_yd": (160.0, 30.0, 400.0, False),   # 1.5: the commander, msg_17d2245a01b6
}
# each member's part of the party's strength (retreat.py; user 2026-12-06 "队伍没了tank，没人抗，不容打赢，没了治疗，也不容易
# 打赢"): name -> weight, 0-10; a member not listed weighs 1
RETREAT_WEIGHTS = {"Owentank": 1.5, "Owenheal": 1.5, "Owenlight": 0.8, "Owenfrost": 0.6, "Owenblade": 0.6}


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
    """The settings without a file. retreat_danger_levels / retreat_danger_levels_elite / retreat_danger_guards_all
    (撤退 a's strength check, retreat.py) are common's copies of longmove's defaults here; the running module takes
    longmove's effective values at start-up (longmove_lines, runner.Common) and common/config.json does not set them
    (parse keeps them)."""
    return {"lead_order": list(LEAD_ORDER), "retreat_weights": dict(RETREAT_WEIGHTS),
            **{k: d for k, (d, _, _, _) in NUMBERS.items()},
            "retreat_danger_levels": retreat.DANGER_LEVELS, "retreat_danger_levels_elite": retreat.DANGER_LEVELS_ELITE,
            "retreat_danger_guards_all": retreat.DANGER_GUARDS_ALL}


def longmove_lines(path=None):
    """撤退 a's danger lines (Supervisor msg_f64cda038366 decision 4: "identical to longmove's"; msg_fc2927e4bdde
    no. 2: a hostile guard whatever its level, as longmove): longmove's effective danger_levels / danger_levels_elite /
    danger_guards_all, by its own loader (longmove/config.py load: longmove/config.json over its defaults, a bad value
    -> its default), read once when module 2 starts (a change there needs a restart of module 2, as of longmove). ->
    ({"retreat_danger_levels", "retreat_danger_levels_elite", "retreat_danger_guards_all"}, where they came from). The
    loader failing (not importable, raising): common's copies (retreat.DANGER_LEVELS / DANGER_LEVELS_ELITE /
    DANGER_GUARDS_ALL, equal to longmove's defaults: common/tests/test_retreat.py Strong). Without longmove's guard
    test (retreat.hostile_guard: longmove/danger.py not importable) no mob is a guard: the source says so."""
    no_guard = "" if retreat.longmove_is_guard is not None else \
        "; longmove/danger.py not importable: no mob is a guard (the level lines only)"
    try:
        from longmove import config as lm
        p = Path(path) if path else lm.CONFIG
        cfg, bad = lm.load(p)
        src = f"longmove ({p.name})" if p.exists() else "longmove (its defaults, no config.json)"
        if bad:
            src += "; its loader: " + "; ".join(str(b) for b in bad)[:200]
        return {"retreat_danger_levels": cfg["danger_levels"],
                "retreat_danger_levels_elite": cfg["danger_levels_elite"],
                "retreat_danger_guards_all": cfg["danger_guards_all"]}, src + no_guard
    except Exception as e:  # noqa: BLE001  module 2 starts all the same, with the copies
        return {"retreat_danger_levels": retreat.DANGER_LEVELS,
                "retreat_danger_levels_elite": retreat.DANGER_LEVELS_ELITE,
                "retreat_danger_guards_all": retreat.DANGER_GUARDS_ALL}, \
            f"common's copy (longmove's loader: {type(e).__name__}: {str(e)[:120]})" + no_guard


def parse(raw, current=None):
    """-> the settings; a missing or bad value keeps the current one."""
    out = dict(current or defaults())
    lo = raw.get("lead_order")
    if isinstance(lo, list) and lo and all(isinstance(x, str) and x for x in lo) and len(set(lo)) == len(lo):
        out["lead_order"] = list(lo)
    rw = raw.get("retreat_weights")
    if isinstance(rw, dict) and rw and all(isinstance(k, str) and k for k in rw):
        vals = {k: number(v, 0.0, 10.0) for k, v in rw.items()}
        if all(v is not None for v in vals.values()):
            out["retreat_weights"] = vals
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
