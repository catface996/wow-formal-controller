"""Each character's skills as a JSON config (user 2026-12-04: "角色的技能写成json文件，作为配置，角色升级后，会增加新技能，
每个角色的守护进程加载对应角色的json"). Pure helpers, no game calls.

  decide/skills/<Name>.json      one file per character (Owentank.json, Owenheal.json, ...)

    {
      "character": "Owenfrost",
      "class": "mage",
      "updated": "2026-12-04",
      "skills": {
        "Fireball":   {"use": "nuke", "target": "enemy", "cast_s": {"1": 1.5, "4": 3.0, "5": 3.5},
                       "damage": {"1": 18, "4": 111}},
        "Conjure Water": {"use": "utility", "enabled": false}
      }
    }

  - The key is the spell name exactly as the spellbook writes it. id, rank, cost, range and cooldown are NOT stored:
    the guard reads them from the spellbook.
  - enabled (default true): false = the guard never casts it (professions, conjuring, a rule forbids it).
  - use: what the skill is for (heal, buff, nuke, aoe, control, interrupt, threat, taunt, defensive, debuff,
    builder, finisher, channel, utility, wand, unconfigured). The mage's tree takes every enabled "nuke" with a damage
    table into its damage ranking; its Shoot (use "wand", enabled = it carries a wand) and Conjure Water ("makes" /
    "count": the water a rank makes, 2026-12-08) are read by name.
  - target: enemy | ally | self | ground.
  - type_restricted (default false; review-skill-fallback-batch1-20261211, Supervisor msg_dd11195372cd option B): true =
    the spell works only on some kinds of mob (1.12: Polymorph beasts / humanoids / critters, Exorcism undead / demons,
    Turn Undead and Shackle Undead undead, Mind Soothe / Mind Control / Sap humanoids), so the server's "invalid target
    for that spell" on a living mob means that mob's kind. The executor (decide/execute.py, "type-restricted") then
    marks the spell unusable on that mob (and on every mob of its name after INVALID_NAME_AFTER of them) and goes on
    with the chain, same target included. Without it "invalid target" is read as a mob that just died (this server
    answers so for dead mobs too: all 225 such refusals on 2026-12-11) and the rest of the chain at that mob is
    skipped. Only spells whose kind limit is in their 1.12 tooltip (classicdb.ch) carry it.
  - school (optional): the spell's school as 1.12 lists it (classicdb.ch "School": holy, fire, frost, arcane, shadow,
    nature, physical). After a refusal "that spell's school is locked out" the executor skips the chain's remaining
    spells of the same school this round and locks them like the refused one (each would be refused so). Not given:
    the spell is tried as before (the spellbook has no school field).
  - Tables by rank ("1", "2", ...) or one number for every rank: cast_s, damage, heal, duration_s, dot, radius_yd.
    A rank that is not listed takes the nearest lower one (rank_value).
  - note: free text for people.

The guard process loads its character's file at start (python -m decide <member>); a file that is missing or broken
-> every spell is allowed and the trees use their built-in tables (logged as skills.error). After a level-up,
`python -m decide.skills_sync` compares every file with the spellbook and adds the skills learned since."""
import json
import re
from pathlib import Path

DIR = Path(__file__).with_name("skills")
RANK_TABLES = ("cast_s", "damage", "heal", "duration_s", "dot", "radius_yd")
SCHOOLS = ("physical", "holy", "fire", "nature", "frost", "shadow", "arcane")   # 1.12's seven


def path_for(name, base=None):
    return Path(base or DIR) / f"{name}.json"


def load(name, base=None):
    """-> (cfg, error). cfg = the parsed file; error = None, or why it cannot be used (then cfg is {})."""
    p = path_for(name, base)
    try:
        cfg = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, f"missing: {p}"
    except (OSError, ValueError) as e:
        return {}, f"unreadable: {p}: {type(e).__name__}: {str(e)[:120]}"
    err = validate(cfg)
    return (cfg, None) if err is None else ({}, f"invalid: {p}: {err}")


