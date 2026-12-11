"""Mutation runs for Supervisor msg_3430340156c4 C and D (Gnomeregan 2026-12-11 07:04-07:06: Owenfrost's walk-off went
to a point of Owenlight's trail on the lower path beside its ramp and it died; Owenblade / Owenlight flipped targets
every 1-3 s). Not a test module (unittest discover only collects test*.py): run it by hand from the project root,
    python decide/tests/mutations_spotcd.py [--keep] [NAME ...]
The harness is mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of the selected
mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: c1 a teammate's trail point only when that trail joins the walker's way (decide/trees/realspots.py joined /
_ways / _walker / _pieces / _stations: junction distance and height, the detour factor and slack, the source filter,
the drop reasons, own / member points untouched, jumps and map changes break a line); c1r only for retreat walks
(review-spot-trail-cd-20261211 item 1: approach / step-in choose as on 301d393, no way_yd there); c1x the callers that
take it (retreat=True: the healer's safe spot, the mage's survive / walk-off); c2 the path_plan fallback behind
spot_path_check (realspots.path_check / choose, decide/execute.py Executor.path_plan, decide/context.py
Context.path_plan); d the mob target trace (collector/mobtrace.py, its call and summary in collector/runner.py,
scripts/mobtrace.py); d4 the guards' marks per mob in it (review-spot-trail-cd-20261211 item 4); d5 which mobs get a
row (a target, attacking, a mark, within 50 yd of a member) and the 50 MB cap (item 5); d6 the reader's order and
re-read around a rotation, c6 no way_yd beside path_plan's length (items 6, 7).
Left out as equivalent: in realspots.path_check, going on to the next held point after a real (not cached) answer
(the executor's rate limit makes the next ask return None at once, the same result); the trace written before the
snapshot instead of after (no test can tell: neither raises); since review-spot-trail-cd-20261211 item 1, dropping
"retreat" from the path_plan fallback's condition (only a retreat walk holds dropped points at all now: the filter
runs for retreat walks only, so `held` is empty for every other walk; c1r covers the filter's own condition)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

U = ["decide.tests.test_spot_trails"]
CALLERS = U + ["decide.tests.test_mage.WalkOffSight", "decide.tests.test_party.S5IdleMobs",
               "decide.tests.test_healer.SafeSpotOnTeammatesWalkedPoints", "decide.tests.test_healer.Fixes20261204"]
D = ["collector.tests.test_mobtrace"]
RS, H, M = "decide/trees/realspots.py", "decide/trees/healer.py", "decide/trees/mage.py"
EX, CX = "decide/execute.py", "decide/context.py"
TR, RN, SC = "collector/mobtrace.py", "collector/runner.py", "scripts/mobtrace.py"

# (name, file, the line(s) as they are, the broken line(s), test modules)
MUTS = [
    # c1: junction distance and height
    ("c1 JOIN_YD 4.2", RS, "JOIN_YD = 4.0 ", "JOIN_YD = 4.2 ", U),
    ("c1 JOIN_YD 3.8", RS, "JOIN_YD = 4.0 ", "JOIN_YD = 3.8 ", U),
    ("c1 JOIN_DZ 3.2", RS, "JOIN_DZ = 3.0 ", "JOIN_DZ = 3.2 ", U),
    ("c1 JOIN_DZ 2.8", RS, "JOIN_DZ = 3.0 ", "JOIN_DZ = 2.8 ", U),
    ("c1 4 yd itself is no junction", RS, "math.hypot(w[0] - x, w[1] - y) <= JOIN_YD and",
     "math.hypot(w[0] - x, w[1] - y) < JOIN_YD and", U),
    ("c1 3 yd up itself is no junction", RS, "abs(w[2] - z) <= JOIN_DZ:", "abs(w[2] - z) < JOIN_DZ:", U),
    ("c1 height not looked at", RS, "abs(w[2] - z) <= JOIN_DZ:", "True:", U),
    ("c1 the gap on the flat only", RS, "v = w[3] + math.hypot(w[0] - x, w[1] - y, w[2] - z)",
     "v = w[3] + math.hypot(w[0] - x, w[1] - y)", U),
    ("c1 the gap not counted", RS, "v = w[3] + math.hypot(w[0] - x, w[1] - y, w[2] - z)", "v = w[3]", U),
    ("c1 the way back along its own trail not counted", RS, "v = w[3] + math.hypot", "v = 0.0 + math.hypot", U),
    ("c1 the first junction, not the shortest", RS,
     "                            if v < f[i]:\n                                f[i] = v",
     "                            if f[i] == math.inf:\n                                f[i] = v", U),
    # c1: the detour limit
    ("c1 ROUTE_FACTOR 1.4", RS, "ROUTE_FACTOR = 1.5 ", "ROUTE_FACTOR = 1.4 ", U),
    ("c1 ROUTE_FACTOR 1.6", RS, "ROUTE_FACTOR = 1.5 ", "ROUTE_FACTOR = 1.6 ", U),
    ("c1 ROUTE_SLACK_YD 9", RS, "ROUTE_SLACK_YD = 10.0 ", "ROUTE_SLACK_YD = 9.0 ", U),
    ("c1 ROUTE_SLACK_YD 11", RS, "ROUTE_SLACK_YD = 10.0 ", "ROUTE_SLACK_YD = 11.0 ", U),
    ("c1 the smaller of the two limits", RS, "    return max(ROUTE_FACTOR * straight, straight + ROUTE_SLACK_YD)",
     "    return min(ROUTE_FACTOR * straight, straight + ROUTE_SLACK_YD)", U),
    ("c1 the factor alone", RS, "    return max(ROUTE_FACTOR * straight, straight + ROUTE_SLACK_YD)",
     "    return ROUTE_FACTOR * straight", U),
    ("c1 the limit itself is a detour", RS, "    if est > detour_limit(dist(c.my[\"pos\"], p[\"pos\"])):",
     "    if est >= detour_limit(dist(c.my[\"pos\"], p[\"pos\"])):", U),
    ("c1 no detour check", RS, "    if est > detour_limit(dist(c.my[\"pos\"], p[\"pos\"])):", "    if False:", U),
    ("c1 the flat straight line", RS, "    if est > detour_limit(dist(c.my[\"pos\"], p[\"pos\"])):",
     "    if est > detour_limit(math.hypot(c.my[\"pos\"][0] - p[\"pos\"][0], c.my[\"pos\"][1] - p[\"pos\"][1])):", U),
    # c1: the walked lines
    ("c1 one way along the teammate's trail only (no forward sweep)", RS,
     "        for i in range(1, len(st)):                 # along", "        for i in []:                 # along", U),
    ("c1 one way along the teammate's trail only (no backward sweep)", RS,
     "        for i in range(len(st) - 2, -1, -1):        # ... and the other",
     "        for i in []:        # ... and the other", U),
    ("c1 no stations inside the legs", RS,
     "            for j in range(1, k + (1 if leg - k * LINE_STEP_YD > 1e-6 else 0)):",
     "            for j in []:", U),
    ("c1 LINE_STEP_YD 10", RS, "LINE_STEP_YD = 2.0 ", "LINE_STEP_YD = 10.0 ", U),
    ("c1 its own trail is not its way", RS,
     '    pts = [{"pos": here, "map": mymap}] + [c.trail.nth(n) for n in range(1, len(c.trail) + 1)]',
     '    pts = [{"pos": here, "map": mymap}]', U),
    ("c1 its own way not cut at a jump", RS,
     "    line = runs[0][1] if runs and runs[0][0] == 0 else [_xyz(here)]",
     "    line = [_xyz(q[\"pos\"]) for q in pts]", U),
    ("c1 no jump breaks a line", RS, "        if prev is not None and _d3(prev, pos) > jump_yd:",
     "        if False:", U),
    ("c1 the jump from the trail settings ignored", RS,
     '    return float((c.info.get("trail_settings") or {}).get("jump_yd", JUMP_YD))', "    return 1e9", U),
    ("c1 a map change does not break a line", RS, '        if not same_map(p.get("map"), mymap):\n            if cur:',
     "        if False:\n            if cur:", U),
    ("c1 the points' numbers off by one", RS, "            est[len(pts) - (start + k)] = f[i]",
     "            est[len(pts) - (start + k) + 1] = f[i]", U),
    # c1: the source filter and the drop reasons
    ("c1 own trail points judged too", RS, '    if p["source"] != "trail":\n        return None',
     '    if p["source"] == "member":\n        return None', U),
    ("c1 member points judged too", RS, '    if p["source"] != "trail":\n        return None',
     '    if p["source"] == "own":\n        return None', U),
    ("c1 no filter", RS, "        if not bad and retreat:\n            bad = joined(c, p)",
     "        if False:\n            bad = joined(c, p)", CALLERS),
    ("c1 judged before the rule's own test", RS,
     '        bad = "other_map" if not same_map(p.get("map"), mymap) else test(p)\n        if not bad and retreat:\n'
     '            bad = joined(c, p)',
     '        bad = "other_map" if not same_map(p.get("map"), mymap) else ((retreat and joined(c, p)) or test(p))\n'
     '        if not bad and retreat:\n            bad = joined(c, p)', U),
    # c1r: the filter for retreat walks only (review-spot-trail-cd-20261211 item 1)
    ("c1r every walk filtered, not only retreats", RS, "        if not bad and retreat:\n            bad = joined(c, p)",
     "        if not bad:\n            bad = joined(c, p)", CALLERS),
    ("c1r way_yd for every walk's trail point", RS,
     '        if retreat and best["source"] == "trail" and checked is None:',
     '        if best["source"] == "trail" and checked is None:', U),
    ("c1 reason not_joined renamed", RS, '        return "not_joined"', '        return "no_join"', U),
    ("c1 reason detour renamed", RS, '        return "detour"', '        return "far_way"', U),
    ("c1 a detour counted as not_joined", RS, '        return "detour"', '        return "not_joined"', U),
    ("c1 no way_yd in picked", RS, '            cands["picked"]["way_yd"] = None if way == math.inf else round(way, 1)',
     "            pass", U),
    # c1x: the retreat callers
    ("c1x the healer's safe spot is no retreat", H, "test, retreat=True)", "test)", CALLERS),
    ("c1x the mage's save point is no retreat", M, "test, rank=rank, retreat=True)", "test, rank=rank)", CALLERS),
    # c2: the path_plan fallback
    ("c2 the switch: any truthy value", RS, "retreat and c.setting(SWITCH, False) is True:",
     "retreat and c.setting(SWITCH, False):", U),
    ("c2 the switch ignored", RS, "retreat and c.setting(SWITCH, False) is True:", "retreat:", U),
    ("c2 asked while a point is left", RS, "    if best is None and held and retreat and",
     "    if held and retreat and", U),
    ("c2 reachable not needed", RS, '        ok = (ans.get("reachable") is True and ans.get("status") == "complete" and',
     '        ok = (ans.get("status") == "complete" and', U),
    ("c2 any status", RS, '        ok = (ans.get("reachable") is True and ans.get("status") == "complete" and',
     '        ok = (ans.get("reachable") is True and', U),
    ("c2 the length not checked", RS, "              and not isinstance(total, bool) and total <= detour_limit(straight))",
     "              and not isinstance(total, bool))", U),
    ("c2 the limit itself too long", RS, "and total <= detour_limit(straight))", "and total < detour_limit(straight))", U),
    ("c2 a bool is a length", RS, "              and not isinstance(total, bool) and total <=",
     "              and total <=", U),
    ("c2 the point taken back still counted dropped", RS, "            why[r] -= 1\n", "", U),
    ("c2 no path_check in the candidates", RS, '        cands["path_check"] = checked', "        pass", U),
    ("c2 nothing asked: no record", RS, '            return None, rec or {"to": _p(p["pos"]), "asked": False}',
     "            return None, rec", U),
    ("c2 the cheapest dropped point not first", RS,
     '    held = sorted(held, key=lambda p: ((rank(p) if rank else 0), walk_cost(p, here), p["n"] or 0))',
     '    held = sorted(held, key=lambda p: -walk_cost(p, here))', U),
    ("c2 executor: 5 s between calls", EX, "PATH_EVERY_S = 10.0", "PATH_EVERY_S = 5.0", U),
    ("c2 executor: 10 s itself still too soon", EX, "now - self.path_t < PATH_EVERY_S)",
     "now - self.path_t <= PATH_EVERY_S)", U),
    ("c2 executor: no rate limit", EX, "(self.path_t is not None and now - self.path_t < PATH_EVERY_S)", "False", U),
    ("c2 executor: kept 30 s", EX, "PATH_CACHE_S = 60.0", "PATH_CACHE_S = 30.0", U),
    ("c2 executor: kept while 2 yd off", EX, "PATH_FROM_YD = 3.0", "PATH_FROM_YD = 2.0", U),
    ("c2 executor: kept wherever it stands", EX, "                <= PATH_FROM_YD ** 2:", "                <= 1e18:", U),
    ("c2 executor: a dry run asks", EX, "        if self.dry_run or (self.path_t", "        if (self.path_t", U),
    ("c2 executor: a reply that is no route kept", EX,
     '        if not isinstance(reply, dict) or not isinstance(reply.get("status"), str):',
     "        if not isinstance(reply, dict):", U),
    ("c2 executor: nothing kept", EX, '        self.path_cache[key] = {"t": now, "from": h, "answer": ans}', "        pass", U),
    ("c2 context: an exception goes through", CX, "        except Exception as e:  # noqa: BLE001  a bad point or answer",
     "        except ZeroDivisionError as e:  # noqa: BLE001  a bad point or answer", U),
    # d: the mob target trace
    ("d fight rounds: a mob with a target not enough", TR,
     '    return record.fight_sign(rec) or any((m.get("target") or None) for m in rec.get("mobs") or [])',
     "    return record.fight_sign(rec)", D),
    ("d fight rounds: combat / attacked not enough", TR,
     '    return record.fight_sign(rec) or any((m.get("target") or None) for m in rec.get("mobs") or [])',
     '    return any((m.get("target") or None) for m in rec.get("mobs") or [])', D),
    ("d every round", TR,
     '    return record.fight_sign(rec) or any((m.get("target") or None) for m in rec.get("mobs") or [])',
     "    return True", D),
    ("d 10 MB", TR, "MAX_BYTES = 50 * 1024 * 1024", "MAX_BYTES = 10 * 1024 * 1024", D),
    ("d never rotated", TR, "            if self.path.stat().st_size < self.max_bytes:\n                return False",
     "            if True:\n                return False", D),
    ("d the full file dropped, not kept", TR, "            os.replace(self.path, self.prev)",
     "            self.path.unlink()", D),
    ("d a failed rotation loses the line", TR, "        except OSError:\n            return False\n\n    def write",
     "        except OSError:\n            raise\n\n    def write", D),
    ("d Trace.write raises", TR, "        except Exception as e:  # noqa: BLE001  the trace is for review",
     "        except ZeroDivisionError as e:  # noqa: BLE001  the trace is for review", D),
    ("d the runner's last guard gone", RN, "        except Exception as e:  # noqa: BLE001  Trace.write catches everything",
     "        except ZeroDivisionError as e:  # noqa: BLE001  Trace.write catches everything", D),
    ("d the runner never writes it", RN, "        self.write_items(now)\n        self.trace_round(rec)",
     "        self.write_items(now)", D),
    ("d failures not counted", RN, '            self.stats["mobtrace_failed"] += 1', "            pass", D),
    ("d lines not counted", RN, '            self.stats["mobtrace"] += 1', "            pass", D),
    ("d no summary", RN, ", **self.mobtrace_summary()}})", "}})", D),
    ("d the error text not in the summary", RN, '            out["error"] = self.trace.error', "            pass", D),
    ("d a summary line without a fight", RN,
     '        if not st["mobtrace"] and not st["mobtrace_failed"]:\n            return {}',
     "        if False:\n            return {}", D),
    ("d not in its log_dir", RN, "        self.trace = mobtrace.Trace(self.log_dir, marks_dir=",
     '        self.trace = mobtrace.Trace(self.log_dir.parent / "logs-elsewhere", marks_dir=', D),
    ("d target_name for any target", TR, "        if tid in ids:", "        if tid:", D),
    ("d pos as the record has it", TR, "pos=bool(x.get(\"pos\"))", "pos=x.get(\"pos\")", D),
    ("d seen_by unsorted", TR, 'seen_by=sorted(x.get("seen_by") or {})', 'seen_by=list(x.get("seen_by") or {})', D),
    ("d no nearest", TR, ', nearest=x.get("nearest"))', ")", D),
    ("d unseen = all attackers", TR, '"unseen": [a.get("id") for a in att if a.get("seen") is False]}',
     '"unseen": [a.get("id") for a in att]}', D),
    ("d an unread member not marked", TR, '        if not m.get("ok"):\n            e["ok"] = False', "", D),
    ("d script: no change marks", SC,
     '        mark = {f: ("*" if prev is not None and c[f] != prev[f] else " ") for f in FIELDS}',
     '        mark = {f: " " for f in FIELDS}', D),
    ("d script: a missing round not shown", SC, "            if present_before:\n", "            if False:\n", D),
    ("d script: the rotated file not read", SC, "FILES = (CUR, PREV)", "FILES = (CUR, CUR)", D),
    ("d script: --until not applied", SC, "(until is not None and ts > until)", "False", D),
    # d4: the guards' marks per mob in the trace (review-spot-trail-cd-20261211 item 4)
    ("d4 marks: not read in the collector", RN,
     '        self.trace = mobtrace.Trace(self.log_dir, marks_dir=self.snapshot_path.parent / "marks")',
     "        self.trace = mobtrace.Trace(self.log_dir)", D),
    ("d4 marks: the dry-run directory read", RN, 'marks_dir=self.snapshot_path.parent / "marks")',
     'marks_dir=self.snapshot_path.parent / "marks-dry")', D),
    ("d4 marks: judged at the clock, not the round's ts", TR,
     "    return float(ts) if isinstance(ts, (int, float)) and not isinstance(ts, bool) else time.time()",
     "    return time.time()", D),
    ("d4 marks: expired ones kept", TR, "guard_marks.read_all(now=now, base=", "guard_marks.read_all(now=0.0, base=", D),
    ("d4 marks: the until, not the seconds left", TR, "round(ids[k] - now, 1)", "round(ids[k], 1)", D),
    ("d4 marks: a read failure drops the line", TR,
     "    except Exception as e:  # noqa: BLE001  the trace is for review; the line is written without marks\n"
     '        return {}, f"{type(e).__name__}: {str(e)[:160]}"',
     "    except Exception as e:  # noqa: BLE001  the trace is for review; the line is written without marks\n"
     "        raise", D),
    ("d4 marks: skipped files not named", TR,
     '        err = "; ".join(f"{Path(f).name}: {why}" for f, why in sorted(problems.items()))', '        err = ""', D),
    ("d4 marks: no marks_error in the line", TR, '        out["marks_error"] = marks_error', "        pass", D),
    ("d4 marks: an empty marks written", TR, "        if mk:\n            m[\"marks\"] = mk",
     "        if True:\n            m[\"marks\"] = mk", D),
    ("d4 marks: none in the line", TR, "        if mk:\n            m[\"marks\"] = mk",
     "        if False:\n            m[\"marks\"] = mk", D),
    ("d4 script: marks not compared", SC, 'FIELDS = ("target", "attacking", "pos", "seen_by", "marks")',
     'FIELDS = ("target", "attacking", "pos", "seen_by")', D),
    ("d4 script: marks compared with their seconds", SC, '            "marks": ",".join(sorted(mk)) or "-",',
     '            "marks": ",".join(f"{k} {v}s" for k, v in sorted(mk.items())) or "-",', D),
    ("d4 script: rounds with marks_error not counted", SC, "    if unread:\n", "    if False:\n", D),
    # d5: which mobs get a row, and the cap (review-spot-trail-cd-20261211 item 5)
    ("d5 the cap 20 MB again", TR, "MAX_BYTES = 50 * 1024 * 1024", "MAX_BYTES = 20 * 1024 * 1024", D),
    ("d5 the cap 100 MB", TR, "MAX_BYTES = 50 * 1024 * 1024", "MAX_BYTES = 100 * 1024 * 1024", D),
    ("d5 NEAR_YD 49", TR, "NEAR_YD = 50.0 ", "NEAR_YD = 49.0 ", D),
    ("d5 NEAR_YD 51", TR, "NEAR_YD = 50.0 ", "NEAR_YD = 51.0 ", D),
    ("d5 a viewer 50 yd off itself is far", TR,
     "and not isinstance(d, bool) and d <= NEAR_YD:", "and not isinstance(d, bool) and d < NEAR_YD:", D),
    ("d5 a member 50 yd off itself is far", TR, "        if d is not None and d <= NEAR_YD:",
     "        if d is not None and d < NEAR_YD:", D),
    ("d5 the viewers' distances not looked at", TR,
     "    for d in (seen.values() if isinstance(seen, dict) else ()):", "    for d in ():", D),
    ("d5 the members' positions not looked at", TR, "    for m in members.values():\n        d = record.distance",
     "    for m in []:\n        d = record.distance", D),
    ("d5 a target does not keep a far mob", TR,
     '        if not (tid is not None or x.get("attacking") or mk or near_party(x, members)):',
     '        if not (x.get("attacking") or mk or near_party(x, members)):', D),
    ("d5 attacking does not keep a far mob", TR,
     '        if not (tid is not None or x.get("attacking") or mk or near_party(x, members)):',
     "        if not (tid is not None or mk or near_party(x, members)):", D),
    ("d5 a mark does not keep a far mob", TR,
     '        if not (tid is not None or x.get("attacking") or mk or near_party(x, members)):',
     '        if not (tid is not None or x.get("attacking") or near_party(x, members)):', D),
    ("d5 a near idle mob left out", TR,
     '        if not (tid is not None or x.get("attacking") or mk or near_party(x, members)):',
     '        if not (tid is not None or x.get("attacking") or mk):', D),
    ("d5 every row kept", TR,
     '        if not (tid is not None or x.get("attacking") or mk or near_party(x, members)):', "        if False:", D),
    ("d5 far_mobs not written", TR, '        out["far_mobs"] = far', "        pass", D),
    # d6 / c6: the nits (review-spot-trail-cd-20261211 items 6, 7)
    ("d6 script: the rotated file first again", SC, "FILES = (CUR, PREV)", "FILES = (PREV, CUR)", D),
    ("d6 script: one try only", SC, "TRIES = 3", "TRIES = 1", D),
    ("d6 script: no read again when .1 changed", SC, "        if _stamp(d / PREV) == before:\n            break",
     "        if True:\n            break", D),
    ("d6 script: a line read twice listed twice", SC, "            if key in seen:\n                continue",
     "            if False:\n                continue", D),
    ("c6 a point path_plan took back gets way_yd", RS,
     '        if retreat and best["source"] == "trail" and checked is None:',
     '        if retreat and best["source"] == "trail":', U),
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-spotcd-"))
