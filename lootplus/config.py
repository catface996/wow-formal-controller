"""lootplus/config.json: the switches and thresholds of loot+ (docs/design-loot-plus-20261209.md 3.5, appendix B,
section 11). Every key is optional; a missing key takes its default, a bad value (wrong type or out of range) falls
back to its default and is reported, an unknown level reads as "off" (3.5).

Levels: off < dryrun < live. A part's level is the lower of "mode" and that part's own level (parts.loot / gear).
On top of that, until the iron rule wow:rule:irreversible-ops-human-approval:v1 is changed (Supervisor
msg_3df0b54b540b), handing out a bind-on-pickup item of rare quality or better (loot_assign / loot_roll) is capped at
dryrun whatever the file says. effective() gives the level and, when the cap lowered it, the reason text
IRREVERSIBLE_REASON.

loot+ never destroys an item (the user's decision, Supervisor msg_6391c15f140f; ontology rule
wow:team:owen-five:rule:loot-never-destroy:v1): the part "clear" and its keys (REMOVED_KEYS) are gone; a file that
still has them is read as before with one problem line each ("removed"), nothing of them is used.

loot_method (Supervisor msg_bba252347100, design 12.6): the party's loot method by where the main is, {"continent":
<method on maps 0 / 1>, "instance": <method elsewhere>}; the record's loot_owner is not one (phase 1a: it is the first
to hit, on a free for all too). A run takes it from here and checks it against the loot replies (runner.py).
master_looter (review-lootplus-1b item 2, default "Owentank"): master loot's first looter, not the loot_owner.

parse() is pure; read() reads the file and calls it (None for a file that cannot be read: keep the last good
values); load() is read() with the defaults in that case."""
import json
from pathlib import Path

CONFIG = Path(__file__).resolve().parent / "config.json"
LOCAL_CONFIG = CONFIG.with_name("config.local.json")
ORCA = Path(r"C:\Users\Administrator\Desktop\orca")

LEVELS = ("off", "dryrun", "live")
PARTS = ("loot", "gear")

# Supervisor msg_3df0b54b540b: hard-coded, not a config key. Until the iron rule changes, the assignment / roll of a
# bind-on-pickup rare-or-better item never goes above dryrun.
HUMAN_APPROVAL_RULE = "wow:rule:irreversible-ops-human-approval:v1"
IRREVERSIBLE_CAP = "dryrun"
IRREVERSIBLE_REASON = "铁律 irreversible-ops-human-approval 未改：只演练"
# Supervisor msg_6391c15f140f: loot+ never destroys an item, in any mode (no part, no key, no level turns it on)
NEVER_DESTROY_RULE = "wow:team:owen-five:rule:loot-never-destroy:v1"
REMOVED_PARTS = ("clear",)
REMOVED_KEYS = ("destroy_max_run", "destroy_max_day", "cheap_copper", "quest_fresh_s", "dryrun_fresh_s",
                "recheck_max_s", "keep_ids")
