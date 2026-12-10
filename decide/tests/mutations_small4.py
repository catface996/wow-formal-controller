"""Mutation runs for the small batch small-4 (Supervisor msg_5486c43a8f97, after 2026-12-10 08:39-08:43 UTC in the
Duskwood river). Not a test module (unittest discover only collects test*.py): run it by hand from the project root,
    python decide/tests/mutations_small4.py [--keep] [NAME ...]
The harness is mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of the selected
mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: a the guards' surfacing walks to a dry point 8 yd off first, "up" at most once (decide/trees/breath.py).
Left out as equivalent or not worth a test: reach_yd from the raw bar instead of the counted-down one (0.2 s of age,
under a yard of reach); _keep_main_dry after the own stale-status return (only while its own status is older than
10 s)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

D = ["decide.tests.test_breath"]
B = "decide/trees/breath.py"

# (name, file, the line(s) as they are, the broken line(s), test modules)
MUTS = [
    # item a: a dry point 8 yd off in 2-D that it can reach first; up at most once
    ("a up first again", B, 'WAYS = DRY_WAYS + ("up", "air", "dry_any")', 'WAYS = ("up",) + DRY_WAYS + ("air", "dry_any")', D),
    ("a members before its own trail", B, 'DRY_WAYS = ("dry_own", "dry_member", "dry_main")',
     'DRY_WAYS = ("dry_member", "dry_own", "dry_main")', D),
    ("a the main's trail before the members", B, 'DRY_WAYS = ("dry_own", "dry_member", "dry_main")',
     'DRY_WAYS = ("dry_own", "dry_main", "dry_member")', D),
    ("a no dry_any", B, 'WAYS = DRY_WAYS + ("up", "air", "dry_any")', 'WAYS = DRY_WAYS + ("up", "air")', D),
    ("a straight above counts", B, "MIN_AWAY_YD = 8.0\n", "MIN_AWAY_YD = 0.0\n", D),
    ("a 7 yd", B, "MIN_AWAY_YD = 8.0\n", "MIN_AWAY_YD = 7.0\n", D),
    ("a 8 yd in 3-D", B, "        if _d2(pos, p) < MIN_AWAY_YD:", "        if dist(pos, p) < MIN_AWAY_YD:", D),
    ("a no reach check", B, "        elif dist(pos, p) > reach:", "        elif False:", D),
    ("a reach without the spare seconds", B,
     "return max(0.0, SWIM_YD_S * (float(left_s) - REACH_SPARE_S) / REACH_DETOUR)",
     "return max(0.0, SWIM_YD_S * float(left_s) / REACH_DETOUR)", D),
    ("a reach without the detour", B, "return max(0.0, SWIM_YD_S * (float(left_s) - REACH_SPARE_S) / REACH_DETOUR)",
     "return max(0.0, SWIM_YD_S * (float(left_s) - REACH_SPARE_S))", D),
    ("a up unlimited", B, "UP_TRIES = 1   #", "UP_TRIES = 99  #", D),
    ("a up never", B, "UP_TRIES = 1   #", "UP_TRIES = 0   #", D),
    ("a up not counted", B, '    if how == "up":\n        ep["up_n"] = ep.get("up_n", 0) + 1\n', "", D),
    ("a up's count kept from stage 1", B, '        ep["failed"], ep["up_n"] = [], 0\n', "", D),
    ("a its own trail oldest first", B, "for p in reversed(c.memory.get(key) or [])", "for p in (c.memory.get(key) or [])", D),
    ("a members farthest first", B,
     '    near = sorted((dist(pos, i["pos"]), n, i["pos"]) for n, i in c.members.items() if on_dry_ground(c, n))',
     '    near = sorted(((dist(pos, i["pos"]), n, i["pos"]) for n, i in c.members.items() if on_dry_ground(c, n)),'
     ' reverse=True)', D),
    ("a a swimming member is on dry ground", B, '(c.collected.get(name) or {}).get("swimming") is False\n',
     '(c.collected.get(name) or {}).get("swimming") is not True\n', D),
    ("a a member's old status counts", B, "            and age is not None and age <= MEMBER_DRY_FRESH_S)",
     "            and age is not None)", D),
    ("a 10 s fresh", B, "MEMBER_DRY_FRESH_S = 3.0\n", "MEMBER_DRY_FRESH_S = 10.0\n", D),
    ("a a dead member counts", B, 'return (name != c.name and isinstance(i, dict) and i.get("state") == "alive" and',
     'return (name != c.name and isinstance(i, dict) and', D),
    ("a itself counts as a member", B, 'return (name != c.name and isinstance(i, dict)', 'return (isinstance(i, dict)', D),
    ("a a member on another map counts", B,
     '            and same_map(i.get("map"), c.my.get("map")) and (c.collected.get(name) or {})',
     '            and (c.collected.get(name) or {})', D),
    ("a the main's trail of any main", B, '{"source": "main_dry", "member": name}, who=name)',
     '{"source": "main_dry", "member": name}, who=None)', D),
    ("a the main's trail without a fresh status", B,
     '    if (c.collected.get(name) or {}).get("swimming") is not False or age is None or age > DRY_FRESH_S:',
     '    if (c.collected.get(name) or {}).get("swimming") is not False:', D),
    ("a the main's trail while it swims", B,
     '    if (c.collected.get(name) or {}).get("swimming") is not False or age is None or age > DRY_FRESH_S:',
     '    if (c.collected.get(name) or {}).get("swimming") is True or age is None or age > DRY_FRESH_S:', D),
    ("a the main's trail not kept", B, "    _keep_main_dry(c)        #", "    pass        #", D),
    ("a no who filter when kept", B, "           and all(p.get(k) == v for k, v in tag.items())]", "           ]", D),
    ("a a failed point taken again", B, "        elif _failed(ep, p):\n", "        elif False:\n", D),
    ("a a refused point not failed", B, '    _fail(ep)\n    return _go(c, "refused"', '    return _go(c, "refused"', D),
    ("a a stalled point not failed", B, '    _fail(ep)\n    return _go(c, "no_progress"', '    return _go(c, "no_progress"',
     D),
    ("a no second pass when all failed", B, "        if again or not ep.get(\"failed\"):", "        if True:", D),
    ("a there without air is progress", B, "    if _d2(pos, up[\"to\"]) <= ARRIVE_YD:\n        return 0.0\n", "", D),
    ("a there judged in 3-D", B, "    if _d2(pos, up[\"to\"]) <= ARRIVE_YD:\n        return 0.0\n",
     "    if dist(pos, up[\"to\"]) <= ARRIVE_YD:\n        return 0.0\n", D),
    ("a dry_any takes a point straight above", B, "            if _d2(pos, p) > ARRIVE_YD and not _failed(ep, p)",
     "            if not _failed(ep, p)", D),
    ("a dry_any takes a failed point", B, "            if _d2(pos, p) > ARRIVE_YD and not _failed(ep, p)",
     "            if _d2(pos, p) > ARRIVE_YD", D),
    ("a nothing known: up", B, "        return HOLD    # nothing known to swim to",
     '        return {"do": "move", "pos": _up_point(pos), "why": "x"}    # nothing known to swim to', D),
    ("a nothing known: a line every look", B, '        if old is None or old["how"] != "none" or why == "first":',
     "        if True:", D),
    ("a found after none not said", B, '        why = "found"\n', "        pass\n", D),
    ("a a failed air point again", B, '        if _failed(ep, air["pos"]):\n            return None, "failed"\n', "", D),
    ("a the resend picks again", B, '    to = _up_point(c.my["pos"]) if up["how"] == "up" else up["to"]\n',
     '    return _go(c, None)\n', D),
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-small4-"))
