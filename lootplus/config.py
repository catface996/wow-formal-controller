"""lootplus/config.json: the switches and thresholds of loot+ (docs/design-loot-plus-20261209.md 3.5, appendix B,
section 11). Every key is optional; a missing key takes its default, a bad value (wrong type or out of range) falls
back to its default and is reported, an unknown level reads as "off" (3.5).

Levels: off < dryrun < live. A part's level is the lower of "mode" and that part's own level (parts.loot / clear /
gear). On top of that, until the iron rule wow:rule:irreversible-ops-human-approval:v1 is changed (Supervisor
msg_3df0b54b540b), the irreversible actions are capped at dryrun whatever the file says: clearing (destroy_item) and
handing out a bind-on-pickup item of rare quality or better (loot_assign / loot_roll). effective() gives the level
and, when the cap lowered it, the reason text IRREVERSIBLE_REASON.

parse() is pure; load() reads the file and calls it."""
import json
from pathlib import Path

CONFIG = Path(__file__).resolve().parent / "config.json"
ORCA = Path(r"C:\Users\Administrator\Desktop\orca")

LEVELS = ("off", "dryrun", "live")
PARTS = ("loot", "clear", "gear")

# Supervisor msg_3df0b54b540b: hard-coded, not a config key. Until the iron rule changes, destroy_item and the
# assignment / roll of a bind-on-pickup rare-or-better item never go above dryrun.
HUMAN_APPROVAL_RULE = "wow:rule:irreversible-ops-human-approval:v1"
IRREVERSIBLE_CAP = "dryrun"
IRREVERSIBLE_REASON = "铁律 irreversible-ops-human-approval 未改：只演练"
IRREVERSIBLE_PARTS = ("clear",)   # every action of these parts is irreversible

# key: (default, min, max)
DEFAULTS_RANGED = {
    "calm_s": (5.0, 1.0, 60.0),            # out of combat this long before a run starts (3.2)
    "loot_yd": (30.0, 5.0, 60.0),          # corpses this close to the main (3.6)
    "walk_yd": (30.0, 5.0, 60.0),          # ... and to the member who loots it
    "max_dz_yd": (5.0, 1.0, 30.0),         # ... and at most this far above / below him (another floor: skip)
    "enemy_yd": (20.0, 0.0, 60.0),         # no living hostile this close to the corpse (3.7; elite / rare elite / boss x2)
    "enemy_retreat_yd": (40.0, 0.0, 120.0),  # ... the same within retreat_recent_s of a big retreat
    "retreat_recent_s": (60.0, 0.0, 600.0),
    "line_yd": (12.0, 0.0, 60.0),          # no such mob this close to the straight walk to the corpse (x2 elite, x2 retreat)
    "escort_yd": (4.0, 0.0, 30.0),         # Owenheal / Owenfrost loot a corpse farther than this from the main: it walks along
    "reach_yd": (4.0, 1.0, 5.0),
    "resend_s": (3.0, 1.0, 10.0),
    "corpse_s": (12.0, 3.0, 60.0),
    "run_max_s": (60.0, 5.0, 300.0),
    "min_free": (2, 0, 16),                # free slots the first looter needs (5.3)
    "drink_wait_s": (20.0, 0.0, 120.0),    # a drinking member waits this long after the others are done (5.2)
    "quests_max_age_s": (1200.0, 60.0, 7200.0),  # an older quest read: his needs are "not known" (5.2)
    "bags_max_age_s": (300.0, 30.0, 3600.0),     # an older bag read: his free slots are not known (5.3)
    "yield_s": (30.0, 0.0, 600.0),
    "hand_yield_s": (120.0, 0.0, 900.0),
    "hold_max_s": (900.0, 0.0, 3600.0),
    "destroy_max_run": (4, 0, 20),         # stacks per member per run (5.4)
    "destroy_max_day": (30, 0, 200),       # stacks per member per day
    "valuable_copper": (100, 1, 100000),   # an allowed stack selling for this much or more is in the "sell" tier
                                           # (11.1 item 7; review item 4: gray items and bags too)
    "clear_inputs_max_age_s": (120.0, 10.0, 3600.0),  # review item 6: an older quest log / inventory: no clearing in
                                                      # live, a dry-run plan marked stale_inputs
    "recheck_max_s": (1.5, 0.1, 10.0),     # review item 5: the inventory a destroy is re-checked on is this fresh
    "min_gain": (0.5, 0.0, 100.0),         # gear (5.5 item 4): a gear item bound neither on pickup nor on equip needs
                                           # more gain than this (review item 8: min_gain_bop is gone; BoP > 0, BoE > 0)
    "tie_pct": (10.0, 0.0, 100.0),         # bind on pickup: gains this close (of the bigger one) tie (11.1 item 4)
}
DEFAULTS_BOOL = {"auto": False, "longmove_delegate": False, "set_loot_method": False, "roll_answer": False}
DEFAULTS_PATH = {
    "stat_profiles": str(ORCA / "stat_profiles.json"),     # gear.score weights (read only)
    "orca_item_cache": str(ORCA / "item_info_cache.json"),  # items.from_orca imports it once (read only)
}
DEFAULTS = {k: v[0] for k, v in DEFAULTS_RANGED.items()}
DEFAULTS.update(DEFAULTS_BOOL)
DEFAULTS.update(DEFAULTS_PATH)
DEFAULTS["mode"] = "off"
DEFAULTS["parts"] = {"loot": "live", "clear": "dryrun", "gear": "dryrun"}
DEFAULTS["keep_ids"] = []                  # item ids the Supervisor keeps for quests still to take (N8)