REMOVED_WHY = "已删除：loot 永远不销毁物品（msg_6391c15f140f），忽略"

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
    "escort_step_yd": (10.0, 2.0, 30.0),   # ... in steps: each move_to of the main (and of the one it walks with) at most
                                           # this far, both to the same step point (3.7; msg_14ef9eec177f, msg_d9cb4599082c)
    "reach_yd": (4.0, 1.0, 5.0),
    "resend_s": (3.0, 1.0, 10.0),
    "corpse_s": (12.0, 3.0, 60.0),         # also auto_retry_after_yield's window after the yield's end (3.4)
    "run_max_s": (60.0, 5.0, 300.0),
    "tick_budget_s": (1.5, 0.2, 10.0),     # a tick sends no more calls once this long since it began (2.2: so a tick
                                           # is at most this plus one call)
    "corpse_wait_s": (5.0, 1.0, 60.0),     # a run that asked for the corpse window waits this long for its data (3.6)
    "min_free": (2, 0, 16),                # free slots the first looter needs (5.3)
    "drink_wait_s": (20.0, 0.0, 120.0),    # a drinking member waits this long after the others are done (5.2)
    "quests_max_age_s": (1200.0, 60.0, 7200.0),  # an older quest read: his needs are "not known" (5.2)
    "bags_max_age_s": (300.0, 30.0, 3600.0),     # an older bag read: his free slots are not known (5.3)
    "yield_s": (30.0, 0.0, 600.0),         # Y3 lasts this long after its last sign (y3_end_still: at most this long)
    "hand_yield_s": (120.0, 0.0, 900.0),
    "hold_max_s": (900.0, 0.0, 3600.0),

    "min_gain": (0.5, 0.0, 100.0),         # gear (5.5 item 5): an item not bound on pickup gaining more than this is an
                                           # "upgrade", else a "spare"; it never changes who gets it (min_gain_bop is gone)
    "tie_pct": (10.0, 0.0, 100.0),         # gains within this % of the first one's tie (5.5 items 3-5, 2 decimals)
}
DEFAULTS_BOOL = {"auto": False, "longmove_delegate": False, "set_loot_method": False, "roll_answer": False,
                 # small-10 (Supervisor msg_c784e1577409 / msg_05e9d91e37fd), 3.4 Y3; both off: Y3 as before
                 "y3_end_still": False,   # a: Y3 ends once the moved member stood still 3 s from its start on
                 #                          (readable records of him covering it; yield_s the upper bound)
                 "y3_regroup": False,     # b: within 10 s of the calm a move ending within 10 yd of the main is no Y3
                                          # (a) sign, unless it ends at a corpse loot+ plans
                 # small-10 item c (Supervisor msg_0cf42666e8ec, option A), 3.2 / 3.4; off: one automatic run a fight
                 "auto_retry_after_yield": False}   # an automatic run stopped by Y2 / Y3 starts again once the yield
                                                    # ended (within corpse_s of its end, this fight's corpses still
                                                    # unlooted, the usual start gates), at most 2 retries a fight;
                                                    # never after Y4 (the helmsman loots by hand); a hold drops it
DEFAULTS_PATH = {
    "stat_profiles": str(ORCA / "stat_profiles.json"),     # gear.score weights (read only)
    "orca_item_cache": str(ORCA / "item_info_cache.json"),  # items.from_orca imports it once (read only)
}
DEFAULTS = {k: v[0] for k, v in DEFAULTS_RANGED.items()}
DEFAULTS.update(DEFAULTS_BOOL)
DEFAULTS.update(DEFAULTS_PATH)
DEFAULTS["mode"] = "off"
DEFAULTS["parts"] = {"loot": "live", "gear": "dryrun"}
# the loot methods set_loot_method knows; a loot reply shows three of them (runner.py: master_loot -> master,
# rolling -> group, a round_robin leftover -> round_robin)
LOOT_METHODS = ("free_for_all", "round_robin", "master", "group", "need_before_greed")
LOOT_PLACES = ("continent", "instance")      # maps 0 / 1, the rest
DEFAULTS["loot_method"] = {"continent": "free_for_all", "instance": "master"}   # wow-loot-method-free-for-all; 3.8
# master loot's first looter (review-lootplus-1b item 2): the corpses are his, never the record's loot_owner's (the
# first to hit); a live loot reply of his with master_loot checks it. One of the five (else every corpse is closed:
# "拾取者 X 不在队伍里")
DEFAULTS["master_looter"] = "Owentank"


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
                if p in REMOVED_PARTS:
                    bad.append(f"parts.{p} {REMOVED_WHY}")
                    continue
                if p not in PARTS:
                    bad.append(f"unknown part {p}")
                    continue
                cfg["parts"][p] = level_of(lv)
                if lv not in LEVELS:
                    bad.append(f"unknown level for parts.{p}: {lv!r}: off")
        elif k in REMOVED_KEYS:
            bad.append(f"{k} {REMOVED_WHY}")
        elif k == "loot_method":
            if not isinstance(v, dict):
                bad.append(f"bad value for loot_method: {v!r}")
                continue
            for p, m in v.items():
                if p not in LOOT_PLACES:
                    bad.append(f"unknown place loot_method.{p}")
                elif m not in LOOT_METHODS:
                    bad.append(f"unknown loot method for loot_method.{p}: {m!r} (default kept)")
                else:
                    cfg["loot_method"][p] = m
        elif k == "master_looter":
            if isinstance(v, str) and v.strip():
                cfg["master_looter"] = v.strip()
            else:
                bad.append(f"bad value for master_looter: {v!r}")
        elif k.startswith("_"):
            continue                      # comments
        else:
            bad.append(f"unknown key {k}")
    return cfg, bad


