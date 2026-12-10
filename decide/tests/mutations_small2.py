"""Mutation runs for the small batch small-2 (Supervisor msg_e36503f2ceac). Not a test module (unittest discover only
collects test*.py): run it by hand from the project root,
    python decide/tests/mutations_small2.py [--keep] [NAME ...]
The harness is mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of the selected
mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: A, in a fight the healer walks to where someone out of its sight stands instead of the server follow on him
(decide/trees/healer.py sight_follow / c1_sight_follow / sight_walk_lost); B, out of combat a server follow the guard
believes on that does not move the character while the main walks off is sent again at once (decide/trees/shared.py
follow_watch / follow_stalled, the healer's and the mage's B_out_of_combat/follow_stalled row). Left out as equivalent:
B's `me_yd >= FOLLOW_STALL_ME_YD` as `>` and `main_yd < FOLLOW_STALL_MAIN_YD` as `<=` (float positions: the tests
pin 0.45 / 0.55 and 1.95 / 2.05 yd)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

SW = ["decide.tests.test_sight_walk", "decide.tests.test_healer", "decide.tests.test_spotlog"]
FS = ["decide.tests.test_follow_stalled", "decide.tests.test_follow_resend", "decide.tests.test_shared_follow"]
H = "decide/trees/healer.py"
M = "decide/trees/mage.py"
S = "decide/trees/shared.py"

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
    # B: the follow believed on that does not move it, sent again at once
    ("b1 the healer has no row", H, "          S.FOLLOW_STALLED,\n", "", FS),
    ("b2 the mage has no row", M, "          S.FOLLOW_STALLED,\n", "", FS),
    ("b3 the healer keeps no watch", H, "    S.follow_watch(c)  # where it", "    pass  # where it", FS),
    ("b4 the mage keeps no watch", M, "    S.follow_watch(c)  # where it", "    pass  # where it", FS),
    ("b5 no reaction time (the literal 2 s)", S, "FOLLOW_STALL_S, FOLLOW_STALL_MAIN_YD, FOLLOW_STALL_ME_YD, FOLLOW_REACT_S = 2.0, 2.0, 0.5, 1.0",
     "FOLLOW_STALL_S, FOLLOW_STALL_MAIN_YD, FOLLOW_STALL_ME_YD, FOLLOW_REACT_S = 2.0, 2.0, 0.5, 0.0", FS),
    ("b6 a 3 s window", S, "FOLLOW_STALL_S, FOLLOW_STALL_MAIN_YD, FOLLOW_STALL_ME_YD, FOLLOW_REACT_S = 2.0, 2.0, 0.5, 1.0",
     "FOLLOW_STALL_S, FOLLOW_STALL_MAIN_YD, FOLLOW_STALL_ME_YD, FOLLOW_REACT_S = 3.0, 2.0, 0.5, 1.0", FS),
    ("b7 the main 3 yd", S, "FOLLOW_STALL_S, FOLLOW_STALL_MAIN_YD, FOLLOW_STALL_ME_YD, FOLLOW_REACT_S = 2.0, 2.0, 0.5, 1.0",
     "FOLLOW_STALL_S, FOLLOW_STALL_MAIN_YD, FOLLOW_STALL_ME_YD, FOLLOW_REACT_S = 2.0, 3.0, 0.5, 1.0", FS),
    ("b8 the follower 1 yd", S, "FOLLOW_STALL_S, FOLLOW_STALL_MAIN_YD, FOLLOW_STALL_ME_YD, FOLLOW_REACT_S = 2.0, 2.0, 0.5, 1.0",
     "FOLLOW_STALL_S, FOLLOW_STALL_MAIN_YD, FOLLOW_STALL_ME_YD, FOLLOW_REACT_S = 2.0, 2.0, 1.0, 1.0", FS),
    ("b9 also while drinking", S, "    if drinking(c) or breath.stuck(c) or breath.surfaced_lately(c):\n        return None\n    w = m",
     "    if breath.stuck(c) or breath.surfaced_lately(c):\n        return None\n    w = m", FS),
    ("b10 also stuck under water", S, "    if drinking(c) or breath.stuck(c) or breath.surfaced_lately(c):\n        return None\n    w = m",
     "    if drinking(c) or breath.surfaced_lately(c):\n        return None\n    w = m", FS),
    ("b11 also just surfaced", S, "    if drinking(c) or breath.stuck(c) or breath.surfaced_lately(c):\n        return None\n    w = m",
     "    if drinking(c) or breath.stuck(c):\n        return None\n    w = m", FS),
    ("b12 also within 5 yd of a main that stands", S,
     '    if d <= FOLLOW_MAX_YD and dist(b["main"], main["pos"]) < FOLLOW_STILL_YD:\n        return None   # within',
     '    if False:\n        return None   # within', FS),
    ("b13 never within 5 yd", S, '    if d <= FOLLOW_MAX_YD and dist(b["main"], main["pos"]) < FOLLOW_STILL_YD:',
     '    if d <= FOLLOW_MAX_YD:', FS),
    ("b14 a follow sent inside the window counts", S, 'if a is None or a["t"] < f["sent"] - TICK_SLACK_S or not a["me"]',
     'if a is None or not a["me"]', FS),
    ("b15 another main at the window's start", S, 'or a["id"] != main["id"] or b["id"] != main["id"]:',
     'or b["id"] != main["id"]:', FS),
    ("b16 another main a second ago", S, 'or a["id"] != main["id"] or b["id"] != main["id"]:', 'or a["id"] != main["id"]:', FS),
    ("b17 the main's walk up to now (no reaction time)", S, 'dist(a["main"], b["main"]), dist(pos, main["pos"])',
     'dist(a["main"], main["pos"]), dist(pos, main["pos"])', FS),
    ("b18 the watch keeps 2 s", S, "FOLLOW_WATCH_KEEP_S = 4.0", "FOLLOW_WATCH_KEEP_S = 2.0", FS),
    ("b19 two samples a round", S, '    if w and w[-1]["t"] >= c.now:\n        return w\n', "", FS),
    ("b20 a follow on someone else counts", S, 'or main["name"] == c.name or f.get("id") != main["id"]:',
     'or main["name"] == c.name:', FS),
    ("b21 a 2.5 s window", S, "    a = _sample_by(w, c.now - FOLLOW_STALL_S + TICK_SLACK_S)",
     "    a = _sample_by(w, c.now - FOLLOW_STALL_S - TICK_SLACK_S)", FS),
    ("b22 the main not read a second ago counts", S, 'or not a["main"] or not b["main"] \\', 'or not a["main"] \\', FS),
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-small2-"))
