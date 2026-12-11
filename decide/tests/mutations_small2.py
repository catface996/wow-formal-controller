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
follow_watch / follow_stalled, the healer's and the mage's B_out_of_combat/follow_stalled row); D', the start of a
longmove walk segment (Supervisor msg_9399531c52e9: longmove/engine.py _step / _start_on / _start_clock / _start_hold,
config start_step_yd / start_group_yd / start_yd / start_s). Left out as equivalent:
B's `me_yd >= FOLLOW_STALL_ME_YD` as `>` and `main_yd < FOLLOW_STALL_MAIN_YD` as `<=` (float positions: the tests
pin 0.45 / 0.55 and 1.95 / 2.05 yd); D's `d <= START_AWAY_YD` dropped (a companion that far is beyond group_yd 30:
the straggler's wait comes first) and its `life != ALIVE` dropped (a dead member stops the move before the walk, an
unread one makes it wait).

The fix round of reviews/review-small2-20261210.md: a2-a4 / a19 follow the walk's re-send into sight_follow, a20 puts
it back into C1 (item 1); b23-b31 the walk after two re-sends that did not move it (item 2, Supervisor
msg_533b728c48fc); d23-d25 W6a's lift during the start's wait (item 3); a21 / d26 the reviewer's surviving r2 / r8
(item 5); d27-d30 D' only at the move's first walk and after a ride (the reviewer's note). Left out as equivalent in
practice: the handover's `m["follow"] = None` dropped (the move it sends clears the follow memory once accepted; only
a handover within FOLLOW_MAX_YD sends no move, which needs a main walking 2 yd a round for 6 s round a follower that
never moved).

The fix round of reviews/review-small2-followup-20261210.md (Supervisor msg_19a5fe3bbf60): a22-a24 the walk to him
ends at its point while he is farther on, and only the walk's own why makes a move its own (item 1); b33-b41 a
stall within 20 yd of where the follow was counted as refused walked at once (item 2, the stall every 19 s or so;
b23 now keeps only that walk); b32 the reviewer's surviving x5, the step that ends the stall's count (item 3, the
0.5 yd without a test). 83e7157's and 6104c14's messages and comments had items 2 and 3 the other way round.

The post-approval change after reviews/review-small2-followup2-20261210.md (Supervisor msg_7336a6783da6): b33-b42
rewritten for (1), once refused in this out-of-combat stretch every later stall walks at once, wherever it is, and
the refusal goes with a fight or once the follow moves the character from where it stood still under it (b36 the
20 yd back, b37 the count from the follow's send that the rest of a move_to fooled, b40 the reviewer's y10); a25-a37
for (2), the cap on the walks to him one after another without seeing him (a27 / a28 the cap after "arrived" / the
timeout, a29 the reviewer's y3, "arrived" before the timeout). Left out
as equivalent in practice: the stand's window allowed to begin before the follow's send (a character that stood
before it walks no rest of a move_to), and a smaller step than FOLLOW_STALL_ME_YD from the stand (a window that saw
less than that is a stand itself and moves the stand along).

The commit after reviews/review-small2-postapproval-20261210.md: b43 / b44 for item 1, after a refusal a follow that
has not moved it is a stall also while the main stands beyond FOLLOW_MAX_YD, within it never (b30 rewritten for the
line it changed); a38 the reviewer's z1 (item 2, C2_danger's walks capped too) and b45 its z8 (item 3, 0.6 yd from the
stand forgets the refusal).

The commit after reviews/review-small2-postapproval2-20261210.md: b46 / b47, on the refusal only the stall needs a
main who stands since the FOLLOW_REACT_S sample (b46 the condition dropped, b47 its 1 yd as 10 yd); b44 follows the
lines it sits between.

The commit after reviews/review-small2-postapproval3-20261210.md (F3): b48 / b49, once refused a re-send of the follow
to the same one keeps the first send's time as the window's start (b48 that undone, b49 kept for a follow on someone
else too); b14, b22 and b30 follow the lines it changed. Left out as equivalent in practice: the window from the
previous send instead of the first (old["sent"] for old.get("window", old["sent"])): with a refusal held only
b_follow sends the follow again to the same one, at least REFOLLOW_S less TICK_SLACK_S apart, so the window's first
sample (FOLLOW_STALL_S less TICK_SLACK_S old) is never older than the previous send.