def source_paths(path=CONFIG):
    """Files that supply a config; the canonical config also watches its optional local overlay."""
    path = Path(path)
    if path.resolve() == CONFIG.resolve():
        return path, LOCAL_CONFIG
    return (path,)


def _merge(base, override):
    merged = dict(base)
    for key, value in override.items():
        if isinstance(merged.get(key), dict) and isinstance(value, dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def read(path=CONFIG):
    """Read a config -> (cfg, problems), layering config.local.json over the canonical config when present.

    A missing file is empty; one that cannot be read or is no JSON object (half written, a typo) -> (None, [the
    problem]): the caller keeps its last good values (3.5, as decide/settings.py; review-lootplus-code-20261209 item 4).
    """
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raw = {}
    except (OSError, ValueError) as e:
        return None, [f"{path}: {e}"]
    if not isinstance(raw, dict):
        return None, [f"{path}: a JSON object is expected"]
    if path.resolve() == CONFIG.resolve():
        try:
            local = json.loads(LOCAL_CONFIG.read_text(encoding="utf-8"))
        except FileNotFoundError:
            local = {}
        except (OSError, ValueError) as e:
            return None, [f"{LOCAL_CONFIG}: {e}"]
        if not isinstance(local, dict):
            return None, [f"{LOCAL_CONFIG}: a JSON object is expected"]
        raw = _merge(raw, local)
    return parse(raw)


def load(path=CONFIG):
    """read(), with the defaults for a file that cannot be read (the problem reported): the start's values, when
    there are no last good ones yet."""
    cfg, bad = read(path)
    if cfg is None:
        cfg = parse({})[0]
    return cfg, bad


def loot_method(cfg, map_id):
    """The configured loot method where the main is -> (method, place): maps 0 / 1 are "continent", any other map
    (or none read) "instance"."""
    place = "continent" if map_id in (0, 1) and not isinstance(map_id, bool) else "instance"
    return ((cfg.get("loot_method") or {}).get(place) or DEFAULTS["loot_method"][place]), place


def part_level(cfg, part):
    """The level the file gives one part: the lower of mode and parts[part]."""
    return lower(cfg.get("mode"), (cfg.get("parts") or {}).get(part))


def effective(cfg, part, irreversible=False):
    """-> (level, reason): the level an action of this part runs at. irreversible: at most IRREVERSIBLE_CAP; reason
    is IRREVERSIBLE_REASON when the cap lowered the level, else None."""
    lv = part_level(cfg, part)
    if irreversible:
        capped = lower(lv, IRREVERSIBLE_CAP)
        if capped != lv:
            return capped, IRREVERSIBLE_REASON
    return lv, None


def assign_level(cfg, result):
    """-> (level, reason) for one gear.assign result: its "irreversible" flag (bind on pickup, rare or better)
    puts it under the cap; the rest runs at the gear part's level."""
    return effective(cfg, "gear", irreversible=bool((result or {}).get("irreversible")))