def _num_ok(k, v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    d, lo, hi = DEFAULTS_RANGED[k]
    if isinstance(d, int) and not float(v).is_integer():
        return False
    return lo <= v <= hi


def level_of(v):
    """A level from the file: one of LEVELS, anything else "off" (3.5: an unknown value counts as off)."""
    return v if v in LEVELS else "off"


def lower(a, b):
    """The lower of two levels (off < dryrun < live); an unknown one counts as off."""
    return LEVELS[min(LEVELS.index(level_of(a)), LEVELS.index(level_of(b)))]


def parse(raw):
    """A parsed config.json (a dict, or anything else) -> (cfg, problems). Pure."""
    cfg = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v) for k, v in DEFAULTS.items()}
    bad = []
    if not isinstance(raw, dict):
        return cfg, ["a JSON object is expected"]
    for k, v in raw.items():
        if k in DEFAULTS_RANGED:
            if _num_ok(k, v):
                cfg[k] = int(v) if isinstance(DEFAULTS_RANGED[k][0], int) else float(v)
            else:
                bad.append(f"bad value for {k}: {v!r}")
        elif k in DEFAULTS_BOOL:
            if isinstance(v, bool):
                cfg[k] = v
            else:
                bad.append(f"bad value for {k}: {v!r}")
        elif k in DEFAULTS_PATH:
            if isinstance(v, str) and v.strip():
                cfg[k] = v
            else:
                bad.append(f"bad value for {k}: {v!r}")
        elif k == "mode":
            cfg["mode"] = level_of(v)
            if v not in LEVELS:
                bad.append(f"unknown mode {v!r}: off")
        elif k == "parts":
            if not isinstance(v, dict):
                bad.append(f"bad value for parts: {v!r}")
                continue
            for p, lv in v.items():
                if p not in PARTS:
                    bad.append(f"unknown part {p}")
                    continue
                cfg["parts"][p] = level_of(lv)
                if lv not in LEVELS:
                    bad.append(f"unknown level for parts.{p}: {lv!r}: off")
        elif k == "keep_ids":
            if isinstance(v, list) and all(isinstance(x, int) and not isinstance(x, bool) and x > 0 for x in v):
                cfg["keep_ids"] = list(v)
            else:
                bad.append(f"bad value for keep_ids: {v!r}")
        elif k.startswith("_"):
            continue                      # comments
        else:
            bad.append(f"unknown key {k}")
    return cfg, bad


def load(path=CONFIG):
    """Read lootplus/config.json -> (cfg, problems); a missing file is the defaults, an unreadable one the defaults
    and the problem."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raw = {}
    except (OSError, ValueError) as e:
        cfg, _ = parse({})
        return cfg, [f"{path}: {e}"]
    return parse(raw)


def part_level(cfg, part):
    """The level the file gives one part: the lower of mode and parts[part]."""
    return lower(cfg.get("mode"), (cfg.get("parts") or {}).get(part))


def effective(cfg, part, irreversible=False):
    """-> (level, reason): the level an action of this part runs at. irreversible (or a part in IRREVERSIBLE_PARTS):
    at most IRREVERSIBLE_CAP; reason is IRREVERSIBLE_REASON when the cap lowered the level, else None."""
    lv = part_level(cfg, part)
    if irreversible or part in IRREVERSIBLE_PARTS:
        capped = lower(lv, IRREVERSIBLE_CAP)
        if capped != lv:
            return capped, IRREVERSIBLE_REASON
    return lv, None


def assign_level(cfg, result):
    """-> (level, reason) for one gear.assign result: its "irreversible" flag (bind on pickup, rare or better)
    puts it under the cap; the rest runs at the gear part's level."""
    return effective(cfg, "gear", irreversible=bool((result or {}).get("irreversible")))
