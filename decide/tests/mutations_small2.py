"""Mutation runs for the small batch small-2 (Supervisor msg_e36503f2ceac). Not a test module (unittest discover only
collects test*.py): run it by hand from the project root,
    python decide/tests/mutations_small2.py [--keep] [NAME ...]
The harness is mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of the selected
mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: A, in a fight the healer walks to where someone out of its sight stands instead of the server follow on him
(decide/trees/healer.py sight_follow / c1_sight_follow / sight_walk_lost)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

SW = ["decide.tests.test_sight_walk", "decide.tests.test_healer", "decide.tests.test_spotlog"]
H = "decide/trees/healer.py"

# (name, file, the line(s) as they are, the broken line(s), test modules)
MUTS = [
    # A: the walk to him instead of the server follow
    ("a1 the server follow again", H, '    return {"do": "move", "pos": to, "why": f"{why}: no line of sight, walk to him"}',
     '    return {"do": "follow", "target": p["id"], "why": f"{why}: no line of sight, follow him"}', SW),
    ("a2 not re-sent as he moves", H,
     '        act = go(c, walk_point(c, p["pos"]), f"{lf[\'name\']} out of sight, {p[\'dist\']:.0f} yd: walk to him")',
     '        act = None', SW),
    ("a3 re-sent to the first point", H,
     '        act = go(c, walk_point(c, p["pos"]), f"{lf[\'name\']} out of sight, {p[\'dist\']:.0f} yd: walk to him")',
     '        act = go(c, lf["to"], f"{lf[\'name\']} out of sight, {p[\'dist\']:.0f} yd: walk to him")', SW),
    ("a4 the re-sent point not remembered", H, '        if act:\n            lf["to"] = act["pos"]\n        return act',
     '        return act', SW),
    ("a5 its own z", H, "    z = pos[2] if len(pos) > 2 and pos[2] is not None else c.my[\"pos\"][2]",
     "    z = c.my[\"pos\"][2]", SW),
    ("a6 a refusal not seen", H, '        return "refused" if r.get("ok") is False else None', '        return None', SW),
    ("a7 a refusal counts as broken", H, '        return "refused" if r.get("ok") is False else None',
     '        return "broken" if r.get("ok") is False else None', SW),
    ("a8 another walk does not break it", H, '    return "broken" if took else None', '    return None', SW),
    ("a9 a refused other walk breaks it", H, '    return "broken" if took else None', '    return "broken"', SW),
    ("a10 a dry run's walk does not break it", H,
     '    took = r.get("ok") is True or (r.get("ok") is None and bool(r.get("dry_run")))',
     '    took = r.get("ok") is True', SW),
    ("a11 a follow does not break it", H, 'or a.get("do") not in ("move", "follow"):', 'or a.get("do") not in ("move",):',
     SW),
    ("a12 an older action breaks it", H, '    if not isinstance(t, (int, float)) or t < lf["t"] or a.get("do")',
     '    if not isinstance(t, (int, float)) or a.get("do")', SW),
    ("a13 the fight's end does not end it", H, '        lost = "fight over" if ended else sight_walk_lost(c, lf)',
     '        lost = sight_walk_lost(c, lf)', SW),
    ("a14 casts bars while walking to him", H,
     '            c.flags["walking"] = True  # it walks to him: no cast bar', '            pass  # it walks to him: no cast bar',
     SW),
    ("a15 no stop at the end", H,
     '        return S.stop_here(c, f"walked to {lf[\'name\']} out of sight: {why}")', '        return None', SW),
    ("a16 a stop also when it is not walking", H, '    if mv and dist(mv["to"], lf["to"]) <= 0.01:', '    if True:', SW),
    ("a17 the positioning line without how", H,
     '    spotlog.follow(c, rule, p["name"], f"{why}: no line of sight", p["dist"], how="walk", to=to)',
     '    spotlog.follow(c, rule, p["name"], f"{why}: no line of sight", p["dist"], to=to)', SW),
    ("a18 the end line without how", H, '                       sees(c, p) if p else None, how="walk")',
     '                       sees(c, p) if p else None)', SW),
    ("a19 the walking hold dropped", H, '    if lf and lf["id"] == p["id"]:\n        return HOLD',
     '    if False:\n        return HOLD', SW),
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-small2-"))
