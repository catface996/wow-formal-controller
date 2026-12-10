"""Mutation runs for the small batch small-3 (Supervisor msg_e1fbdb931e51 / msg_62793c5505ad, answer msg_b388942eb71d:
the 2026-12-10 02:06-02:12 Auberdine ship). Not a test module (unittest discover only collects test*.py): run it by hand
from the project root,
    python decide/tests/mutations_small3.py [--keep] [NAME ...]
The harness is mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of the selected
mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: i1 the walk to a ship's pier ends at the land wait point, the wait moves to the walk's last dry checkpoint
when that point is in the water, and those the ship docked around board with board_transport once it docked
(longmove/engine.py _ship_wait_cut, _track_dry, _land_check, _carried); i2 before the ship sails every member counted
aboard who swims, whose breath drains or who stands 1.5 yd below the main gets board_transport again, then move_to the
main, and while it sails one deck_breath line a member (engine.py _deck_check); i3 a guard gated on a transport whose
own breath drains logs one {"breath": "aboard"} line an episode, nothing done (decide/gate.py aboard_breath, runner.py
gate_note, trees/breath.py bar)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

E = "longmove/engine.py"
SW = ["longmove.tests.test_engine.ShipWaitPoint"]
RD = ["longmove.tests.test_engine.ShipWaitPoint", "longmove.tests.test_engine.Riding"]   # and the rules from before
DC = ["longmove.tests.test_engine.DeckCheck"]
G, RN, BR = "decide/gate.py", "decide/runner.py", "decide/trees/breath.py"
GT = ["decide.tests.test_gate"]

# (name, file, the line(s) as they are, the broken line(s), test modules)
MUTS = [
    # item 1: the walk ends at the wait point
    ("i1 no cut: the walk to the pier as before", E, "        self._ship_wait_cut(seg, mp)                # small-3",
     "        pass                                        # small-3", SW),
    ("i1 the cut keeps the 40 yd tolerance", E, "w.update(path=cut, target=wp, tol=SHIP_WAIT_TOL_YD,",
     "w.update(path=cut, target=wp, tol=40.0,", SW),
    ("i1 the cut keeps the pier as the target", E, "w.update(path=cut, target=wp, tol=SHIP_WAIT_TOL_YD,",
     "w.update(path=cut, target=w[\"target\"], tol=SHIP_WAIT_TOL_YD,", SW),
    ("i1 past the path's end: the ring point off the route", E,
     "        cut = list(path) if k == 0 else path[:keep + 1] + [wp]", "        cut = path[:keep + 1] + [wp]", SW),
    ("i1 the cut one checkpoint short", E, "        cut = list(path) if k == 0 else path[:keep + 1] + [wp]",
     "        cut = list(path) if k == 0 else path[:keep] + [wp]", SW),
    ("i1 a zeppelin cut too", E, '        return "飞艇" not in name and "zeppelin" not in name.lower()',
     "        return True", SW),
    # the last dry checkpoint
    ("i1 no dry checkpoint kept", E, "        self._track_dry(mm)                       # small-3",
     "        pass                                      # small-3", SW),
    ("i1 dry checkpoint: any height", E,
     "                and abs(path[k][2] - d[\"pos\"][2]) <= DRY_DZ_YD]", "                ]", SW),
    ("i1 dry checkpoint: past the one it walks to", E, "        near = [k for k in range(i + 1) if",
     "        near = [k for k in range(len(path)) if", SW),
    ("i1 dry checkpoint: the first, not the last", E, '            w["dry_pt"] = {"at": list(path[near[-1]]), "t": d["t"]}',
     '            w["dry_pt"] = {"at": list(path[near[0]]), "t": d["t"]}', SW),
    ("i1 dry checkpoint: another map counts", E,
     '        if not path or not d or d.get("map") is None or d.get("map") != mm.get("map") or not self._ship_seg(nxt):',
     '        if not path or not d or not self._ship_seg(nxt):', SW),
    # the water check at the wait point
    ("i1 no water check", E, "            self._land_check(v, mem, mp, now)                  # small-3",
     "            pass                                               # small-3", SW),
    ("i1 the water check with a stale status", E,
     "            if d3(mp, land) > 12.0 or self._air(mm) is None:", "            if d3(mp, land) > 12.0:", SW),
    ("i1 the water check on a status from before the stage", E,
     '            if num(v.get("ts"), now) - num(mm.get("status_age_s"), 0.0) < r["t0"]:', "            if False:", SW),
    ("i1 a dry spot moves too", E, '            if not mm.get("swimming"):\n                return',
     '            if False:\n                return', SW),
    ("i1 no walk back to a dry wait point", E,
     '        if r.get("land_how") in ("dry", "back") and not main_deck and r.get("land") is not None \\\n'
     '                and d3(mp, r["land"]) > 3.0:',
     "        if False:", SW),
    # docked around: wait until it docked, then all board
    ("i1 no wait while it comes in", E, "        if arriving:                                   # small-3",
     "        if False:                                      # small-3", SW),
    ("i1 the carried ones not boarded again", E, "                walked = [n for n in stable if n not in carried]",
     "                walked = list(stable)", SW),
    ("i1 a flag just after it sailed counts as carried", E,
     "                    (not docked and now - last > settle) or",
     "                    (not docked) or", SW),
    ("i1 the docking not kept", E, "        if docked:\n            seen[cid] = now\n            return []",
     "        if docked:\n            return []", SW),
    ("i1 a tram / zeppelin carried too", E, '        if car is None or car.get("type") != "ship":\n            return []',
     "        if car is None:\n            return []", SW),
    ("i1 all refused: their flags do not count", E,
     '                if not r["boarded"] and aboard:                # all refused',
     '                if False:                                      # all refused', SW),
    # item 2: the deck check before it sails, the key line while it sails
    ("i2 no check in the ride", E,
     '                fixing = self._deck_check(v, mem, car, now, sorted(r["boarded"]), at_origin=docked_here,\n'
     "                                          sails_in=self._sails_in(car, age))",
     "                fixing = []", DC),
    ("i2 no check in the board stage", E,
     '                fixing = self._deck_check(v, mem, car, now, sorted(r["boarded"]),   # small-3 item 2\n'
     '                                          at_origin=car is not None and car.get("state") == "docked",\n'
     "                                          sails_in=self._sails_in(car, age))",
     "                fixing = []", DC),
    ("i2 no check on deck without time to board", E,
     "        fixing = (self._deck_check(v, mem, car, now, stable, at_origin=True, sails_in=left)   # small-3 item 2",
     "        fixing = ([]   # small-3 item 2", DC),
    ("i2 no z check", E,
     '            w = why[n] + (["low"] if ref is not None and n != ref_n and p[2] < ref[2] - DECK_LOW_YD else [])',
     "            w = why[n]", DC),
    ("i2 2 yd below", E, "DECK_LOW_YD, DECK_FIX_S = 1.5, 3.0", "DECK_LOW_YD, DECK_FIX_S = 2.0, 3.0", DC),
    ("i2 1 yd below", E, "DECK_LOW_YD, DECK_FIX_S = 1.5, 3.0", "DECK_LOW_YD, DECK_FIX_S = 1.0, 3.0", DC),
    ("i2 2 s between the fixes", E, "DECK_LOW_YD, DECK_FIX_S = 1.5, 3.0", "DECK_LOW_YD, DECK_FIX_S = 1.5, 2.0", DC),
    ("i2 the main always the reference", E,
     "        if self.main in aboard and main_p is not None and not why.get(self.main):",
     "        if main_p is not None:", DC),
    ("i2 the lowest right one the reference", E, '            ref_n = max(fine, key=lambda n: pt(mem[n]["pos"])[2], default=None)',
     '            ref_n = min(fine, key=lambda n: pt(mem[n]["pos"])[2], default=None)', DC),
    ("i2 a stale status counts", E, "            if self._air(m) is not None:\n                if m.get(\"swimming\"):",
     "            if True:\n                if m.get(\"swimming\"):", DC),
    ("i2 judged at once after the board", E,
     "        judged = [n for n in aboard if now - since(n) >= settle and",
     "        judged = [n for n in aboard if", DC),
    ("i2 no on-board time at the board", E,
     '                r.setdefault("on_t", {})[n] = now          # small-3 item 2', "                pass  # small-3 item 2", DC + SW),
    ("i2 only board, never move", E,
     '            how = "move" if st["tries"] % 2 and ref is not None and ref_n != n and not late else "board"',
     '            how = "board"', DC),
    ("i2 move first", E,
     '            how = "move" if st["tries"] % 2 and ref is not None and ref_n != n and not late else "board"',
     '            how = "board" if st["tries"] % 2 and ref is not None and ref_n != n and not late else "move"', DC),
    ("i2 a held one goes anyway", E, "            if now - st[\"t\"] < DECK_FIX_S or self._held(n):",
     "            if now - st[\"t\"] < DECK_FIX_S:", DC),
    ("i2 the fix while it sails", E, "            if not at_origin:\n                coming =",
     "            if False:\n                coming =", DC),
    ("i2 a key line every tick", E, '                if "breath" in w and n not in r.setdefault("deck_breath", set()):',
     '                if "breath" in w:', DC),
    ("i2 a key line while it comes in", E, "                if coming:\n                    continue",
     "                if False:\n                    continue", DC),
    ("i2 seconds left not counted down", E,
     "                    self.log(\"deck_breath\", member=n, left_s=round(max(0.0, left - age)) if left is not None else None,",
     "                    self.log(\"deck_breath\", member=n, left_s=round(left) if left is not None else None,", DC),
    ("i2 no deck_ok", E, '                    deck.pop(n)\n                    self.log("deck_ok",',
     '                    deck.pop(n)\n                    (lambda *a, **k: None)("deck_ok",', DC),
    ("i2 a zeppelin checked", E, '        if r.get("car_type") != "ship":\n            return []',
     "        if False:\n            return []", DC),
    ("i2 a split while fixed on deck", E,
     '                   and not (docked_here and n in (r.get("deck") or {}))]', "                   ]", DC),
    ("i2 off the deck under a fix is no fault", E,
     '            if n in deck and not m.get("transport"):\n                w.append("off")',
     '            if False:\n                w.append("off")', DC),
    # item 3: the transport stop's note, one breath line an episode
    ("i3 no note", G, '        return Stop("transport", "keep", {}, note)', '        return Stop("transport", "keep", {})', GT),
    ("i3 a failing note fails the round", G, "        except Exception as e:  # noqa: BLE001  a note never changes the stop",
     "        except ZeroDivisionError as e:  # noqa: BLE001  a note never changes the stop", GT),
    ("i3 a recovering bar noted", G, '    if not r or not r.get("draining"):', "    if not r:", GT),
    ("i3 the bar's own seconds", BR, "    return {\"left_s\": round(max(0.0, raw - age_s) if draining else raw, 1), \"raw_s\": raw,",
     "    return {\"left_s\": round(raw, 1), \"raw_s\": raw,", GT),
    ("i3 the age without the round's", BR,
     "    age_s = float(age) + (max(0.0, now - float(src)) if _num(src) else 0.0)", "    age_s = float(age)", GT),
    ("i3 any status age", BR, "    if age_s > STALE_S:\n        return {\"stale\": True, \"age_s\": round(age_s, 1)}\n    b = me",
     "    if False:\n        return {\"stale\": True, \"age_s\": round(age_s, 1)}\n    b = me", GT),
    ("i3 a line every round", RN, "        if key is not None and key != self.noted:", "        if key is not None:", GT),
    ("i3 the episode never ends", RN, "        self.noted = key\n", "        self.noted = key or self.noted\n", GT),
    ("i3 a round of the tree does not end it", RN, "        else:\n            self.gate_note(None, info)",
     "        else:\n            pass", GT),
    ("i3 the note before the stop's line", RN, "            self.observe(stop, now0)\n            self.gate_note(stop, info)",
     "            self.gate_note(stop, info)\n            self.observe(stop, now0)", GT),
    ("i3 the note as an observe line", RN, '            self.log({**note, "src": (info.get("source") or {}).get("seq"),',
     '            self.log({**note, "observe": stop.why, "src": (info.get("source") or {}).get("seq"),', GT),
    # fix round (review-small3-20261210) item 1: no move_to without time for the way back before it sails
    ("f1 move_to whatever the time left", E, ' and ref_n != n and not late else "board"',
     ' and ref_n != n else "board"', DC),
    ("f1 no departs_in_sec counts as time enough", E,
     "            late = sails_in is None or sails_in < DECK_FIX_S + settle + DECK_MOVE_MARGIN_S",
     "            late = sails_in is not None and sails_in < DECK_FIX_S + settle + DECK_MOVE_MARGIN_S", DC),
    ("f1 settle not in the time", E,
     "            late = sails_in is None or sails_in < DECK_FIX_S + settle + DECK_MOVE_MARGIN_S",
     "            late = sails_in is None or sails_in < DECK_FIX_S + DECK_MOVE_MARGIN_S", DC),
    ("f1 no margin", E, "DECK_MOVE_MARGIN_S = 2.0", "DECK_MOVE_MARGIN_S = 0.0", DC),
    ("f1 the ride's check: always time", E,
     "at_origin=docked_here,\n                                          sails_in=self._sails_in(car, age))",
     "at_origin=docked_here,\n                                          sails_in=99.0)", DC),
    ("f1 the board stage's check: always time", E,
     'car.get("state") == "docked",\n                                          sails_in=self._sails_in(car, age))',
     'car.get("state") == "docked",\n                                          sails_in=99.0)', DC),
    ("f1 the reading's age not taken off", E,
     "        return x - age if isinstance(x, (int, float)) and not isinstance(x, bool) else None",
     "        return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None", DC),
    # fix round item 2 (Supervisor msg_09bdbef6c2cc): a dry point up to 250 yd, only when the walk back to the pier
    # point takes less than half the stop's docked time (ship_dock_s); one ship missed from there: back to the wait point
    ("f2 no 250 yd cap", E, 'else "far" if dry_yd > DRY_MAX_YD', 'else "far" if False', SW),
    ("f2 cap 80 yd", E, "DRY_MAX_YD, SWIM_YD_S = 250.0, 4.35", "DRY_MAX_YD, SWIM_YD_S = 80.0, 4.35", SW),
    ("f2 no time rule", E, '            else "slow" if walk["walk_s"] >= dock_s / 2.0 else None)',
     "            else None)", SW),
    ("f2 the whole docked time, not half", E, '            else "slow" if walk["walk_s"] >= dock_s / 2.0 else None)',
     '            else "slow" if walk["walk_s"] >= dock_s else None)', SW),
    ("f2 swum at run speed", E, "DRY_MAX_YD, SWIM_YD_S = 250.0, 4.35", "DRY_MAX_YD, SWIM_YD_S = 250.0, 7.0", SW),
    ("f2 land at swim speed", E, '"walk_s": round(land / RUN_YD_S + (walk - land) / SWIM_YD_S, 1)',
     '"walk_s": round(land / SWIM_YD_S + (walk - land) / SWIM_YD_S, 1)', SW),
    ("f2 the straight line, not the route", E,
     "            walk = off + rest + (d3(path[-1], pier) if tail is None else float(tail))",
     "            walk = d3(dry, pier)", SW),
    ("f2 nothing past the wait point", E,
     "            walk = off + rest + (d3(path[-1], pier) if tail is None else float(tail))",
     "            walk = off + rest", SW),
    ("f2 no land part", E, "                    land = off + rest - rest_d", "                    land = 0.0", SW),
    ("f2 land past the last dry spot", E, "                if off_d <= self.cfg[\"reach_yd\"] and rest_d < rest:",
     "                if True:", SW),
    ("f2 the table not read", E, "        if near:\n            e = min(near,", "        if False:\n            e = min(near,", SW),
    ("f2 the segment's path not first", E,
     "            e = min(near, key=lambda e: (e.get(\"path\") != path, d2(e[\"at\"], pier)))",
     "            e = min(near, key=lambda e: d2(e[\"at\"], pier))", SW),
    ("f2 any stop counts", E, "                if pier is not None and d2(e[\"at\"], pier) <= self.cfg[\"ship_near_yd\"]]",
     "                if pier is not None]", SW),
    ("f2 default 60 s", "longmove/config.py", '    "ship_dock_default_s": (30.0, 5.0, 600.0),',
     '    "ship_dock_default_s": (60.0, 5.0, 600.0),', SW),
    ("f2 Feathermoon 60 s", "longmove/config.py", '"at": [-4197.3, 3286.6], "s": 30,', '"at": [-4197.3, 3286.6], "s": 60,', SW),
    ("f2 a bad table taken", "longmove/config.py", "        return isinstance(v, list) and all(_dock_entry(e) for e in v)",
     "        return isinstance(v, list)", SW),
    ("f2 no miss rule", E, "        self._dry_miss(car, docked)                    # fix round item 2",
     "        pass                                           # fix round item 2", SW),
    ("f2 the miss: no walk back", E, '            r.update(land=back, land_how="back", dry_ship=None)',
     '            r.update(land=back, land_how="old", dry_ship=None)', SW),
    ("f2 a miss without a docking seen", E, "        if docked and before is False:\n            r[\"dry_ship\"]",
     "        if True:\n            r[\"dry_ship\"]", SW),
    # fix round item 3: the review's lows (item 6: a flag shown only once it docked; item 7: its surviving mutants
    # r1 r7 r8 r23 r24 r25 r15, and r2 r13 it killed, here with today's lines)
    ("f3 a flag shown once it docked is a walk on deck", E,
     "                    (not docked and now - last > settle) or (came_in and now - first[cid] <= settle)):",
     "                    (not docked and now - last > settle)):", DC),
    ("f3 once it docked without one taken while it came in", E,
     "        came_in = docked and any(t < first[cid] for t in carried.values())",
     "        came_in = docked", DC + ["longmove.tests.test_engine.Backoff"]),
    ("f3 any time after it docked", E,
     "                    (not docked and now - last > settle) or (came_in and now - first[cid] <= settle)):",
     "                    (not docked and now - last > settle) or came_in):", DC + RD),
    ("r1 under a fix no split also while it sails", E,
     '                   and not (docked_here and n in (r.get("deck") or {}))]',
     '                   and not (n in (r.get("deck") or {}))]', DC),
    ("r2 any flagged one while it is not docked is carried", E,
     "            if n not in carried and flags[n][1] == now and (", "            if n not in carried and (", SW + DC),
    ("r7 a held carried one boards anyway", E, "and (n not in stable or n in carried)])", "and (n not in stable)])", DC),
    ("r8 all refused: unstable carried flags count too", E, "                aboard = carried & set(stable)",
     "                aboard = set(carried)", DC),
    ("r13 the fix at any pier it docks at", E,
     'fixing = self._deck_check(v, mem, car, now, sorted(r["boarded"]), at_origin=docked_here,',
     'fixing = self._deck_check(v, mem, car, now, sorted(r["boarded"]), at_origin=car is not None and car.get("state") == "docked",',
     DC),
    ("r23 dock stage: the check also when only some are on deck", E,
     "                  if docked and flagged and set(flagged) == set(alive) else [])",
     "                  if docked and flagged else [])", RD),
    ("r24 the water check while someone is on deck", E, '        if not flagged and not r["boarded"] and not back:',
     '        if not r["boarded"] and not back:', SW),
    ("r25 higher than the reference also counts as low", E,
     "and n != ref_n and p[2] < ref[2] - DECK_LOW_YD else [])",
     "and n != ref_n and abs(p[2] - ref[2]) > DECK_LOW_YD else [])", DC),
    ("r15 the note key without its kind", RN, "        key = (stop.why, next(iter(note.items()))) if note else None",
     "        key = stop.why if note else None", GT),
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-small3-"))