def validate(cfg):
    """None when cfg has the expected shape, else the first problem found."""
    if not isinstance(cfg, dict) or not isinstance(cfg.get("skills"), dict):
        return 'no "skills" object'
    for name, e in cfg["skills"].items():
        if not isinstance(e, dict):
            return f"{name}: not an object"
        if not isinstance(e.get("type_restricted", False), bool):
            return f"{name}.type_restricted: must be true or false"
        if "school" in e and e["school"] not in SCHOOLS:
            return f"{name}.school: must be one of {', '.join(SCHOOLS)}"
        for t in RANK_TABLES:
            v = e.get(t)
            if v is None or (isinstance(v, (int, float)) and not isinstance(v, bool)):
                continue
            if not isinstance(v, dict) or not all(str(k).isdigit() and isinstance(x, (int, float)) for k, x in v.items()):
                return f"{name}.{t}: must be a number or {{\"rank\": number}}"
    return None


def enabled(cfg):
    """Names of the skills the guard may cast, in file order."""
    return [n for n, e in (cfg.get("skills") or {}).items() if e.get("enabled", True)]


def type_restricted(cfg):
    """Names of the skills flagged "type_restricted": true (an "invalid target" refusal means the mob's kind)."""
    return [n for n, e in (cfg.get("skills") or {}).items() if e.get("type_restricted") is True]


def schools(cfg):
    """{name: school} of the skills whose file entry names their school."""
    return {n: e["school"] for n, e in (cfg.get("skills") or {}).items() if e.get("school") in SCHOOLS}


def entry(cfg, name):
    """This skill's entry ({} when the file does not list it)."""
    return dict((cfg.get("skills") or {}).get(name) or {})


def rank_num(spell):
    """spellbook entry -> its rank as an int ('Rank 3' -> 3; no number -> 1)."""
    m = re.search(r"(\d+)", (spell or {}).get("rank") or "")
    return int(m.group(1)) if m else 1


def ranked(value):
    """A table field -> {rank int: number}; a plain number -> {} (use rank_value for it)."""
    return {int(k): v for k, v in value.items()} if isinstance(value, dict) else {}


def rank_value(value, rank, default=None):
    """The number for `rank`: a plain number is every rank's; a table gives the rank, else the nearest lower one."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    t = ranked(value or {})
    lower = [k for k in t if k <= rank]
    return t[max(lower)] if lower else default


def by_use(cfg, *uses):
    """{name: entry} of the enabled skills whose use is one of `uses`."""
    return {n: e for n, e in (cfg.get("skills") or {}).items() if e.get("enabled", True) and e.get("use") in uses}


def compare(cfg, book):
    """cfg vs the spellbook (list of entries). -> {"not_learned": [...], "unconfigured": [...], "rank_missing": [...]}
    not_learned: in the file, not in the spellbook (yet). unconfigured: learned, not in the file.
    rank_missing: "name.table@rank" where the learned top rank has no own row in a rank table (the lower one is used)."""
    sk = cfg.get("skills") or {}
    top = {}
    for s in book or []:
        n = s.get("name")
        if n and (n not in top or rank_num(s) > rank_num(top[n])):
            top[n] = s
    missing = []
    for n, e in sk.items():
        if n not in top:
            continue
        r = rank_num(top[n])
        for t in RANK_TABLES:
            if isinstance(e.get(t), dict) and str(r) not in {str(k) for k in e[t]}:
                missing.append(f"{n}.{t}@{r}")
    return {"not_learned": sorted(n for n in sk if n not in top),
            "unconfigured": sorted(n for n in top if n not in sk),
            "rank_missing": sorted(missing)}


def add_learned(cfg, book, today):
    """Add every learned skill the file does not list yet (use "unconfigured", enabled). Existing entries are never
    changed. -> the names added (cfg is updated in place; "updated" set to today when something was added)."""
    sk = cfg.setdefault("skills", {})
    new = compare(cfg, book)["unconfigured"]
    for n in new:
        sk[n] = {"use": "unconfigured", "enabled": True, "note": f"{today} 新学会，还没配置用途"}
    if new:
        cfg["updated"] = today
    return new


def dump(cfg):
    """The file text: 2-space JSON, Chinese kept as is."""
    return json.dumps(cfg, ensure_ascii=False, indent=2) + "\n"