After reviews/review-small2-postapproval4-20261210.md item 1 (merge-s34): b50, the kept window in _stall_goes_on (the
main stands beyond 5 yd after a refusal) undone, which no test watched (test_follow_stalled.RefusedBefore
test_the_kept_window_while_the_main_stands_beyond_5_yd now: the walk round 20, b50 round 21)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

SW = ["decide.tests.test_sight_walk", "decide.tests.test_healer", "decide.tests.test_spotlog"]
FS = ["decide.tests.test_follow_stalled", "decide.tests.test_follow_resend", "decide.tests.test_shared_follow"]
LS = ["longmove.tests.test_start"]
H = "decide/trees/healer.py"
M = "decide/trees/mage.py"
S = "decide/trees/shared.py"
E = "longmove/engine.py"
C = "longmove/config.py"

# (name, file, the line(s) as they are, the broken line(s), test modules)
MUTS = [
    # A: the walk to him instead of the server follow
    ("a1 the server follow again", H, '    return {"do": "move", "pos": to, "why": f"{why}: no line of sight, walk to him"}',
     '    return {"do": "follow", "target": p["id"], "why": f"{why}: no line of sight, follow him"}', SW),
    ("a2 not re-sent as he moves", H,
     '        act = go(c, walk_point(c, p["pos"]), f"{p[\'name\']} out of sight, {p[\'dist\']:.0f} yd: walk to him")',
     '        act = None', SW),
    ("a3 re-sent to the first point", H,
     '        act = go(c, walk_point(c, p["pos"]), f"{p[\'name\']} out of sight, {p[\'dist\']:.0f} yd: walk to him")',
     '        act = go(c, lf["to"], f"{p[\'name\']} out of sight, {p[\'dist\']:.0f} yd: walk to him")', SW),
    ("a4 the re-sent point not remembered", H, '        if act:\n            lf["to"] = act["pos"]\n        return act or HOLD',
     '        return act or HOLD', SW),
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
    ("a18 the end line without how", H, '                       sees(c, p) if p else None, how="walk", **extra)',
     '                       sees(c, p) if p else None, **extra)', SW),
    ("a19 the walking hold dropped", H, '            lf["to"] = act["pos"]\n        return act or HOLD',
     '            lf["to"] = act["pos"]\n        return act', SW),
    # review-small2-20261210 item 1: the re-send is sight_follow's (C2_danger / C4_heal), C1 only ends the walk
    ("a20 C1 re-sends the walk again (before C2 / C3)", H, '    else:\n        return None\n    end_sight_follow(c, why, p)',
     '    else:\n        act = go(c, walk_point(c, p["pos"]), f"{lf[\'name\']} out of sight: walk to him")\n'
     '        if act:\n            lf["to"] = act["pos"]\n        return act\n    end_sight_follow(c, why, p)', SW),
    # review-small2-20261210 item 5: the reviewer's surviving r2 (a switch to another writes the first walk's end line)
    ("a21 a switch writes no end line", H, '        end_sight_follow(c, f"switch to {p[\'name\']}")',
     '        c.memory.pop("los_follow", None)', SW),
    # review-small2-followup-20261210 item 1 (Supervisor msg_19a5fe3bbf60): the walk got to its point, he farther on
    ("a22 no end at the walk's point", H, '    elif dist(c.my["pos"], lf["to"]) <= ARRIVE_YD:\n        why = "arrived"\n',
     '', SW),
    ("a23 any move to the walk's point is the walk's", H,
     ' \\\n        and str(a.get("why") or "").endswith(SIGHT_WALK_WHY)', '', SW),
    ("a24 the end at its point blocks a new walk", H, '    if why in ("refused", "timeout", "gave up"):',
     '    if why in ("refused", "timeout", "gave up", "arrived"):', SW),
    # Supervisor msg_7336a6783da6 (2), review-small2-followup2-20261210: a cap on the walks to him one after another
    ("a25 the chase's clock not carried into the next walk", H,
     '    since = chase["since"] if chase and chase["id"] == p["id"] else c.now', '    since = c.now', SW),
    ("a26 the clock carried after any end", H,
     '    if why == "arrived":\n        m["los_chase"] = {', '    if True:\n        m["los_chase"] = {', SW),
    ("a27 the cap after arrived", H,
     '    elif c.now - lf.get("since", lf["t"]) >= LOS_CHASE_MAX_S:\n        why = "gave up"\n'
     '    elif c.now - lf["t"] >= LOS_FOLLOW_MAX_S:\n        why = "timeout"\n'
     '    elif dist(c.my["pos"], lf["to"]) <= ARRIVE_YD:\n        why = "arrived"\n',
     '    elif c.now - lf["t"] >= LOS_FOLLOW_MAX_S:\n        why = "timeout"\n'
     '    elif dist(c.my["pos"], lf["to"]) <= ARRIVE_YD:\n        why = "arrived"\n'
     '    elif c.now - lf.get("since", lf["t"]) >= LOS_CHASE_MAX_S:\n        why = "gave up"\n', SW),
    ("a28 the cap after the timeout", H,
     '    elif c.now - lf.get("since", lf["t"]) >= LOS_CHASE_MAX_S:\n        why = "gave up"\n'
     '    elif c.now - lf["t"] >= LOS_FOLLOW_MAX_S:\n        why = "timeout"\n',
     '    elif c.now - lf["t"] >= LOS_FOLLOW_MAX_S:\n        why = "timeout"\n'
     '    elif c.now - lf.get("since", lf["t"]) >= LOS_CHASE_MAX_S:\n        why = "gave up"\n', SW),
    ("a29 the reviewer's y3: arrived before the timeout", H,
     '    elif c.now - lf["t"] >= LOS_FOLLOW_MAX_S:\n        why = "timeout"\n'
     '    elif dist(c.my["pos"], lf["to"]) <= ARRIVE_YD:\n        why = "arrived"\n',
     '    elif dist(c.my["pos"], lf["to"]) <= ARRIVE_YD:\n        why = "arrived"\n'
     '    elif c.now - lf["t"] >= LOS_FOLLOW_MAX_S:\n        why = "timeout"\n', SW),
    ("a30 no retry block after giving up", H, '    if why in ("refused", "timeout", "gave up"):',
     '    if why in ("refused", "timeout"):', SW),
    ("a31 seeing him does not start the clock again", H, '    if lf and sees(c, lf):\n        lf["since"] = c.now\n',
     '', SW),
    ("a32 seen between two walks the chase goes on", H,
     '    if chase and (ended or sees(c, chase) or c.now - chase["t"] >=',
     '    if chase and (ended or c.now - chase["t"] >=', SW),
    ("a33 the hand-over never ends", H,
     '    if chase and (ended or sees(c, chase) or c.now - chase["t"] >= LOS_CHASE_GAP_S + S.TICK_SLACK_S):',
     '    if chase and (ended or sees(c, chase)):', SW),
    ("a34 the gave-up line without the chase's length", H,
     '    extra = {"chase_s": round(c.now - since, 1)} if why == "gave up" else {}', '    extra = {}', SW),
    ("a35 a 30 s cap", H, "LOS_CHASE_MAX_S, LOS_CHASE_GAP_S = 20.0, 3.0", "LOS_CHASE_MAX_S, LOS_CHASE_GAP_S = 30.0, 3.0",
     SW),
    ("a36 no hand-over time", H, "LOS_CHASE_MAX_S, LOS_CHASE_GAP_S = 20.0, 3.0", "LOS_CHASE_MAX_S, LOS_CHASE_GAP_S = 20.0, -1.0",
     SW),
    ("a37 the chase carried to another man", H,
     '    since = chase["since"] if chase and chase["id"] == p["id"] else c.now',
     '    since = chase["since"] if chase else c.now', SW),
    # review-small2-postapproval-20261210 item 2: the reviewer's surviving z1 (the cap only on C4_heal's walks; the
    # Supervisor: the main has no exception)
    ("a38 the reviewer's z1: C2_danger's walks without the cap", H,
     '    elif c.now - lf.get("since", lf["t"]) >= LOS_CHASE_MAX_S:',
     '    elif not lf["rule"].startswith("C2") and c.now - lf.get("since", lf["t"]) >= LOS_CHASE_MAX_S:', SW),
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
    ("b14 a follow sent inside the window counts", S,
     'if a is None or a["t"] < f.get("window", f["sent"]) - TICK_SLACK_S or not a["me"]', 'if a is None or not a["me"]',
     FS),
    ("b15 another main at the window's start", S, 'or a["id"] != main["id"] or b["id"] != main["id"]:',
     'or b["id"] != main["id"]:', FS),
    ("b16 another main a second ago", S, 'or a["id"] != main["id"] or b["id"] != main["id"]:', 'or a["id"] != main["id"]:', FS),
    ("b17 the main's walk up to now (no reaction time)", S, 'dist(a["main"], b["main"]), dist(pos, main["pos"])',
     'dist(a["main"], main["pos"]), dist(pos, main["pos"])', FS),
    ("b18 the watch keeps 2 s", S, "FOLLOW_WATCH_KEEP_S = 4.0", "FOLLOW_WATCH_KEEP_S = 2.0", FS),
    ("b19 two samples a round", S, '    if w and w[-1]["t"] >= c.now:\n        return w\n', "", FS),
    ("b20 a follow on someone else counts", S, 'or main["name"] == c.name or f.get("id") != main["id"]:',
     'or main["name"] == c.name:', FS),
    ("b21 a 2.5 s window", S, "    a = _sample_by(w, c.now - FOLLOW_STALL_S + TICK_SLACK_S)\n    on = _stall_goes_on",
     "    a = _sample_by(w, c.now - FOLLOW_STALL_S - TICK_SLACK_S)\n    on = _stall_goes_on", FS),
    ("b22 the main not read a second ago counts", S, 'or not a["main"] \\\n            or not b["main"] or a["id"]',
     'or not a["main"] \\\n            or a["id"]', FS),
    # B, review-small2-20261210 item 2 (Supervisor msg_533b728c48fc): two re-sends without a step -> as refused, walk
    ("b23 no walk after the re-sends", S, '    if (k and k["n"] >= FOLLOW_STALL_TRIES) or before:', '    if before:', FS),
    ("b24 three re-sends", S, "FOLLOW_STALL_TRIES = 2", "FOLLOW_STALL_TRIES = 3", FS),
    ("b25 the stall needs a walking main again", S, "    on = _stall_goes_on(c, a, f, main, pos)\n    if on:\n        return on\n",
     "", FS),
    ("b26 the stall goes on within 5 yd", S, "    if me_yd >= FOLLOW_STALL_ME_YD or d <= FOLLOW_MAX_YD:",
     "    if me_yd >= FOLLOW_STALL_ME_YD:", FS),
    ("b27 a step does not end the count", S,
     '    if k and (not f or f.get("id") != k["id"] or (pos and dist(pos, k["at"]) >= FOLLOW_STALL_ME_YD)):',
     '    if k and (not f or f.get("id") != k["id"]):', FS),
    ("b28 the follow's end does not end the count", S,
     '    if k and (not f or f.get("id") != k["id"] or (pos and dist(pos, k["at"]) >= FOLLOW_STALL_ME_YD)):',
     '    if k and ((pos and dist(pos, k["at"]) >= FOLLOW_STALL_ME_YD)):', FS),
    ("b29 the walk without the refused mark", S, '        m["follow"], m["follow_refused"] = None, c.now\n',
     '        m["follow"] = None\n', FS),
    ("b30 the re-sent follow's window not waited for", S,
     '    if (not k and not c.memory.get("follow_refused_once")) or a is None \\\n'
     '            or a["t"] < f.get("window", f["sent"]) - TICK_SLACK_S or not a["me"] or a["id"] != main["id"]:',
     '    if (not k and not c.memory.get("follow_refused_once")) or a is None \\\n'
     '            or not a["me"] or a["id"] != main["id"]:', FS),
    ("b31 the walk goes to a point beside the main", S, '    return go(c, main["pos"], why, FOLLOW_MOVE_S) or HOLD',
     '    return go(c, [main["pos"][0] + 2.5, main["pos"][1], main["pos"][2]], why, FOLLOW_MOVE_S) or HOLD', FS),
    # review-small2-followup-20261210 item 3: the reviewer's surviving x5 (a 5 yd step needed to end the count)
    ("b32 a bigger step needed to end the count", S,
     '    if k and (not f or f.get("id") != k["id"] or (pos and dist(pos, k["at"]) >= FOLLOW_STALL_ME_YD)):',
     '    if k and (not f or f.get("id") != k["id"] or (pos and dist(pos, k["at"]) >= 5.0)):', FS),
    # Supervisor msg_7336a6783da6 (1), review-small2-followup2-20261210 (before it msg_19a5fe3bbf60 for
    # review-small2-followup-20261210 item 2, within 20 yd): once refused in this out-of-combat stretch, every later
    # stall walks at once, wherever it is; forgotten by a fight or by the follow moving it again from a stand
    ("b33 the re-sends again after a refusal", S, '    if (k and k["n"] >= FOLLOW_STALL_TRIES) or before:',
     '    if k and k["n"] >= FOLLOW_STALL_TRIES:', FS),
    ("b34 the refusal not remembered", S, '        m["follow_refused_once"] = {"at": list(c.my["pos"]), "t": c.now}\n', '',
     FS),
    ("b35 the place is the main's", S, '        m["follow_refused_once"] = {"at": list(c.my["pos"]), "t": c.now}',
     '        m["follow_refused_once"] = {"at": list(main["pos"]), "t": c.now}', FS),
    ("b36 within 20 yd of where it was refused again", S, '    if not r or not pos:\n        return None\n    return dict(r',
     '    if not r or not pos or dist(pos, r["at"]) > 20.0:\n        return None\n    return dict(r', FS),
    ("b37 moved by the follow counted from its send (the naive way)", S,
     '    a = _sample_by(w, c.now - FOLLOW_STALL_S + TICK_SLACK_S)\n'
     '    if a and a["me"] and a["t"] >= f["sent"] - TICK_SLACK_S and dist(a["me"], pos) < FOLLOW_STALL_ME_YD:',
     '    a = next((x for x in w if x["t"] >= f["sent"] - TICK_SLACK_S and x["me"]), None)\n'
     '    if a and dist(a["me"], pos) >= FOLLOW_STALL_ME_YD:\n        m.pop("follow_refused_once")\n    elif False:', FS),
    ("b38 the follow moving it again does not forget it", S,
     '        m.pop("follow_refused_once")   # the server follow moves it again', '        pass   # the server follow', FS),
    ("b39 a fight does not forget it", S, '    if m.get("in_fight"):\n        m.pop("follow_refused_once", None)',
     '    if False:\n        m.pop("follow_refused_once", None)', FS),
    ("b40 a follow on someone else than the main counts", S,
     '    if not m.get("follow_refused_once") or not f or not pos or not main or f.get("id") != main["id"]:\n        return',
     '    if not m.get("follow_refused_once") or not f or not pos or not main:\n        return', FS),
    ("b41 the follow's end forgets it too", S,
     '        m.pop("follow_still", None)   # nothing to forget, or that send of the follow is over\n',
     '        m.pop("follow_still", None)   # nothing to forget, or that send of the follow is over\n'
     '        m.pop("follow_refused_once", None)\n', FS),
    ("b42 the stand of an older send counts", S,
     '    if not m.get("follow_refused_once") or not f or (st and f.get("sent") != st["sent"]):',
     '    if not m.get("follow_refused_once") or not f:', FS),
    # review-small2-postapproval-20261210 item 1: after a refusal a follow that has not moved it is a stall also while
    # the main stands beyond FOLLOW_MAX_YD (_stall_goes_on), within it never
    ("b43 after a refusal the stall needs a walking main (the leftover)", S,
     '    if (not k and not c.memory.get("follow_refused_once")) or a is None', '    if not k or a is None', FS),
    ("b44 after a refusal the stall goes on within 5 yd", S,
     '    if me_yd >= FOLLOW_STALL_ME_YD or d <= FOLLOW_MAX_YD:\n        return None\n    if not k:',
     '    if me_yd >= FOLLOW_STALL_ME_YD or (k and d <= FOLLOW_MAX_YD):\n        return None\n    if not k:', FS),
    # review-small2-postapproval-20261210 item 3: the reviewer's surviving z8 (a 1 yd step to forget the refusal)
    ("b45 the reviewer's z8: a 1 yd step forgets the refusal", S,
     '    elif st and dist(pos, st["at"]) >= FOLLOW_STALL_ME_YD:', '    elif st and dist(pos, st["at"]) >= 1.0:', FS),
    # review-small2-postapproval2-20261210: on the refusal only, the stall needs a main who stands since the
    # FOLLOW_REACT_S sample; one who just set off is the first rule's (its 1 s for a follow a round late)
    ("b46 after a refusal a main who just set off counts (the condition dropped)", S,
     '    if not k:   # on the refusal only: a main who stands (review-small2-postapproval2-20261210)\n',
     '    if False:\n', FS),
    ("b47 after a refusal a main who set off under 10 yd stands", S,
     '        if not b or not b["main"] or b["id"] != main["id"] or dist(b["main"], main["pos"]) >= FOLLOW_STILL_YD:',
     '        if not b or not b["main"] or b["id"] != main["id"] or dist(b["main"], main["pos"]) >= 10.0:', FS),
    # review-small2-postapproval3-20261210 F3: once refused, a re-send of the follow to the same one keeps the first
    # send's time as the window's start (learn_common, memory["follow"]["window"])
    ("b48 once refused a re-send restarts the window (F3 undone)", S,
     '            if old and old.get("id") == a.get("target") and m.get("follow_refused_once"):\n'
     '                m["follow"]["window"] = old.get("window", old["sent"])\n', '', FS),
    ("b49 the kept window goes over to a follow on someone else", S,
     '            if old and old.get("id") == a.get("target") and m.get("follow_refused_once"):',
     '            if old and m.get("follow_refused_once"):', FS),
    # review-small2-postapproval4-20261210 item 1: the kept window in _stall_goes_on (the main stands beyond 5 yd)
    ("b50 the stand beyond 5 yd from the re-send's time (F3 undone there)", S,
     '            or a["t"] < f.get("window", f["sent"]) - TICK_SLACK_S or not a["me"] or a["id"] != main["id"]:',
     '            or a["t"] < f["sent"] - TICK_SLACK_S or not a["me"] or a["id"] != main["id"]:', FS),
    # D': the start of a walk segment (longmove/engine.py _step / _start_on / _start_clock / _start_hold)
    ("d1 no short steps at the start", E, '        if c["start_step_yd"] and self._start_on():', '        if False:', LS),
    ("d2 the start step over a shorter step_yd", E, '            return min(c["step_yd"], c["start_step_yd"])',
     '            return c["start_step_yd"]', LS),
    ("d3 the start step also swimming", E,
     '        if (mem.get(self.main) or {}).get("swimming"):\n            return c["swim_step_yd"]\n'
     '        if c["start_step_yd"] and self._start_on():\n            return min(c["step_yd"], c["start_step_yd"])\n',
     '        if c["start_step_yd"] and self._start_on():\n            return min(c["step_yd"], c["start_step_yd"])\n'
     '        if (mem.get(self.main) or {}).get("swimming"):\n            return c["swim_step_yd"]\n', LS),
    ("d4 no wait before a step", E, '        if (new or again) and self._start_hold(mem, now):', '        if False:', LS),
    ("d5 the first step not waited for", E,
     '        if self._start_hold(mem, self.deps.clock()):\n            return                                  # ... unless',
     '        if False:\n            return                                  # ... unless', LS),
    ("d6 the radius below follow_yd", E, '        r = max(c["start_group_yd"], c["follow_yd"])', '        r = c["start_group_yd"]', LS),
    ("d7 the radius 15 yd (the example)", C, '    "start_group_yd": (8.0, 0.0, 80.0),', '    "start_group_yd": (15.0, 0.0, 80.0),', LS),
    ("d8 another map counts", E,
     '            if here is not None and m.get("map") is not None and m["map"] != here:\n                continue\n', '', LS),
    ("d9 the wait never ends", E, '        if now - w["start_wait"] > c["straggle_max_s"]:', '        if False:', LS),
    ("d10 the wait's clock restarts every tick", E, '        if w.get("start_wait") is None:\n            w["start_wait"] = now',
     '        if True:\n            w["start_wait"] = now', LS),
    ("d11 a fight does not start the wait again", E,
     '            self.w["start_wait"] = None     # D\': the start\'s wait', '            pass     # D\': the start\'s wait', LS),
    ("d12 a water wait does not start it again", E, '                w["start_wait"] = None              # (D\': nor',
     '                pass              # (D\': nor', LS),
    ("d13 no end by distance", E, '        if (c["start_yd"] and yd >= c["start_yd"]) or (c["start_s"] and used >= c["start_s"]):',
     '        if (c["start_s"] and used >= c["start_s"]):', LS),
    ("d14 no end by time", E, '        if (c["start_yd"] and yd >= c["start_yd"]) or (c["start_s"] and used >= c["start_s"]):',
     '        if (c["start_yd"] and yd >= c["start_yd"]):', LS),
    ("d15 waiting counts as walking", E, '        if not fresh and w.get("start_tick") is not None:',
     '        if w.get("start_tick") is not None:', LS),
    ("d16 both limits 0 still a start", E,
     '        if not w or w.get("start_done") or not (c["start_yd"] or c["start_s"]):', '        if not w or w.get("start_done"):', LS),
    ("d17 the end not latched", E, '            w["start_done"] = True\n', '', LS),
    ("d18 no resume line", E, '            self.log("resume", key="start", after_s=round(now - w["start_wait"], 1))\n', '', LS),
    ("d19 the wait under the group key", E, '        self._wait("start", f"刚出发', '        self._wait("group", f"刚出发', LS),
    ("d20 no start point", E, '        if w.get("start_at") is None:\n            w["start_at"] = list(mp)', '        if False:\n            pass', LS),
    ("d21 the clock never runs", E, '        self._start_clock(now, fresh)\n', '', LS),
    ("d22 the default step 40", C, '    "start_step_yd": (15.0, 0.0, 140.0),', '    "start_step_yd": (40.0, 0.0, 140.0),', LS),
    # review-small2-20261210 item 3: W6a's lift while the start waits for a companion
    ("d23 the lift skipped in the start's wait", E,
     '            if lift and not self._held(self.main):\n                self._send_step(mp, w["sent"], again=True, lift=True)\n'
     '            return', '            return', LS),
    ("d24 the start's lift not held for the backoff", E, '            if lift and not self._held(self.main):',
     '            if lift:', LS),
    ("d25 the start's lift a step farther", E,
     '                self._send_step(mp, w["sent"], again=True, lift=True)\n            return',
     '                self._send_step(mp, carrot, again=True, lift=True)\n            return', LS),
    # review-small2-20261210 item 5: the reviewer's surviving r8 (the start's wait names the farthest companion)
    ("d26 the start's wait names the nearest", E, "        n, d, p = max(loose, key=lambda x: x[1])",
     "        n, d, p = min(loose, key=lambda x: x[1])", LS),
    # review-small2-20261210, the reviewer's note: D' at the move's first walk and after a ride, not walk after walk
    ("d27 a walk after a walk starts slow too", E, '"start_done": not self._start_due(),', '"start_done": False,', LS),
    ("d28 no start after a ride", E,
     '        return (self.segments[self.seg_i - 1] or {}).get("kind") in START_AFTER', '        return False', LS),
    ("d29 no start at the move's first walk", E, "        if self.seg_i == 0:\n            return True\n        return (self",
     "        if False:\n            return True\n        return (self", LS),
    ("d30 a link is no ride", E, 'START_AFTER = ("fly", "boat", "link")', 'START_AFTER = ("fly", "boat")', LS),
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-small2-"))
