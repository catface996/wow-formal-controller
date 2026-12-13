"""lootplus.runner (Looter) in the fake world of tests/world.py: the switches (3.5), the starts (3.1, 3.2), the stops
A / B (3.3), the yield signs (3.4), the backoff and the tick's budget (2.2), the escort in steps (3.7), the corpses
(3.6, 5.2), space (5.3: a member without room skipped, nobody with room "需要卖店"; no clearing, loot+ never
destroys an item: NeverDestroy, fail closed; NeverDestroyFollowup: review-lootplus-1b-neverdestroy-20261210;
PostApproval2: review-lootplus-1b-postapproval2-20261210), master loot (5.5), the logs (7.1).
docs/design-loot-plus-20261209.md section 9.
python -m unittest discover -s lootplus/tests -t ."""
import json
import unittest
from unittest import mock

from longmove.live import GameError
from pathlib import Path

from lootplus import config, runner
from lootplus.tests.world import MEMBERS, calm, lines, make, set_cfg, step

GENERIC = {"started", "stopped", "exit", "interrupted", "round_error", "summary"}


def loot(*items, gold=0, remaining=(), master=()):
    return {"gold": gold, "items": [dict(i) for i in items], "remaining": [dict(r) for r in remaining],
            "master_loot": [dict(m) for m in master]}


# Supervisor msg_06691eefe720 2: the main with 4 free slots or fewer is no first looter (a quest item aside); where
# Owentank's loot took his last slots (2 free, two new items) it is now 5 free and these five new items
MAIN_LAST = ({"id": 730, "name": "Murloc Eye"}, {"id": 1015, "name": "Lean Wolf Flank"},
             {"id": 1080, "name": "Tough Condor Meat"}, {"id": 1081, "name": "Crisp Spider Meat"},
             {"id": 2251, "name": "Gooey Spider Leg"})


def party_items(w, **by):
    """data/party_items.json: by member {"quests": [...], "inventory": [...]} read at the world's now."""
    members = {}
    for n in MEMBERS:
        d = by.get(n) or {}
        members[n] = {"quests": {"t": w.t, "collect": list(d.get("quests") or [])}}
        for k in ("skills", "equipment"):
            if k in d:
                members[n][k] = dict(d[k], t=w.t)
        if "inventory" in d:
            w.inv_items[n] = list(d["inventory"])            # what a fresh inventory read of his answers too
            members[n]["inventory"] = {"t": w.t, "free": 0, "items": list(d["inventory"]),
                                       "containers": [{"container": c, "id": 5573, "size": 8}
                                                      for c in ("bag1", "bag2", "bag3", "bag4")]}
    p = w.root / "data" / "party_items.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"schema": 1, "members": members}), encoding="utf-8")


def obj(quest, item, have, need, name="x"):
    return {"quest": quest, "title": "t", "item": item, "name": name, "have": have, "need": need, "done": False,
            "status": "incomplete"}


def warm(w, lp, s=6):
    """Past the start-up retreat calm (3.2 item 4) and calm_s, no fight."""
    step(w, lp, s)


def started(w, lp, by="舵手"):
    r = lp.start_run("api", by=by, why="test")
    assert r["accepted"], r
    return r["run"]


class Switches(unittest.TestCase):
    def test_off_is_zero_calls_and_no_reads(self):
        """3.5: mode off: one config line at start, nothing else, not even a read of the record."""
        w, live, lp = make({"mode": "off"})
        w.corpse("c1", (8, 0, 0))
        calm(w, lp, 10)
        step(w, lp, 20)
        self.assertEqual((live.calls, live.now_calls, live.reads), ([], [], 0))
        self.assertEqual([x["loot"] for x in lines(lp)], ["config"])
        self.assertEqual(lp.start_run("api", by="x")["why"], "off")
        self.assertFalse(lp.delegating())

    def test_dryrun_is_zero_calls_and_logs_the_plan_after_each_fight(self):
        """3.5 / 8 (1a): mode dryrun (auto off): after a fight the plan and a summary, dry_run true, no call."""
        w, live, lp = make({"mode": "dryrun", "auto": False})
        w.corpse("c1", (8, 0, 0))
        warm(w, lp)
        calm(w, lp, 7)
        step(w, lp, 10)
        self.assertEqual((live.calls, live.now_calls), ([], []))
        kinds = [x["loot"] for x in lines(lp)]
        self.assertEqual(kinds.count("start"), 1, "once a fight")
        self.assertTrue(all(x.get("dry_run") for x in lines(lp, "start") + lines(lp, "corpse") + lines(lp, "summary")))
        self.assertIn("演练", lines(lp, "summary")[0]["text"])
        self.assertFalse(w.root.joinpath("data", "lootplus", "corpse_request.json").exists(), "no request in a dry run")
        calm(w, lp, 7)                                  # the next fight: one more (the corpse is not done in a dry run)
        self.assertEqual([x["loot"] for x in lines(lp)].count("start"), 2)

    def test_lowered_switch_mid_run_stops_like_b(self):
        """3.3 B / 12.2 item 6: mode lowered to dryrun while a live run walks: the next tick stops loot+'s walking
        non-main member where he stands (call_now), the main is never stopped."""
        w, live, lp = make()
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        warm(w, lp)
        started(w, lp)
        step(w, lp, 2)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "move_to")])
        set_cfg(w, lp, mode="dryrun")
        n = len(live.calls)
        step(w, lp)
        self.assertEqual(len(live.calls), n)
        self.assertEqual([c[1:3] for c in live.now_calls], [("Owenlight", "move_to")])
        self.assertEqual(lp.run_done(1)["how"], "off")
        self.assertEqual(lines(lp, "stop")[-1]["kind"], "B")

    def test_three_errors_in_a_row_turn_it_off_until_mode_changes(self):
        """3.5: a tick that raises, three times in a row: auto off (in memory, the file untouched); the run ends B;
        another key does not bring it back, a change of "mode" does, and so does a restart."""
        w, live, lp = make()
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        warm(w, lp)
        started(w, lp)
        step(w, lp, 2)
        with mock.patch.object(type(lp), "_tick", side_effect=RuntimeError("boom")):
            step(w, lp, 1)
            self.assertEqual(lp.run_done(1)["how"], "error")
            self.assertEqual([c[1:3] for c in live.now_calls], [("Owenlight", "move_to")],
                             "the run stops, its walker stopped (B)")
            step(w, lp, 2)
        self.assertEqual(lines(lp, "error")[-1]["count"], 3)
        self.assertTrue(lp.auto_off)
        self.assertEqual(len(lines(lp, "auto_off")), 1)
        a = lines(lp, "auto_off")[0]
        self.assertEqual((a["runs"], a["halted"]), ([1], ["Owenlight"]), "7.1: the run it ended and whom it stopped")
        self.assertEqual(lp.level("loot"), "off")
        self.assertEqual(lp.start_run("api", by="x")["why"], "auto_off")
        self.assertEqual(lp.start_run("longmove")["why"], "off")
        n = len(live.calls)
        step(w, lp, 5)
        self.assertEqual(len(live.calls), n, "off: no call")
        set_cfg(w, lp, auto=False)
        step(w, lp)
        self.assertTrue(lp.auto_off, "another key: still off")
        set_cfg(w, lp, mode="dryrun")
        step(w, lp)
        self.assertIsNone(lp.auto_off, "mode changed: back")
        self.assertEqual(json.loads(lp.cfg_path.read_text(encoding="utf-8"))["mode"], "dryrun")
        w2, _, lp2 = make()
        self.assertIsNone(lp2.auto_off, "a restart: back")

    def test_iron_rule_caps_rare_bop_even_when_configured_live(self):
        """11.4: parts.gear live: a rare+ bind-on-pickup hand-out still dryrun, the reason in the config line; green
        hand-outs and ordinary loot are not capped. An old parts.clear live (Supervisor msg_6391c15f140f: loot+ never
        destroys an item) is no level at all: a problem line in the config line, nothing more."""
        w, live, lp = make({"parts": {"loot": "live", "clear": "live", "gear": "live"}})
        lv = lp.levels()
        self.assertNotIn("clear", lv)
        self.assertEqual(lv["gear_bop_rare"], {"level": "dryrun", "capped": config.IRREVERSIBLE_REASON})
        self.assertEqual((lv["gear"], lv["loot"]), ({"level": "live"}, {"level": "live"}))
        c = lines(lp, "config")[0]
        self.assertEqual(c["levels"]["gear_bop_rare"]["capped"], config.IRREVERSIBLE_REASON)
        self.assertEqual((c["parts"], c["problems"]), ({"loot": "live", "gear": "live"},
                                                       [f"parts.clear {config.REMOVED_WHY}"]))


class Stops(unittest.TestCase):
    def walking(self, **cfg):
        w, live, lp = make(cfg)
        w.speed["Owenlight"] = 2.0
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        warm(w, lp)
        started(w, lp)
        step(w, lp, 2)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "move_to")])
        return w, live, lp

    def test_the_tick_a_fight_starts_sends_nothing(self):
        """3.3 A (review item 1): the tick somebody is hit, loot+ sends no call at all (not even the stop of its
        walker): the guards and module 2 lead the party."""
        for hit in ("attacked", "combat", "mob"):
            w, live, lp = self.walking()
            n = len(live.calls)
            if hit == "attacked":
                w.attacked.add("Owenheal")
            elif hit == "combat":
                w.combat.add("Owenblade")
            else:
                w.mobs.append({"id": "m", "name": "Murloc", "pos": [30, 0, 0], "reaction": "hostile",
                               "attacking": "Owenfrost"})
            step(w, lp)
            self.assertEqual((len(live.calls), live.now_calls), (n, []), hit)
            self.assertEqual(lp.run_done(1)["how"], "fighting", hit)
            self.assertEqual(lines(lp, "stop")[-1]["kind"], "A")

    def test_retreat_and_travel_states_send_nothing(self):
        for what in ("retreat", "hold", "released", "fight", "error", None):
            w, live, lp = self.walking()
            n = len(live.calls)
            if what == "retreat":
                w.retreat = True
            else:
                w.travel = what
            step(w, lp)
            self.assertEqual((len(live.calls), live.now_calls), (n, []), what)
            self.assertEqual(lp.run_done(1)["how"], "retreat" if what == "retreat" else "travel", what)

    def test_travelling_alone_does_not_stop_it(self):
        w, live, lp = self.walking()
        w.travel = "travelling"
        step(w, lp)
        self.assertIsNone(lp.run_done(1))

    def test_longmove_start_and_pause_stop_sends_nothing(self):
        for why in ("longmove start", "longmove pause: fight", "longmove stop"):
            w, live, lp = self.walking()
            self.assertTrue(lp.stop(why))
            self.assertEqual(live.now_calls, [], why)
            self.assertEqual((lp.run_done(1)["how"], lines(lp, "stop")[-1]["kind"]), ("longmove", "A"))
            self.assertFalse(lp.stop(why), "no run: nothing")

    def test_timeout_stops_only_the_walking_non_main_members(self):
        """3.3 B: run_max_s over: Owenlight (walking) is stopped with call_now; Owentank, the main, walking to his own
        corpse, is not; Owenblade, already at his corpse, is not."""
        w, live, lp = make({"run_max_s": 5})
        w.speed.update(Owenlight=1.0, Owentank=1.0)
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        w.corpse("c2", (0, -25, 0), can=("Owentank",))
        w.corpse("c3", (1, 7.5, 0), can=("Owenblade",))                 # he walks there, then his loot keeps failing
        warm(w, lp)
        started(w, lp)
        step(w, lp)
        live.locked.add("Owenblade")                   # there next tick, his loot deferred from then on
        step(w, lp, 5)
        self.assertLess(((w.pos["Owenblade"][1] - 7.5) ** 2) ** 0.5, 1.0)
        self.assertEqual(lp.run_done(1)["how"], "timeout")
        self.assertEqual([c[1:3] for c in live.now_calls], [("Owenlight", "move_to")])
        stop = lines(lp, "stop")[-1]
        self.assertEqual((stop["kind"], stop["halted"]), ("B", ["Owenlight"]))

    def test_a_and_b_at_once_is_a(self):
        w, live, lp = self.walking(run_max_s=5)
        step(w, lp, 2)
        w.attacked.add("Owenheal")
        step(w, lp)
        self.assertEqual(live.now_calls, [])
        self.assertIn(lp.run_done(1)["how"], ("fighting", "timeout"))
        w, live, lp = self.walking()
        w.attacked.add("Owenheal")
        lp.stop("exit", halt=True)
        self.assertEqual(live.now_calls, [], "exit while someone fights: A")

    def test_exit_stops_the_walker(self):
        w, live, lp = self.walking()
        lp.stop("exit", halt=True)
        self.assertEqual([c[1:3] for c in live.now_calls], [("Owenlight", "move_to")])
        self.assertEqual(lp.run_done(1)["how"], "exit")

    def test_unreadable_walker_3_s_then_his_queue_stops_and_a_whole_round_unread_ends_it(self):
        w, live, lp = self.walking()
        w.unread.add("Owenlight")
        step(w, lp, 2)
        self.assertFalse(any(s.get("who") == "Owenlight" for s in lines(lp, "skip")), "under 3 s: waits")
        step(w, lp, 2)
        self.assertIn("读不到 3 秒", [s["why"] for s in lines(lp, "skip") if s.get("who") == "Owenlight"])
        self.assertEqual(live.now_calls, [])
        w, live, lp = self.walking()
        w.unread = set(MEMBERS)
        n = len(live.calls)
        step(w, lp)
        self.assertEqual((len(live.calls), live.now_calls, lp.run_done(1)["how"]), (n, [], "unread"))

    def test_stale_record_and_a_dead_walker(self):
        w, live, lp = self.walking()
        w.rec_ok = False
        n = len(live.calls)
        step(w, lp)
        self.assertEqual((len(live.calls), live.now_calls, lp.run_done(1)["how"]), (n, [], "stale"))
        w, live, lp = self.walking()
        w.life["Owenlight"] = "dead"
        step(w, lp)
        self.assertEqual(live.now_calls, [])
        self.assertTrue(any(s.get("who") == "Owenlight" and s["why"] == "dead" for s in lines(lp, "skip")))


class Yields(unittest.TestCase):
    def test_hold_sends_nothing_and_refuses_others(self):
        """Y1: until it expires nothing is sent; another's run is refused (held, with who); the same by's run
        releases it (3.1)."""
        w, live, lp = make()
        w.corpse("c1", (8, 0, 0))
        warm(w, lp)
        lp.hold("舵手", 60, "自己捡")
        calm(w, lp, 8)
        self.assertEqual(live.calls, [])
        self.assertEqual(lp.start_run("api", by="大副")["why"], "held")
        self.assertEqual(lp.state()["hold"]["by"], "舵手")
        self.assertTrue(lp.start_run("api", by="舵手")["accepted"])
        self.assertIsNone(lp.state()["hold"])
        self.assertEqual(lp.release("x")["released"], False)

    def test_hold_during_a_run_ends_it_without_a_call(self):
        w, live, lp = make()
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        warm(w, lp)
        started(w, lp)
        step(w, lp, 2)
        lp.hold("舵手", 30)
        n = len(live.calls)
        step(w, lp, 5)
        self.assertEqual((len(live.calls), live.now_calls, lp.run_done(1)["how"]), (n, [], "held"))

    def test_y2_main_moved_by_someone_else(self):
        """Y2 (a): travel travelling, the main moving, nobody of loot+ / longmove sent him anything: yield; no
        automatic run then; it ends 8 s after the main stood."""
        w, live, lp = make()
        w.corpse("c1", (8, 0, 0))
        warm(w, lp)
        w.travel, w.target["Owentank"] = "travelling", [20, 20, 0]
        step(w, lp, 2)
        self.assertEqual(lp.state()["yield"], {"kind": "Y2", "who": "Owentank"})
        w.travel = "idle"
        calm(w, lp, 3)
        self.assertEqual(live.calls, [], "no automatic run while it yields")
        step(w, lp, 9)
        self.assertIsNone(lp.state()["yield"])

    def test_y3_a_still_member_moved_and_the_guard_s_own_move(self):
        """Y3 (a): Owenlight's guard never moves him out of combat: 3 yd in 3 s without a call of ours: yield
        yield_s; a move / follow in his guard's action log of the last 5 s (logs/decide_<m>.jsonl) is not a sign."""
        w, live, lp = make()
        warm(w, lp)
        w.target["Owenlight"] = [10, 0, 0]
        step(w, lp, 2)
        self.assertEqual(lp.state()["yield"], {"kind": "Y3", "who": "Owenlight"})
        self.assertEqual(lp.state()["status"], "yielded")
        w.corpse("c1", (2, 8, 0), can=("Owenlight",))
        step(w, lp, 3)                                  # he stands again; the yield lasts yield_s
        self.assertEqual(lp.state()["yield"], {"kind": "Y3", "who": "Owenlight"})
        self.assertTrue(lp.start_run("api", by="舵手")["accepted"], "a run clears Y2-Y4")
        self.assertIsNone(lp.state()["yield"])
        step(w, lp)
        self.assertIsNone(lp.run_done(1), "not ended by the old yield")
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "move_to")])
        w, live, lp = make()
        warm(w, lp)
        w.log_action("Owenlight", "move")
        w.target["Owenlight"] = [10, 0, 0]
        step(w, lp, 2)
        self.assertIsNone(lp.state()["yield"], "his guard moved him")

    def test_the_long_move_s_followers_settle_after_it_stops(self):
        """Patrol #1 (wow commander msg_87e9e23450c0): a long move stops, Owenblade it sent a follow 7 s ago still
        catches up with the main: within SETTLE_S of the stop that is its follow, no Y3; later, or a member it never
        called, as before."""
        class Walker:
            phase = "moving"

            def recent_loots(self, within_s=10.0):
                return {}
        for called, wait, yields in ((True, 0, False), (False, 0, True), (True, 9, True)):
            wk = Walker()
            w, live, lp = make(walker=wk)
            warm(w, lp)
            if called:
                live.sent_t["Owenblade"] = w.m - 7.0      # the long move's follow, 7 s before it stops
            step(w, lp)
            wk.phase = "arrived"                          # the move ends
            step(w, lp, 1 + wait)
            if called:
                live.sent_t["Owenblade"] = w.m - 7.0 - wait   # (still that one call)
            w.target["Owenblade"] = [10, 0, 0]            # he walks on to the main
            step(w, lp, 2)
            got = lp.state()["yield"]
            self.assertEqual(bool(got and got["who"] == "Owenblade"), yields, (called, wait, got))

    def test_guard_logs_are_read_from_their_end_whole_lines_and_again_after_a_rotation(self):
        w, live, lp = make()
        p = w.root / "logs" / "decide_Owenblade.jsonl"
        w.log_action("Owenblade", "follow")            # written after the start: read
        step(w, lp)
        self.assertTrue(lp.guard_moved("Owenblade", w.t))
        with p.open("a", encoding="utf-8") as f:
            f.write('{"t": "' + "2026" + '", "action": {"do": "mo')   # half a line: waits
        step(w, lp, 6)
        self.assertFalse(lp.guard_moved("Owenblade", w.t))
        p.write_text("", encoding="utf-8")              # archived: a new, shorter file
        w.log_action("Owenblade", "move")
        step(w, lp)
        self.assertTrue(lp.guard_moved("Owenblade", w.t))
        w2, live2, lp2 = make()
        w2.log_action("Owentank", "follow")
        lp2._start_logs()                               # a service start: from the end
        step(w2, lp2)
        self.assertFalse(lp2.guard_moved("Owentank", w2.t))

    def test_y4_only_after_he_saw_its_can(self):
        """Y4: the corpse loot+ plans for Owenlight, whose can he saw, is looted by hand before loot+ loots it: the
        run ends (A) and no automatic run for hand_yield_s; a corpse he never saw can of (owner rule) is not Y4."""
        w, live, lp = make()
        w.speed["Owenlight"] = 2.0
        c = w.corpse("c1", (0, 20, 0), can=("Owenlight",))
        warm(w, lp)
        started(w, lp)
        step(w, lp, 2)
        c["can"].discard("Owenlight")
        c["looted"].add("Owenlight")
        n = len(live.calls)
        step(w, lp)
        self.assertEqual((len(live.calls), live.now_calls, lp.run_done(1)["how"]), (n, [], "yield"))
        self.assertGreater(lp.hand_until, w.t + 100)
        w, live, lp = make({"loot_method": {"continent": "group"}})
        c = w.corpse("c1", (0, 20, 0), can=(), owner="Owenlight")   # his by the owner rule (not a free for all)
        warm(w, lp)
        w.corpse_view["Owenlight"] = False
        started(w, lp)
        self.assertEqual([t["who"] for t in lines(lp, "start")[0]["tasks"]], ["Owenlight"])
        c["looted"].add("Owenlight")
        w.corpse_view["Owenlight"] = True
        step(w, lp, 2)
        self.assertIsNone(lp.run_done(1), "never saw its can: not Y4")
        self.assertEqual(lines(lp, "yield"), [])
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "move_to")])

    def test_a_yield_sends_nothing_not_even_item_info(self):
        w, live, lp = make()
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        warm(w, lp)
        started(w, lp)
        lp.info_q.append(424242)
        lp.yield_ = {"kind": "Y3", "who": "Owenblade", "since": w.t, "until": w.t + 30, "still_t": None}
        step(w, lp, 3)
        self.assertEqual(live.calls, [])


class Backoff(unittest.TestCase):
    def test_a_tick_never_waits_and_a_held_call_is_judged_again(self):
        """2.2: while the collector backs off and Owenlight's pace is not due, his move_to waits for a later tick (no
        sleep: the fake Live has none to give); a fight meanwhile: nothing goes out."""
        w, live, lp = make()
        w.backoff = 3.0
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        warm(w, lp)
        started(w, lp)
        live.sent_t["Owenlight"] = w.m - 1.0             # his last call: 2 s before the next tick
        step(w, lp)
        self.assertEqual(live.calls, [])
        self.assertGreaterEqual(lp.stats["held"], 1)
        step(w, lp)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "move_to")])
        w, live, lp = make()
        w.backoff = 3.0
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        warm(w, lp)
        started(w, lp)
        live.sent_t["Owenlight"] = w.m - 1.0
        step(w, lp)
        w.attacked.add("Owenfrost")
        step(w, lp, 3)
        self.assertEqual((live.calls, live.now_calls), ([], []), "held, then a fight: never sent on the old view")

    def test_a_lost_move_to_is_not_sent_again_in_the_tick(self):
        """2.2: the backoff on, the first move_to's answer lost (call_once never sends twice): no second one in that
        tick and no sleep; the next one only resend_s later, on a new record."""
        w, live, lp = make()
        w.backoff = 3.0
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        w.replies[("Owenlight", "move_to")] = [GameError("Owenlight move_to: reset", lost=True)]
        warm(w, lp)
        started(w, lp)
        step(w, lp)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "move_to")])
        self.assertEqual(lp.stats["lost"], 1)
        step(w, lp, 2)
        self.assertEqual(len(live.calls), 1)
        step(w, lp)
        self.assertEqual(len(live.calls), 2)
        w, live, lp = make()                              # no backoff: still resend_s later, not the next tick
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        w.replies[("Owenlight", "move_to")] = [GameError("Owenlight move_to: reset", lost=True)]
        warm(w, lp)
        started(w, lp)
        step(w, lp, 3)
        self.assertEqual(len(live.calls), 1)
        step(w, lp)
        self.assertEqual(len(live.calls), 2)

    def test_deferred_by_the_lock_goes_on_a_later_tick(self):
        w, live, lp = make()
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        warm(w, lp)
        started(w, lp)
        live.locked.add("Owenlight")
        step(w, lp)
        self.assertEqual((live.calls, lp.stats["deferred"]), ([], 1))
        live.locked.clear()
        step(w, lp)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "move_to")])

    def test_the_tick_s_budget(self):
        """2.2: each call 0.6 s: after 1.8 s no more calls this tick (1.5 s budget + one call); the rest next tick."""
        w, live, lp = make()
        w.call_s = 0.6
        for i, n in enumerate(MEMBERS):
            w.corpse(f"c{i}", [w.pos[n][0] + 0.5, w.pos[n][1], 0], can=(n,))   # each next to his own
        warm(w, lp)
        started(w, lp)
        step(w, lp)
        self.assertEqual([c[2] for c in live.calls], ["loot"] * 3, "0, 0.6, 1.2 s: sent; 1.8 s: over")
        self.assertGreaterEqual(lp.stats["over_budget"], 1)
        step(w, lp)
        self.assertEqual(len(live.calls), 5)


class Escort(unittest.TestCase):
    """3.7: Owenheal loots a corpse 30 yd from the main: they walk in 10 yd steps to the same step point."""

    def run_escort(self, **kw):
        w, live, lp = make(kw.pop("cfg", None))
        w.guard_follow = True
        w.corpse("c1", (28, 0, 0), can=("Owenheal",), loot={"Owenheal": loot({"id": 730, "name": "Murloc Eye"})})
        w.pos["Owenheal"] = [-1, 0, 0]
        warm(w, lp)
        started(w, lp)
        return w, live, lp

    def test_three_steps_together_no_follow_no_y2(self):
        w, live, lp = self.run_escort()
        apart = []
        for _ in range(14):
            step(w, lp)
            apart.append(round(((w.pos["Owentank"][0] - w.pos["Owenheal"][0]) ** 2
                                + (w.pos["Owentank"][1] - w.pos["Owenheal"][1]) ** 2) ** 0.5, 2))
            if lp.run_done(1):
                break
        moves = [c for c in live.calls if c[2] == "move_to"]
        by_t = {}
        for t, m, _tool, a in moves:
            by_t.setdefault(t, []).append((m, (a["x"], a["y"])))
        self.assertEqual([sorted(x[0] for x in v) for v in by_t.values()], [["Owenheal", "Owentank"]] * 3,
                         "each step: the pair in one tick")
        self.assertTrue(all(len({p for _m, p in v}) == 1 for v in by_t.values()), "the same point")
        self.assertEqual([round(v[0][1][0], 1) for v in by_t.values()], [10.0, 20.0, 28.0])
        self.assertEqual(lp.run_done(1)["how"], "done")
        self.assertTrue(any(c[1:3] == ("Owenheal", "loot") for c in live.calls))
        self.assertLessEqual(max(apart), 5.0, apart)
        self.assertEqual([x for x in w.follow_log if x[1] == "Owenheal"], [],
                         "the fake guard never sent Owenheal a follow (Owenfrost follows the main: his guard's)")
        self.assertIsNone(lp.state()["yield"], "30 yd in three steps: no Y2")
        self.assertEqual(len(lines(lp, "escort")), 3)

    def test_one_pace_not_due_neither_goes(self):
        w, live, lp = self.run_escort()
        w.backoff = 3.0
        live.sent_t["Owenheal"] = w.m - 1.0
        step(w, lp)
        self.assertEqual(live.calls, [])
        step(w, lp)
        self.assertEqual(sorted(c[1] for c in live.calls), ["Owenheal", "Owentank"])

    def test_the_main_s_failed_the_follower_s_is_not_sent(self):
        w, live, lp = self.run_escort()
        w.replies[("Owentank", "move_to")] = [GameError("move_to: refused")]
        step(w, lp)
        self.assertEqual([c[1] for c in live.calls], ["Owentank"])
        step(w, lp)
        self.assertEqual([c[1] for c in live.calls[1:]], ["Owentank", "Owenheal"], "judged afresh: both")

    def test_the_follower_s_deferred_only_he_goes_next_tick(self):
        w, live, lp = self.run_escort()
        live.locked.add("Owenheal")
        step(w, lp)
        self.assertEqual([c[1] for c in live.calls], ["Owentank"])
        live.locked.clear()
        step(w, lp)
        self.assertEqual([(c[1], c[3]["x"]) for c in live.calls], [("Owentank", 10.0), ("Owenheal", 10.0)])

    def test_first_there_waits_and_only_the_late_one_is_sent_again(self):
        w, live, lp = self.run_escort()
        w.speed["Owenheal"] = 0.5
        step(w, lp, 4)
        self.assertEqual([c[1] for c in live.calls], ["Owentank", "Owenheal", "Owenheal"],
                         "the main waits at the point; 3 s on only Owenheal gets the same point")
        self.assertEqual(live.calls[2][3]["x"], live.calls[1][3]["x"])

    def test_the_follower_far_from_the_main_waits_for_his_guard(self):
        w, live, lp = make()
        w.corpse("c1", (20, 0, 0), can=("Owenheal",))
        w.pos["Owenheal"] = [0, 12, 0]
        warm(w, lp)
        started(w, lp)
        step(w, lp, 2)
        self.assertEqual(live.calls, [])
        w.pos["Owenheal"] = [0, 2, 0]
        step(w, lp)
        self.assertEqual(sorted(c[1] for c in live.calls), ["Owenheal", "Owentank"])

    def test_the_helmsman_moves_the_main_back_during_the_escort(self):
        """9: "陪走中舵手反向移动主力": the main walks away from its step point (records only): Y2, the run ends,
        nothing is sent again."""
        w, live, lp = self.run_escort()
        step(w, lp)
        self.assertEqual(len(live.calls), 2)
        w.target["Owentank"] = [-40, 0, 0]
        step(w, lp, 4)
        self.assertEqual(len(live.calls), 2, "no resend after the yield")
        self.assertEqual(lp.run_done(1)["how"], "yield")
        self.assertEqual(lines(lp, "yield")[0]["kind"], "Y2")


class Method2(unittest.TestCase):
    """3.1 item 2: start_run("longmove") from the walker; each refusal (the walker then loots itself)."""

    def why(self, setup, **cfg):
        w, live, lp = make(dict({"longmove_delegate": True, "auto": False}, **cfg))
        warm(w, lp)
        setup(w, lp)
        return lp.start_run("longmove", loot_yd=30, enemy_yd=20, max_s=30)

    def test_each_refusal(self):
        def hold(w, lp):
            lp.hold("舵手", 60)

        def yld(w, lp):
            lp.yield_ = {"kind": "Y3", "who": "Owenlight", "since": w.t, "until": w.t + 30, "still_t": None}

        def running(w, lp):
            w.corpse("c1", (0, 25, 0), can=("Owenlight",))
            lp.start_run("longmove")

        cases = {"stale": lambda w, lp: setattr(w, "rec_ok", False), "held": hold, "yielding": yld,
                 "backoff": lambda w, lp: setattr(w, "backoff", 3.0),
                 "main": lambda w, lp: w.life.__setitem__("Owentank", "dead"),
                 "fighting": lambda w, lp: w.attacked.add("Owenheal"),
                 "retreat": lambda w, lp: setattr(w, "retreat", True),
                 "travel": lambda w, lp: setattr(w, "travel", "hold"), "running": running}
        for why, setup in cases.items():
            self.assertEqual(self.why(setup), {"accepted": False, "why": why, "run": None}, why)
        self.assertEqual(self.why(lambda w, lp: None, longmove_delegate=False)["why"], "off")
        self.assertEqual(self.why(lambda w, lp: None, mode="dryrun")["why"], "off")
        r = lines(make()[2], "refuse")
        self.assertEqual(r, [])

    def test_the_walker_s_calm_is_enough_and_no_corpse_is_done_at_once(self):
        w, live, lp = make({"longmove_delegate": True, "auto": False})
        warm(w, lp)
        calm(w, lp, 3)                                  # 3 s after the fight: the walker's calm_s
        r = lp.start_run("longmove", max_s=30)
        self.assertTrue(r["accepted"])
        self.assertEqual(lp.run_done(r["run"])["how"], "done")
        self.assertIn("没捡到东西", lp.run_done(r["run"])["summary"])
        self.assertEqual(lp.start_run("api", by="x")["why"], "fighting", "an API run waits loot+'s own 5 s")


class Api(unittest.TestCase):
    def test_refusals(self):
        w, live, lp = make()
        self.assertEqual(lp.start_run("api")["why"], "fighting", "no calm record yet")
        warm(w, lp, 2)
        w.calm_skip = True
        lp.calm_t -= 10
        self.assertEqual(lp.start_run("api")["why"], "retreat", "the service start counts as a retreat")
        warm(w, lp)
        w.retreat = True
        step(w, lp)
        self.assertEqual(lp.start_run("api")["why"], "retreat")
        w.retreat = False
        step(w, lp, 3)
        self.assertEqual(lp.start_run("api")["why"], "retreat", "5 s after a retreat")
        step(w, lp, 3)
        w.attacked.add("Owenheal")
        step(w, lp)
        self.assertEqual(lp.start_run("api")["why"], "fighting")
        w.attacked.clear()
        step(w, lp, 2)
        self.assertEqual(lp.start_run("api")["why"], "fighting", "calm_s 5 not over yet")
        step(w, lp, 4)
        w.travel = "travelling"
        self.assertEqual(lp.start_run("api")["why"], "travel")
        w.travel = "idle"
        w.maps["Owentank"] = 36
        self.assertEqual(lp.start_run("api")["why"], "main")
        w.maps["Owentank"] = 0
        lp.walker = type("W", (), {"phase": "moving"})()
        self.assertEqual(lp.start_run("api")["why"], "longmove")
        lp.walker = None
        w.view_ok = False
        self.assertEqual(lp.start_run("api")["why"], "stale")
        w.view_ok = True
        self.assertTrue(lp.start_run("api")["accepted"])
        self.assertEqual(lines(lp, "refuse")[0]["why"], "fighting")
        self.assertEqual(lp.state()["last_refuse"]["why"], "stale")

    def test_window_closed_the_request_and_the_wait(self):
        """3.6: corpse_view keys all false (the window closed): the run writes corpse_request.json and waits; with
        the data it plans; at its end until is now. Without data in corpse_wait_s: nodata."""
        w, live, lp = make()
        w.corpse("c1", (8, 0, 0), can=("Owenlight",))
        w.corpse_view = {n: False for n in MEMBERS}
        warm(w, lp)
        n = started(w, lp)
        req = json.loads((w.root / "data" / "lootplus" / "corpse_request.json").read_text(encoding="utf-8"))
        self.assertEqual((round(req["until"] - w.t), req["run"]), (60, n))
        step(w, lp, 2)
        self.assertEqual((live.calls, lp.state()["status"]), ([], "waiting"))
        w.corpse_view = {n: True for n in MEMBERS}
        step(w, lp, 4)
        self.assertEqual(lp.run_done(n)["how"], "done")
        req = json.loads((w.root / "data" / "lootplus" / "corpse_request.json").read_text(encoding="utf-8"))
        self.assertLessEqual(req["until"], w.t)
        w.corpse_view = {n: False for n in MEMBERS}
        n = started(w, lp)
        step(w, lp, 6)
        self.assertEqual(lp.run_done(n), {"how": "nodata", "summary": lp.run_done(n)["summary"], "looted": []})
        self.assertIn("采集器没有给尸体数据", lp.run_done(n)["summary"])

    def test_an_old_collector_falls_back_on_the_sightings(self):
        """3.6's fall-back: only the entries somebody saw within 10 s (review-lootplus-code-20261209 item 11: the
        cache keeps 10 minutes of corpses looted or gone since); an entry without its age is left out too."""
        w, live, lp = make()
        w.corpse_view = {n: None for n in MEMBERS}       # no key at all
        w.sightings = [{"id": "c9", "entry": 100, "pos": [6, 0, 0], "map": 0, "viewer": "Owenblade", "age_s": 1.0,
                        "state": {"name": "Wolf", "can": ["loot"], "looted": False}},
                       {"id": "c8", "entry": 100, "pos": [0, 6, 0], "map": 0, "viewer": "Owenlight", "age_s": 120.0,
                        "state": {"name": "Wolf", "can": ["loot"], "looted": False}},
                       {"id": "c7", "entry": 100, "pos": [-6, 0, 0], "map": 0, "viewer": "Owenheal",
                        "state": {"name": "Wolf", "can": ["loot"], "looted": False}}]
        w.corpse("c9", (6, 0, 0), can=("Owenblade",))
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual(lines(lp, "start")[0]["corpses_from"], "sightings")
        self.assertEqual([c["id"] for c in lines(lp, "start")[0]["corpses"]], ["c9"])
        self.assertFalse((w.root / "data" / "lootplus" / "corpse_request.json").exists())
        step(w, lp, 3)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenblade", "move_to"), ("Owenblade", "loot")])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_a_full_look_waits_for_the_next_record(self):
        w, live, lp = make()
        w.corpse("c1", (8, 0, 0), can=("Owenlight",))
        w.look_full["Owenblade"] = True
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 2)
        self.assertEqual(live.calls, [])
        w.look_full.clear()
        step(w, lp, 4)
        self.assertTrue(live.calls)
        self.assertEqual(lp.run_done(n)["how"], "done")
        w, live, lp = make()                              # planned, then a full look: no new task that record
        w.corpse("c1", (8, 0, 0), can=("Owenlight",))
        warm(w, lp)
        n = started(w, lp)
        w.look_full["Owenfrost"] = True
        step(w, lp, 2)
        self.assertEqual(live.calls, [])
        w.look_full.clear()
        step(w, lp)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "move_to")])


class Corpses(unittest.TestCase):
    def test_a_later_looter_takes_his_own_share(self):
        """5.2: after the first looter, Owenheal still sees can and needs Murloc Head: he loots his share; the summary
        has the quest progress."""
        w, live, lp = make(drops={"100": {"3716": {"per_person": True}}})
        party_items(w, Owenheal={"quests": [obj(559, 3716, 4, 10, "Murloc Head")]})
        w.corpse("c1", (1, 1, 0), can=("Owentank", "Owenheal"), after=("Owenheal",),
                 loot={"Owentank": loot({"id": 730, "name": "Murloc Eye", "count": 2}, gold=37),
                       "Owenheal": loot({"id": 3716, "name": "Murloc Head"})})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 5)
        self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot"), ("Owenheal", "move_to"),
                                                        ("Owenheal", "loot")])
        s = lp.run_done(n)["summary"]
        self.assertIn("Owentank 拾 Bluegill Forager (L20)：37 铜、Murloc Eye x2", s)
        self.assertIn("Owenheal 拾 Bluegill Forager (L20)：Murloc Head（Q559 4→5/10）", s)

    def test_a_capped_leftover_closes_the_corpse(self):
        """5.2 (followup item 4): the first looter's remaining holds a rare bind-on-pickup item: nobody else goes,
        Owenheal's quest share included; a manual line with the suggestion and the share given up."""
        w, live, lp = make(drops={"100": {"3716": {"per_person": True}}})
        party_items(w, Owenheal={"quests": [obj(559, 3716, 4, 10, "Murloc Head")]})
        w.corpse("c1", (1, 1, 0), can=("Owentank", "Owenheal"), after=("Owenheal",),
                 loot={"Owentank": loot(remaining=[{"id": 5201, "name": "Emberstone Staff", "reason": "round_robin"}])})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 4)
        self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot")])
        m = lines(lp, "manual")
        self.assertEqual((m[0]["item"], m[0]["forgone"]), (5201, [{"who": "Owenheal", "items": [3716]}]))
        self.assertEqual(m[0]["suggest"], "Owentank", "5.5: nobody's weapon skills known: Owentank, unsure")
        self.assertIn("待人工分配：Emberstone Staff", lp.run_done(n)["summary"])
        self.assertTrue(lines(lp, "method"), "round_robin: a method warning")

    def test_bags_full_with_a_capped_item_closes_the_corpse(self):
        """5.3 bags_full item 2: what did not fit is a rare bind-on-pickup item: the corpse closes (manual), the one
        whose bags were full does not clear slots for it and nobody else goes."""
        w, live, lp = make()
        w.corpse("c1", (1, 1, 0), can=("Owentank", "Owenheal"), after=("Owenheal",),
                 loot={"Owentank": loot(remaining=[{"id": 5201, "name": "Emberstone Staff", "reason": "bags_full"}])})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 4)
        self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot")])
        self.assertEqual([x["item"] for x in lines(lp, "manual")], [5201])
        self.assertEqual(lines(lp, "destroy"), [])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_gone_counts_only_with_a_viewer_near(self):
        w, live, lp = make()
        w.speed["Owenlight"] = 1.0
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        warm(w, lp)
        n = started(w, lp)
        del w.corpses["c1"]
        w.corpse_view = {k: False for k in MEMBERS}
        step(w, lp, 4)
        self.assertIsNone(lp.run_done(n), "nobody viewing: not counted")
        w.corpse_view = {k: True for k in MEMBERS}
        step(w, lp, 3)
        self.assertEqual(lp.run_done(n)["how"], "done")
        self.assertTrue(any(s["why"] == "尸体不见了" for s in lines(lp, "skip")))

    def test_frozen_without_his_corpse_view(self):
        w, live, lp = make()
        w.corpse("c1", (0, 6, 0), can=("Owenlight",))
        warm(w, lp)
        w.corpse_view["Owenlight"] = False
        started(w, lp)
        self.assertEqual(lines(lp, "start")[0]["tasks"], [], "he does not view this record: not in the plan")
        w, live, lp = make()
        w.corpse("c1", (0, 6, 0), can=("Owenlight",))
        warm(w, lp)
        started(w, lp)
        w.corpse_view["Owenlight"] = False
        step(w, lp, 2)
        self.assertEqual(live.calls, [], "planned, then his record has no corpse_view: no new task")
        w.corpse_view["Owenlight"] = True
        step(w, lp)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "move_to")])


class Space(unittest.TestCase):
    """5.3 after Supervisor msg_6391c15f140f (rule wow:team:owen-five:rule:loot-never-destroy:v1): loot+ never
    destroys an item, in any mode. A member short of room is skipped and his loot goes to one with room; when nobody
    in the party has room, one need_vendor line, the state's need_vendor and the summary say "需要卖店"."""

    def test_full_bags_another_first_looter_or_none_and_nothing_read(self):
        """The nearest first looter (Owenlight) has no room, Owentank's room is not known (his bag read too old):
        Owentank loots it. Nobody who sees can has room (Owentank 1 free, min_free 2): the corpse is skipped at the
        plan ("包满：没有空格够的人能捡"), nothing is sent (no inventory or quest_log read, no destroy line); the other
        three have room, so no need_vendor. An old parts.clear live changes nothing."""
        for tank in ("unknown", "full"):
            w, live, lp = make({"parts": {"loot": "live", "clear": "live", "gear": "dryrun"}})
            if tank == "unknown":
                w.bags["Owentank"]["age_s"] = 900
            else:
                w.bags["Owentank"]["free"] = 1
            party_items(w, Owenlight={"inventory": [{"id": 878, "name": "Fist-sized Spinneret", "count": 3,
                                                     "quality": 0, "container": "backpack", "slot": 4}]})
            w.bags["Owenlight"]["free"] = 0
            w.corpse("c1", (2, 1, 0), can=("Owenlight", "Owentank"))
            warm(w, lp)
            n = started(w, lp)
            step(w, lp, 3)
            self.assertEqual(lp.run_done(n)["how"], "done")
            self.assertEqual((lines(lp, "destroy"), lines(lp, "need_vendor")), ([], []), tank)
            if tank == "unknown":
                self.assertEqual([t["who"] for t in lines(lp, "start")[0]["tasks"]], ["Owentank"])
                self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot")])
                continue
            self.assertEqual(live.calls, [], "nobody with room: nothing sent, nothing read")
            self.assertEqual([(s["id"], s["why"]) for s in lines(lp, "skip")], [("c1", "包满：没有空格够的人能捡")])
            self.assertIn("没拾取：Bluegill Forager (L20)（包满：没有空格够的人能捡）", lp.run_done(n)["summary"])
            self.assertIsNone(lp.state()["need_vendor"])

    def test_everyone_full_needs_a_vendor_until_one_has_room(self):
        """All five without room: the corpse is skipped, one need_vendor line (need 2, everyone's free, the text),
        the state's need_vendor until a record shows one with room again (one end line), the summary ends with it. A
        second corpse and a second run while it stands write no second line. mode dryrun (1a) the same: zero calls."""
        for mode in ("live", "dryrun"):
            w, live, lp = make({"mode": mode, "auto": False})
            for k in MEMBERS:
                w.bags[k]["free"] = 0 if k != "Owenlight" else 1
            w.corpse("c1", (2, 1, 0))
            w.corpse("c2", (1, 2, 0))
            warm(w, lp)
            if mode == "live":
                n = started(w, lp)
            else:
                calm(w, lp, 7)                               # 1a: a dry run after each fight
                n = 1
            step(w, lp, 2)
            text = ("需要卖店：五个人的空格都不够这次拾取（要 2 格；Owentank 0、Owenlight 1、Owenheal 0、Owenfrost 0、"
                    "Owenblade 0）")
            self.assertEqual(live.calls, [], mode)
            self.assertEqual([(x["need"], x["free"], x["text"], x.get("end")) for x in lines(lp, "need_vendor")],
                             [(2, {"Owentank": 0, "Owenlight": 1, "Owenheal": 0, "Owenfrost": 0, "Owenblade": 0}, text,
                               None)], mode)
            self.assertEqual(lp.state()["need_vendor"]["text"], text, mode)
            self.assertTrue(lp.run_done(n)["summary"].endswith("；" + text), lp.run_done(n)["summary"])
            self.assertEqual(sorted(s["id"] for s in lines(lp, "skip")), ["c1", "c2"], mode)
            if mode == "live":
                started(w, lp)
            else:
                calm(w, lp, 7)
            step(w, lp, 2)
            self.assertEqual(len(lines(lp, "start")), 2, mode)
            self.assertEqual(len(lines(lp, "need_vendor")), 1, "one line while the hint stands")
            w.bags["Owenheal"]["free"] = 6                   # he sold: the collector's next bag read shows it
            step(w, lp)
            end = lines(lp, "need_vendor")[-1]
            self.assertEqual((end["end"], end["need"], end["text"]), (True, 2, "不再需要卖店：Owenheal 6 格空"), mode)
            self.assertIsNone(lp.state()["need_vendor"], mode)
            self.assertEqual(lines(lp, "destroy"), [], mode)

    def test_an_own_share_without_room_is_skipped_the_others_loot(self):
        """A later looter without room: his own share is skipped ("包满：跳过他这份（loot 不销毁物品）"), nothing is
        read for him; the other later looter loots his."""
        fin = [obj(1, 2000, 1, 5, "Murloc Fin")]
        pos = {"Owentank": (0, 0, 0), "Owenlight": (2, 0, 0), "Owenheal": (-3, 0, 0), "Owenfrost": (-3, 2, 0),
               "Owenblade": (10, 1, 0)}
        w, live, lp = make(positions=pos)
        party_items(w, Owenlight={"quests": fin}, Owenblade={"quests": fin})
        w.bags["Owenlight"]["free"] = 0
        w.corpse("c1", (1, 1, 0), can=("Owentank", "Owenlight", "Owenblade"), after=("Owenlight", "Owenblade"))
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 6)
        self.assertEqual([c[1:3] for c in live.calls if c[2] != "move_to"], [("Owentank", "loot"), ("Owenblade", "loot")])
        self.assertEqual([s["why"] for s in lines(lp, "skip") if s.get("who") == "Owenlight"],
                         ["包满：跳过他这份（loot 不销毁物品）"])
        self.assertEqual((lines(lp, "destroy"), lines(lp, "need_vendor")), ([], []))
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_an_own_share_with_a_stack_not_full_needs_no_slot(self):
        """5.3: a later looter without a free slot but with a stack of his Murloc Head not full (4 / 20) goes."""
        heads = [obj(559, 3716, 4, 10, "Murloc Head")]
        w, live, lp = make()
        party_items(w, Owenlight={"quests": heads, "inventory": [{"id": 3716, "name": "Murloc Head", "count": 4,
                                                                  "quality": 1, "container": "backpack", "slot": 2}]})
        w.bags["Owenlight"]["free"] = 0
        w.corpse("c1", (1, 1, 0), can=("Owentank", "Owenlight"), after=("Owenlight",))
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 5)
        self.assertEqual([c[1:3] for c in live.calls if c[2] == "loot"], [("Owentank", "loot"), ("Owenlight", "loot")])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_what_did_not_fit_goes_to_one_with_room_or_stays(self):
        """5.3 bags_full: Owentank's loot leaves Linen Cloth (bags_full, a kept kind): he does not loot it again (no
        clearing); Owenheal, who sees can and has the most room, loots it (rule rest). Nobody else with room: a skip
        line ("包满：留在尸体上的东西没有空格够的人能捡") and, everyone full (his loot left him 1 slot, one of the 4 the
        main keeps: usable 0, Supervisor msg_33068adefa11), need_vendor (need
        1). Gray left: not worth a
        walk ("没拾取：包满，价值低"). Owentank has the most usable free slots: the first looter (Supervisor
        msg_06691eefe720)."""
        linen = {"id": 2589, "name": "Linen Cloth", "reason": "bags_full"}
        gray = {"id": 878, "name": "Fist-sized Spinneret", "reason": "bags_full"}
        for case in ("room", "nobody", "gray"):
            w, live, lp = make()
            w.bags["Owenheal"]["free"] = 13
            w.bags["Owentank"]["free"] = 18                 # usable 14 (free - 4): the most
            if case == "nobody":
                for k in MEMBERS:
                    w.bags[k]["free"] = 6 if k == "Owentank" else 0     # 6: usable 2, a first looter's min_free
            got = MAIN_LAST if case == "nobody" else ()     # five new ids: 1 left (the runner's count), usable 0
            w.corpse("c1", (1, 1, 0), can=("Owentank", "Owenheal"),
                     loot={"Owentank": loot(*got, remaining=[gray if case == "gray" else linen])})
            warm(w, lp)
            n = started(w, lp)
            step(w, lp, 6)
            loots = [c[1] for c in live.calls if c[2] == "loot"]
            self.assertEqual(loots.count("Owentank"), 1, f"{case}: never again for him")
            self.assertEqual(lines(lp, "destroy"), [], case)
            if case == "room":
                self.assertEqual(loots, ["Owentank", "Owenheal"])
                self.assertEqual(lines(lp, "need_vendor"), [])
            elif case == "nobody":
                self.assertEqual(loots, ["Owentank"])
                self.assertIn("包满：留在尸体上的东西没有空格够的人能捡", [s["why"] for s in lines(lp, "skip")])
                nv = lines(lp, "need_vendor")
                self.assertEqual([(x["need"], x["free"]["Owentank"], x["usable"]) for x in nv],
                                 [(1, 1, {"Owentank": 0})], "his 1 slot is one of the 4 he keeps: no room")
                self.assertIn("Owentank 1（可用 0）", nv[0]["text"])
            else:
                self.assertIn("没拾取：包满，价值低", [s["why"] for s in lines(lp, "skip")])
            self.assertEqual(lp.run_done(n)["how"], "done", case)


class Gear(unittest.TestCase):
    def test_master_loot_rare_bop_is_manual_and_green_is_assigned(self):
        """5.5 item 0 / 11.4: parts.gear live: Emberstone Staff (rare, bind on pickup) is not handed out (manual,
        not to Owentank); Gold-flecked Gloves (green) goes out with loot_assign to who 5.5 picks. Master loot is the
        configured method where the main is (12.6): the reply's master_loot agrees, no method warning."""
        w, live, lp = make({"parts": {"loot": "live", "clear": "dryrun", "gear": "live"},
                            "loot_method": {"continent": "master"}})
        party_items(w, **{n: {"skills": {"weapons": {"Staves": 100, "Swords": 100}}, "equipment": {"slots": {}}}
                          for n in MEMBERS})
        w.corpse("c1", (1, 1, 0), can=("Owentank",), owner="Owentank",
                 loot={"Owentank": loot(master=[{"slot": 0, "id": 5201, "name": "Emberstone Staff", "count": 1},
                                                {"slot": 1, "id": 5195, "name": "Gold-flecked Gloves", "count": 1}])})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 5)
        assigns = [c[3] for c in live.calls if c[2] == "loot_assign"]
        self.assertEqual(len(assigns), 1)
        self.assertEqual((assigns[0]["item"], assigns[0]["target"]), (5195, "c1"), "the item id, not its slot (item 9)")
        self.assertEqual([x["item"] for x in lines(lp, "manual")], [5201])
        self.assertEqual((lines(lp, "assign")[0]["to"], assigns[0]["player"]), ("Owenlight", "Owenlight"))
        self.assertEqual(lines(lp, "manual")[0]["suggest"], "Owenheal")
        self.assertEqual(lp.run_done(n)["how"], "done")
        start = lines(lp, "start")[0]
        self.assertEqual((start["method"], start["method_from"], start["method_place"]),
                         ("master", "config", "continent"))
        self.assertEqual(lines(lp, "method"), [])

    def test_gear_dryrun_logs_the_choice(self):
        """And the config's free for all against a reply with master_loot: a method warning (config, reply), the
        run goes on as master loot (3.8 / 12.6)."""
        w, live, lp = make()
        w.corpse("c1", (1, 1, 0), can=("Owentank",), owner="Owentank",
                 loot={"Owentank": loot(master=[{"slot": 1, "id": 5195, "name": "Gold-flecked Gloves", "count": 1}])})
        warm(w, lp)
        started(w, lp)
        step(w, lp, 3)
        self.assertEqual([c for c in live.calls if c[2] in ("loot_assign", "equipment")], [])
        row = (lines(lp, "assign") + lines(lp, "unsure"))[0]
        self.assertEqual((row["dry_run"], row["item"]), (True, 5195))
        self.assertEqual([(m["why"], m["method"], m["config"], m["who"]) for m in lines(lp, "method")],
                         [("master_loot", "master", "free_for_all", "Owentank")])


class More(unittest.TestCase):
    """The rest of section 9's runner list."""

    def test_b_stop_during_an_escort_stops_the_follower_not_the_main(self):
        w, live, lp = make({"run_max_s": 5})
        w.speed.update(Owentank=1.0, Owenheal=1.0)
        w.corpse("c1", (28, 0, 0), can=("Owenheal",))
        w.pos["Owenheal"] = [-1, 0, 0]
        warm(w, lp)
        started(w, lp)
        step(w, lp, 6)
        self.assertEqual(lp.run_done(1)["how"], "timeout")
        self.assertEqual([c[1] for c in live.now_calls], ["Owenheal"])

    def test_y3_b_a_walker_led_off_his_corpse(self):
        """Y3 (b): Owenlight, sent to his corpse, walks away from it two records in a row (someone else moves him) and
        his guard sent nothing: yield, the run ends, nothing more is sent."""
        w, live, lp = make()
        w.speed["Owenlight"] = 3.0
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        warm(w, lp)
        started(w, lp)
        step(w, lp)
        w.target["Owenlight"] = [0, -40, 0]
        step(w, lp, 4)
        self.assertEqual(lp.run_done(1)["how"], "yield")
        self.assertEqual(lines(lp, "yield")[0]["kind"], "Y3")
        self.assertEqual(len(live.calls), 1)

    def test_server_follow_dragged_members_are_no_y3_while_the_main_walks(self):
        """A member still on the long move's server follow walks with the main during an escort: no Y3 (a) (the main
        moved in that window; this is the runner's extra condition, see the README)."""
        w, live, lp = make()
        w.corpse("c1", (28, 0, 0), can=("Owenheal",))
        w.pos["Owenheal"] = [-1, 0, 0]
        w.following["Owenlight"] = "Owentank"
        warm(w, lp)
        started(w, lp)
        step(w, lp, 8)
        self.assertEqual(lines(lp, "yield"), [])
        self.assertEqual(lp.run_done(1)["how"], "done")

    def test_a_corpse_done_is_not_looted_again_within_15_minutes(self):
        w, live, lp = make()
        w.corpse("c1", (8, 0, 0))
        warm(w, lp)
        calm(w, lp, 7)
        step(w, lp, 4)
        n = len(live.calls)
        self.assertEqual(n, 2)
        w.corpses["c1"]["can"] = set(MEMBERS)
        calm(w, lp, 8)
        self.assertEqual(len(live.calls), n, "done ids: not again")
        self.assertEqual(lp.start_run("api", by="x")["accepted"], True)
        step(w, lp, 2)
        self.assertEqual(len(live.calls), n)

    def test_trading_member_not_sent(self):
        w, live, lp = make()
        t = w.root / "data" / "trade" / "Owenlight.json"
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_text(json.dumps({"schema": 1, "self": "Owenlight", "trade": {"to": "Owenheal", "state": "offered"}}),
                     encoding="utf-8")
        w.corpse("c1", (3, 0, 0), can=("Owenlight", "Owentank"))
        warm(w, lp)
        started(w, lp)
        step(w, lp, 3)
        self.assertEqual({c[1] for c in live.calls}, {"Owentank"})



class CodeReview(unittest.TestCase):
    """review-lootplus-code-20261209 (Supervisor msg_50a4f69a2f1f, msg_3dd6f82ec015): the cap on what a loot left,
    an unread main, a respawned mob's id, the config file, the first looter changed, "not next to it", master loot's
    reply, clearing's level, the exit's stop, and the test gaps of its section "测试和变异"."""

    LINEN = {"id": 2589, "name": "Linen Cloth", "reason": "bags_full"}

    def test_a_unique_rare_bop_left_beside_a_bags_full_item_closes_the_corpse_at_once(self):
        """Item 1 (the review's probe): Owentank's loot leaves Linen Cloth (bags_full) and Emberstone Staff (rare,
        bind on pickup, unique: he carries one): nobody else is sent (Owenheal, 3 yd away, would take the staff in
        the same tick); a manual line for the staff with its reason; the corpse is closed."""
        w, live, lp = make()
        w.corpse("c1", (0, 1, 0), can=("Owentank", "Owenheal"),
                 loot={"Owentank": loot(remaining=[self.LINEN, {"id": 5201, "name": "Emberstone Staff",
                                                                "reason": "unique"}])})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 6)
        self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot")])
        m = lines(lp, "manual")
        self.assertEqual([(x["item"], x["reason"]) for x in m], [(5201, "unique")])
        self.assertEqual(lp.run_done(n)["how"], "done")
        self.assertIn("c1", lp.done_ids)

    def test_a_leftover_not_in_the_cache_waits_for_its_item_info(self):
        """Item 1 / item 6: a leftover the item cache does not know: nobody loots the corpse until its item_info is
        back; it fails -> counted as capped (manual, closed); a common item -> what did not fit goes to the one with
        room (Owenheal)."""
        for answer in ("fails", "common"):
            w, live, lp = make()
            w.corpse("c1", (0, 1, 0), can=("Owentank", "Owenheal"), after=("Owenheal",),   # Linen still on it
                     loot={"Owentank": loot(remaining=[self.LINEN, {"id": 990777, "name": "Odd Stone",
                                                                    "reason": "unique"}])})
            if answer == "common":
                w.items[990777] = {"id": 990777, "name": "Odd Stone", "quality": "common", "quality_id": 1,
                                   "bind": "none", "class": "trade_goods", "sell_price": 5}
            warm(w, lp)
            n = started(w, lp)
            step(w, lp)
            self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot")], answer)
            self.assertIn("rem_wait", lp.run["corpses"]["c1"], answer)
            step(w, lp, 4)
            if answer == "fails":
                self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot"), ("Owentank", "item_info")])
                self.assertEqual([x["item"] for x in lines(lp, "manual")], [990777])
            else:
                self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot"), ("Owentank", "item_info"),
                                                                ("Owenheal", "loot")])
                self.assertEqual(lines(lp, "manual"), [])
            self.assertEqual(lp.run_done(n)["how"], "done", answer)

    def test_the_later_looters_check_the_cap_again(self):
        """5.2 (followup item 4), the second guard behind item 1: what the first looter left passed the check at his
        loot (Odd Stone common in the cache) and the cache says rare bind on pickup by the next record: the later
        looters' step (after_looters) closes the corpse all the same, a manual line, nobody else loots it."""
        from lootplus.tests.support import ITEMS
        odd = {"id": 990777, "name": "Odd Stone", "quality": "common", "quality_id": 1, "bind": "none",
               "class": "trade_goods", "sell_price": 5}
        w, live, lp = make(items={**ITEMS, 990777: odd})
        w.corpse("c1", (1, 1, 0), can=("Owentank", "Owenheal"), after=("Owenheal",),
                 loot={"Owentank": loot(remaining=[{"id": 990777, "name": "Odd Stone", "reason": "unique"}])})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp)
        self.assertEqual(lines(lp, "manual"), [])
        lp.items[990777] = dict(odd, quality="rare", quality_id=3, bind="on_pickup")
        step(w, lp, 3)
        self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot")])
        self.assertEqual([x["item"] for x in lines(lp, "manual")], [990777])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_bags_full_sends_the_one_with_the_most_room(self):
        """5.3 bags_full item 3 (the review's gap 3): Linen Cloth (cloth, a kept kind) did not fit in Owentank's
        bags: Owenheal (most room, then the order) loots it. Owentank, with more still (usable 13: free - 4), is the
        first looter (Supervisor msg_06691eefe720, msg_33068adefa11)."""
        w, live, lp = make()
        w.bags["Owenheal"]["free"] = 12
        w.bags["Owentank"]["free"] = 17
        w.corpse("c1", (0, 1, 0), can=("Owentank", "Owenheal"), loot={"Owentank": loot(remaining=[self.LINEN])})
        warm(w, lp)
        started(w, lp)
        step(w, lp, 3)
        self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot"), ("Owenheal", "loot")])

    def test_the_main_unread_for_one_record_while_escorting_is_waited_out(self):
        """Item 2 (the review's probe): the main's record entry unreadable once while it walks Owenheal to his
        corpse: that tick sends nothing, nobody is dropped ("换了地图" was), the run goes on and he loots."""
        w, live, lp = make({"auto": False})
        w.corpse("c1", (0, 25, 0), can=("Owenheal",))
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 2)
        k = len(live.calls)
        w.unread.add("Owentank")
        step(w, lp)
        self.assertEqual(len(live.calls), k, "the main unread: nothing sent this tick")
        w.unread.discard("Owentank")
        for _ in range(15):
            step(w, lp)
            if lp.run_done(n):
                break
        self.assertEqual(lp.run_done(n)["how"], "done")
        self.assertIn(("Owenheal", "loot"), [c[1:3] for c in live.calls])
        self.assertFalse([s for s in lines(lp, "skip") if s["why"] in ("换了地图", "没有能拾取的人")])

    def test_the_main_unread_3_s_ends_the_run_like_a(self):
        w, live, lp = make({"auto": False})
        w.speed["Owenlight"] = 2.0
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        warm(w, lp)
        n = started(w, lp)
        step(w, lp)
        k = len(live.calls)
        w.unread.add("Owentank")
        step(w, lp, 2)
        self.assertIsNone(lp.run_done(n), "under 3 s: it waits")
        step(w, lp, 2)
        self.assertEqual((lp.run_done(n)["how"], lines(lp, "stop")[-1]["kind"]), ("unread", "A"))
        self.assertEqual((len(live.calls), live.now_calls), (k, []))
        self.assertFalse([s for s in lines(lp, "skip") if s.get("who") == "Owenlight"])

    def test_a_later_looter_unread_for_one_record_still_gets_his_share(self):
        """Item 2, the later looters: one record Owenheal cannot be read is no reason to give his share up (3 s)."""
        w, live, lp = make(drops={"100": {"3716": {"per_person": True}}})
        party_items(w, Owenheal={"quests": [obj(559, 3716, 4, 10, "Murloc Head")]})
        w.corpse("c1", (1, 1, 0), can=("Owentank", "Owenheal"), after=("Owenheal",),
                 loot={"Owentank": loot(gold=37), "Owenheal": loot({"id": 3716, "name": "Murloc Head"})})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp)
        w.unread.add("Owenheal")
        step(w, lp)
        w.unread.discard("Owenheal")
        step(w, lp, 4)
        self.assertIn(("Owenheal", "loot"), [c[1:3] for c in live.calls])
        self.assertIn("Owenheal 拾 Bluegill Forager (L20)：Murloc Head（Q559 4→5/10）", lp.run_done(n)["summary"])

    def test_a_walker_on_another_map_is_dropped(self):
        """3.3 A (the review's gap 2): both maps read and not the same: his queue stops, nothing more to him; the
        main's map not read (an entry without it) is no change of map."""
        w, live, lp = make()
        w.speed["Owenlight"] = 2.0
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        warm(w, lp)
        started(w, lp)
        step(w, lp, 2)
        w.maps["Owentank"] = None
        step(w, lp)
        self.assertFalse([s for s in lines(lp, "skip") if s.get("who") == "Owenlight"], "no map read: not dropped")
        w.maps["Owentank"] = 0
        w.maps["Owenlight"] = 1
        step(w, lp)
        self.assertIn("换了地图", [s["why"] for s in lines(lp, "skip") if s.get("who") == "Owenlight"])
        k = len(live.calls)
        step(w, lp, 4)
        self.assertEqual(len(live.calls), k)

    def test_nobody_loots_a_corpse_while_what_was_left_waits_for_its_item_info(self):
        """Item 1: Owenheal (a later looter) leaves an item the cache does not know; Owenfrost, queued for the same
        corpse, does not loot it in that tick nor later: its item_info fails, so it counts as capped and the corpse is
        closed to everyone."""
        w, live, lp = make()
        fin = [obj(1, 2000, 1, 5, "Murloc Fin")]               # the learning period (msg_adabd22f49ee)
        party_items(w, Owenheal={"quests": fin}, Owenfrost={"quests": fin})
        w.corpse("c1", (-1, 1, 0), can=("Owentank", "Owenheal", "Owenfrost"), after=("Owenheal", "Owenfrost"),
                 loot={"Owentank": loot(gold=37),
                       "Owenheal": loot(remaining=[{"id": 990777, "name": "Odd Stone", "reason": "unique"}])})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 5)
        self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot"), ("Owenheal", "loot"),
                                                        ("Owentank", "item_info")])
        self.assertEqual([x["item"] for x in lines(lp, "manual")], [990777])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_the_tables_by_corpse_id_are_kept_15_minutes(self):
        """Item 3: the saw-can baseline and loot+'s loot times are bounded as the done set is (15 minutes)."""
        w, live, lp = make({"auto": False})
        w.corpse("c1", (2, 1, 0), can=("Owenlight",))
        warm(w, lp)
        started(w, lp)
        step(w, lp, 3)
        del w.corpses["c1"]
        self.assertTrue(lp.can_seen and lp.loot_t)
        step(w, lp, 905)
        self.assertEqual((lp.can_seen, lp.loot_t, lp.done_ids), ({}, {}, {}))

    def test_a_respawned_mob_s_new_corpse_is_looted_again_and_y4_judged_afresh(self):
        """Item 3 (Supervisor msg_3dd6f82ec015): c1 is looted; its mob comes back alive with the same id (the record's
        mobs) and dies again within 15 minutes: the done set, the saw-can baseline and loot+'s loot time of c1 are
        forgotten, so the new corpse is planned, and the helmsman looting it by hand is Y4 again."""
        w, live, lp = make({"auto": False})
        w.corpse("c1", (2, 1, 0), can=("Owenlight",))
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 3)
        self.assertEqual((lp.run_done(n)["how"], "c1" in lp.done_ids, "c1" in lp.loot_t), ("done", True, True))
        del w.corpses["c1"]
        step(w, lp, 60)
        w.mobs = [{"id": "c1", "name": "Bluegill Forager", "pos": [0, 25, 0], "reaction": "hostile", "alive": True}]
        step(w, lp)
        self.assertEqual(("c1" in lp.done_ids, "c1" in lp.loot_t, [k for k in lp.can_seen if k[0] == "c1"]),
                         (False, False, []))
        w.mobs = []
        w.speed["Owenlight"] = 2.0
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))   # killed again: a new corpse, the same id
        step(w, lp, 2)
        n = started(w, lp)
        self.assertEqual([t["corpse"] for t in lines(lp, "start")[-1]["tasks"]], ["c1"])
        step(w, lp, 2)
        c = w.corpses["c1"]
        c["can"].discard("Owenlight")
        c["looted"].add("Owenlight")
        step(w, lp, 2)
        self.assertEqual(lp.run_done(n)["how"], "yield")
        self.assertEqual(lines(lp, "yield")[-1]["kind"], "Y4")

    def test_a_mob_back_during_the_run_keeps_its_corpse_out_of_the_done_set(self):
        """Item 3: c1 looted, the run still walks Owenlight to c2, and c1's mob comes back meanwhile: at the run's end
        c1 is not put in the done set (its next corpse is a new one); c2 is."""
        w, live, lp = make()
        w.speed["Owenlight"] = 2.0
        w.corpse("c1", (1, 1, 0), can=("Owentank",))
        w.corpse("c2", (0, 12, 0), can=("Owenlight",))
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 2)
        del w.corpses["c1"]
        w.mobs = [{"id": "c1", "name": "Bluegill Forager", "pos": [-25, 0, 0], "reaction": "hostile", "alive": True}]
        step(w, lp)
        w.mobs = []
        for _ in range(10):
            step(w, lp)
            if lp.run_done(n):
                break
        self.assertEqual(lp.run_done(n)["how"], "done")
        self.assertEqual(("c1" in lp.done_ids, "c2" in lp.done_ids), (False, True))

    def test_an_unreadable_config_keeps_the_last_good_values(self):
        """Item 4 (the review's probe): a half-written config.json keeps the last good values: the run goes on, auto
        off stays, and a good file again with another key changed does not bring loot+ back (only "mode" does)."""
        w, live, lp = make()
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        warm(w, lp)
        started(w, lp)
        step(w, lp, 2)
        good = lp.cfg_path.read_text(encoding="utf-8")
        lp.cfg_path.write_text(good[: len(good) // 2], encoding="utf-8")
        lp.cfg_key = None
        step(w, lp)
        self.assertIsNone(lp.run_done(1), "a bad read stops nothing")
        self.assertEqual((lp.cfg["mode"], lines(lp, "config")[-1]["kept"]), ("live", True))
        self.assertTrue(lines(lp, "config")[-1]["problems"])
        lp.cfg_path.write_text(good, encoding="utf-8")
        lp.cfg_key = None
        with mock.patch.object(type(lp), "_tick", side_effect=RuntimeError("boom")):
            step(w, lp, 3)
        self.assertTrue(lp.auto_off)
        lp.cfg_path.write_text(good[: len(good) // 2], encoding="utf-8")
        lp.cfg_key = None
        step(w, lp)
        self.assertTrue(lp.auto_off, "a bad read is no change of mode")
        lp.cfg_path.write_text(json.dumps(dict(json.loads(good), auto=False)), encoding="utf-8")   # another key
        lp.cfg_key = None
        step(w, lp)
        self.assertEqual((bool(lp.auto_off), lp.level("loot")), (True, "off"))

    def test_a_new_first_looter_waits_for_a_record_that_shows_the_corpse(self):
        """Item 7: Owenlight's loot fails in a record without corpse_view (the corpse not in it): the corpse stays
        open and the next record that shows it gives it to Owentank; without such a record for corpse_s it is closed."""
        for shown in (True, False):
            w, live, lp = make()
            w.corpse("c1", (2, 6, 0), can=("Owenlight", "Owentank"))
            w.replies[("Owenlight", "loot")] = [GameError("loot: it is locked")]
            warm(w, lp)
            n = started(w, lp)
            step(w, lp)
            self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "move_to")])
            w.corpse_view = {k: False for k in MEMBERS}
            step(w, lp)
            self.assertEqual(live.calls[-1][1:3], ("Owenlight", "loot"))
            self.assertIsNone(lp.run_done(n), shown)
            if shown:
                w.corpse_view = {k: True for k in MEMBERS}
                step(w, lp, 3)
                self.assertEqual([c[1:3] for c in live.calls[2:]], [("Owentank", "move_to"), ("Owentank", "loot")])
                self.assertFalse([s for s in lines(lp, "skip") if s["why"] == "没有能拾取的人"])
            else:
                step(w, lp, 13)
                self.assertTrue([s for s in lines(lp, "skip") if "秒没在记录里看到这具尸体" in s["why"]])
                self.assertEqual(len(live.calls), 2)
            self.assertEqual(lp.run_done(n)["how"], "done", shown)

    def test_not_next_to_it_walks_once_more_then_loots(self):
        """Item 8 (7.4: "再走一次（最多一次）"): the loot refused as not next to it: one more move_to to the corpse,
        then the loot."""
        w, live, lp = make()
        w.corpse("c1", (0, 6, 0), can=("Owenlight",))
        w.replies[("Owenlight", "loot")] = [GameError("loot: you are not next to it")]
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 5)
        self.assertEqual([c[2] for c in live.calls if c[1] == "Owenlight"], ["move_to", "loot", "move_to", "loot"])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def gear_run(self, replies=None, assign_fail=None):
        w, live, lp = make({"parts": {"loot": "live", "clear": "dryrun", "gear": "live"}})
        party_items(w, **{n: {"skills": {"weapons": {"Staves": 100, "Swords": 100}}, "equipment": {"slots": {}}}
                          for n in MEMBERS})
        w.corpse("c1", (1, 1, 0), can=("Owentank",), owner="Owentank",
                 loot={"Owentank": loot(master=[{"slot": 1, "id": 5195, "name": "Gold-flecked Gloves", "count": 1}])})
        w.replies.update(replies or {})
        w.assign_fail.update(assign_fail or {})
        return w, live, lp

    def test_loot_assign_s_reply_is_checked(self):
        """Item 9: the reply names another item than planned: an error line and a manual line, no second try."""
        w, live, lp = self.gear_run(replies={("Owentank", "loot_assign"): [{"ok": True, "item": 5201, "to": "Owenlight"}]})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 4)
        self.assertEqual(len([c for c in live.calls if c[2] == "loot_assign"]), 1)
        self.assertEqual([x.get("key") for x in lines(lp, "error")], ["assign_reply"])
        self.assertEqual([x["item"] for x in lines(lp, "manual")], [5195])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_loot_assign_failed_the_next_receiver_once(self):
        """5.5 item 8 (the review's gap 4): loot_assign to Owenlight fails: the next one is somebody else."""
        w, live, lp = self.gear_run(assign_fail={"Owenlight": "not eligible"})
        warm(w, lp)
        started(w, lp)
        step(w, lp, 5)
        to = [c[3]["player"] for c in live.calls if c[2] == "loot_assign"]
        self.assertEqual(to[0], "Owenlight")
        self.assertGreaterEqual(len(to), 2)
        self.assertNotEqual(to[1], "Owenlight")

    def test_one_action_a_member_a_tick(self):
        """2.2 / 5.1 (the review's gap 1): the tick Owentank hands an item out (loot_assign) he does not also start
        walking to his next corpse; that goes a tick later."""
        w, live, lp = self.gear_run()
        w.corpse("c2", (0, 20, 0), can=("Owentank",))
        warm(w, lp)
        started(w, lp)
        step(w, lp, 4)
        tank = [(c[0], c[2]) for c in live.calls if c[1] == "Owentank"]
        self.assertEqual([x[1] for x in tank][:3], ["loot", "loot_assign", "move_to"])
        self.assertEqual(len({t for t, _ in tank[:3]}), 3, tank)

    def test_the_summary_waits_for_the_escort_hit_s_delay(self):
        """Item 12: a hit during an escort step ends the run (A) at once; its summary line is written once module 2
        lets the party fight (escort_hit with max_s, the delay), run_done has the result at once."""
        w, live, lp = make()
        w.corpse("c1", (28, 0, 0), can=("Owenheal",))
        w.pos["Owenheal"] = [-1, 0, 0]
        warm(w, lp)
        n = started(w, lp)
        step(w, lp)
        w.attacked.add("Owenblade")
        w.travel = "hold"
        step(w, lp)
        self.assertEqual(lp.run_done(n)["how"], "fighting")
        self.assertEqual(lines(lp, "summary"), [])
        step(w, lp, 2)
        w.travel = "released"
        step(w, lp)
        s = lines(lp, "summary")
        self.assertEqual([x["escort_hit"] for x in s], [{"n": 1, "max_s": 3.0}])
        self.assertEqual(lines(lp, "start")[0]["method"], "free_for_all")

    def test_the_exit_stops_each_walker_once_within_1_s(self):
        """Host item 3 / 4 (Supervisor msg_50a4f69a2f1f): a method 2 run, three members walking; the exit: each one
        stopped with call_now_once, at most once (a lost answer is not sent again), the next one only while the 1 s
        lasts (each send 0.6 s here), the rest given up (halt_late); the main is never stopped. Stop all / kill all
        (Supervisor msg_b3ad6ef05219): the same stop, the stop line's how stop_all / kill_all."""
        for how in ("exit", "stop_all", "kill_all"):
            w, live, lp = make({"longmove_delegate": True, "auto": False, "escort_yd": 30})
            w.speed.update(Owenlight=1.0, Owenheal=1.0, Owenblade=1.0)
            w.corpse("c1", (0, 20, 0), can=("Owenlight",))
            w.corpse("c2", (-20, 0, 0), can=("Owenheal",))
            w.corpse("c3", (20, 2, 0), can=("Owenblade",))
            warm(w, lp)
            self.assertTrue(lp.start_run("longmove", max_s=30)["accepted"])
            step(w, lp, 2)
            self.assertEqual(sorted(c[1] for c in live.calls if c[2] == "move_to"),
                             ["Owenblade", "Owenheal", "Owenlight"])
            w.call_s = 0.6
            w.replies[("Owenlight", "move_to")] = [GameError("Owenlight move_to: reset", lost=True)]
            self.assertTrue(lp.stop(how, halt=True))
            self.assertEqual([c[1:3] for c in live.now_calls], [("Owenlight", "move_to"), ("Owenheal", "move_to")], how)
            self.assertEqual([round(x, 2) for x in live.once_limits], [1.0, 0.4], how)
            stop = lines(lp, "stop")[-1]
            self.assertEqual((stop["how"], stop["kind"], stop.get("halted"), stop.get("halt_failed"),
                              stop.get("halt_late")), (how, "B", ["Owenheal"], ["Owenlight"], ["Owenblade"]))
            self.assertEqual(lp.run_done(1)["how"], how)

    def test_the_exit_reads_no_view_and_stops_them_at_the_last_tick_s_positions(self):
        """Supervisor msg_da4ee6e50882: the exit's B stop does not read the view again (a slow /api/party read takes
        up to 1.5 s, past the exit's 1 s): it stops each one at the position of the last tick's view. The record (a
        local file) is read: a fight begun since the last tick still makes it A (test_a_and_b_at_once_is_a). Stop all
        / kill all (Supervisor msg_b3ad6ef05219) so too."""
        for how in ("exit", "stop_all", "kill_all"):
            w, live, lp = make({"longmove_delegate": True, "auto": False, "escort_yd": 30})
            w.speed.update(Owenheal=1.0)
            w.corpse("c2", (-20, 0, 0), can=("Owenheal",))
            warm(w, lp)
            self.assertTrue(lp.start_run("longmove", max_s=30)["accepted"])
            step(w, lp, 2)
            seen = lp.last_view["members"]["Owenheal"]["pos"]
            w.pos["Owenheal"] = [-15.0, 0.0, 0.0]                 # he walked on since: a fresh read would say so

            def no_view():
                raise AssertionError("the view read at the exit")
            live.view = no_view
            self.assertTrue(lp.stop(how, halt=True))
            (call,) = [c for c in live.now_calls if c[1] == "Owenheal"]
            self.assertEqual([call[3][k] for k in ("x", "y", "z")], [round(v, 2) for v in seen], how)
            self.assertEqual(lines(lp, "stop")[-1].get("halted"), ["Owenheal"], how)

    def test_run_done_names_the_corpses_it_looted(self):
        """Host item 9: run_done gives the ids of the corpses loot+ looted (the walker counts them as looted)."""
        w, live, lp = make()
        w.corpse("c1", (8, 0, 0))
        w.corpse("c2", (0, 40, 0))
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 4)
        self.assertEqual(lp.run_done(n)["looted"], ["c1"])


class Before1b(unittest.TestCase):
    """loot+ before phase 1b (Supervisor msg_bba252347100; review-lootplus-code-followup-20261209): the loot method
    from the config, checked against the loot replies; a free for all's first looter by can, never by the
    loot_owner; switch before clearing (and after a bags_full); what still waited for its item_info at a run's end;
    the review's test gaps (E1, E11, E18-E20)."""

    LINEN = {"id": 2589, "name": "Linen Cloth", "reason": "bags_full"}
    STV_FREE = {"Owentank": 0, "Owenlight": 4, "Owenheal": 13, "Owenfrost": 0, "Owenblade": 9}

    def stv(self, cfg=None):
        """The STV leopards (2026-12-09 13:07-13:57, Stranglethorn, free for all): Owentank's bags full, Owenlight /
        Owenheal / Owenblade with room, the corpse's loot_owner Owentank (the first to hit), everyone sees can."""
        w, live, lp = make(cfg)
        for n, f in self.STV_FREE.items():
            w.bags[n]["free"] = f
        party_items(w, Owentank={"inventory": [{"id": 878, "name": "Fist-sized Spinneret", "count": 3, "quality": 0,
                                                "container": "backpack", "slot": 4}]})
        w.corpse("c1", (0.5, 0.2, 0), owner="Owentank", entry=681, name="Young Stranglethorn Tiger")
        return w, live, lp

    def test_stv_leopards_the_first_looter_has_room_and_sees_can(self):
        """Free for all (config): the first looter is not Owentank but the one with the most free slots within 15 yd
        who sees can (Owenheal, 13; Supervisor msg_06691eefe720; before, the nearest tank side member with room,
        Owenlight); Owentank's bags are not cleared (no destroy line, live run and the 1a dry run); the
        start line's method is free_for_all from the config, its task says why."""
        for mode in ("live", "dryrun"):
            w, live, lp = self.stv({"mode": mode, "auto": mode == "dryrun"})
            warm(w, lp)
            if mode == "live":
                n = started(w, lp)
                step(w, lp, 3)
                self.assertEqual([c[1:3] for c in live.calls if c[2] == "loot"], [("Owenheal", "loot")])
                self.assertEqual(lp.run_done(n)["how"], "done")
            else:
                calm(w, lp, 8)
                self.assertEqual(live.calls, [])
                self.assertEqual([(x["who"], x["rule"]) for x in lines(lp, "corpse")], [("Owenheal", "near_free")])
            start = lines(lp, "start")[0]
            self.assertEqual((start["method"], start["method_from"], start["method_place"]),
                             ("free_for_all", "config", "continent"), mode)
            self.assertEqual([(t["who"], t["rule"], t["why"]) for t in start["tasks"]],
                             [("Owenheal", "near_free", "选 Owenheal：空格 13 最多（15 码内）")], mode)
            self.assertEqual(lines(lp, "destroy"), [], f"{mode}: Owentank's bags are not cleared")
            self.assertFalse([s for s in lines(lp, "skip") if s.get("who") == "Owentank"], mode)

    def test_stv_on_master_loot_the_owner_s_full_bags_leave_it(self):
        """The same corpse with master loot configured where the main is: the corpse is the master looter's
        (Owentank, the config's; review-lootplus-1b item 2) and his bags are full: nobody loots it, nothing is
        cleared or read (loot+ never destroys an item, Supervisor msg_6391c15f140f): a skip line "包满：尸体归
        Owentank"; the start line names him. With 2 free he is the first looter as before."""
        w, live, lp = self.stv({"loot_method": {"continent": "master"}})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 3)
        start = lines(lp, "start")[0]
        self.assertEqual((start["method"], start["master_looter"], start["tasks"]), ("master", "Owentank", []))
        self.assertEqual((live.calls, lines(lp, "destroy")), ([], []))
        self.assertEqual([s["why"] for s in lines(lp, "skip")], ["包满：尸体归 Owentank"])
        self.assertEqual(lp.run_done(n)["how"], "done")
        w, live, lp = self.stv({"loot_method": {"continent": "master"}})
        w.bags["Owentank"]["free"] = 2
        warm(w, lp)
        started(w, lp)
        step(w, lp, 3)
        self.assertEqual([(t["who"], t["rule"]) for t in lines(lp, "start")[0]["tasks"]], [("Owentank", "master")])
        self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot")])

    def test_the_room_gone_at_the_corpse_another_one_with_room_loots_it(self):
        """5.3 at the corpse: Owenlight had 2 free at the plan, his first corpse gave him a new item (1 left): his
        second corpse goes to Owenblade (sees can, room); nothing is cleared for him (loot+ never destroys an item).
        Owenblade's bag read is old (free not known): Owenlight, the most free known, gets both at the plan
        (Supervisor msg_06691eefe720)."""
        w, live, lp = make()
        w.bags["Owenlight"]["free"] = 2
        w.bags["Owentank"]["free"] = 0
        w.bags["Owenblade"]["age_s"] = 900
        party_items(w, Owenlight={"inventory": [{"id": 878, "name": "Fist-sized Spinneret", "count": 3, "quality": 0,
                                                 "container": "backpack", "slot": 4}]})
        w.corpse("c1", (2, 1, 0), can=("Owenlight", "Owenblade"),
                 loot={"Owenlight": loot(dict(self.LINEN, reason=None))})
        w.corpse("c2", (3, 0, 0), can=("Owenlight", "Owenblade"))
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual([t["who"] for t in lines(lp, "start")[0]["tasks"]], ["Owenlight", "Owenlight"])
        step(w, lp, 4)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "loot"), ("Owenblade", "loot")])
        self.assertIn("包满：换成 Owenblade", [s["why"] for s in lines(lp, "skip") if s.get("who") == "Owenlight"])
        self.assertEqual(lines(lp, "destroy"), [])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_the_plan_counts_what_loot_plus_made_him_take(self):
        """5.3: the plan's free slots are the runner's (the record's minus what loot+ made him take since that bag
        read): a second run right after the first does not pick Owenlight (3 free by the record, the most; 1 now:
        two new items)."""
        w, live, lp = make({"auto": False})
        w.bags["Owenlight"]["free"] = 3
        w.bags["Owenblade"]["free"] = 2
        w.corpse("c1", (2, 1, 0), can=("Owenlight",), loot={"Owenlight": loot(dict(self.LINEN, reason=None),
                                                                              {"id": 730, "name": "Murloc Eye"})})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 3)
        self.assertEqual(lp.run_done(n)["how"], "done")
        w.corpse("c3", (3, 0, 0), can=("Owenlight", "Owenblade"))
        step(w, lp)
        started(w, lp)
        self.assertEqual([(t["corpse"], t["who"]) for t in lines(lp, "start")[-1]["tasks"]], [("c3", "Owenblade")])
        # review-lootplus-1b item 3: the start line's free is what the plan used (the runner's count), not the read
        self.assertEqual([s["free"]["Owenlight"] for s in lines(lp, "start")], [3, 1])

    def test_on_master_loot_nobody_but_the_master_looter_loots_his_corpse(self):
        """5.2 / 7.4 on master loot (config): the corpse's loot_owner Owenlight (the first to hit) is not its owner,
        the master looter Owentank (the config's) is; his loot fails; another first looter is looked for, but the
        corpse is his: it is closed (nobody else loots it)."""
        w, live, lp = make({"loot_method": {"continent": "master"}})
        w.corpse("c1", (2, 1, 0), owner="Owenlight")
        w.replies[("Owentank", "loot")] = [GameError("loot: it is locked")]
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 4)
        self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot")])
        self.assertTrue([s for s in lines(lp, "skip") if s["why"].startswith("没有能拾取的人（尸体归 Owentank（master）")])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_bags_full_goes_to_one_who_sees_can(self):
        """5.3 bags_full item 3 in the first looter's order: Linen Cloth did not fit in Owentank's bags; Owenheal (12
        free) does not see the corpse's can, Owenblade (5 free) does: Owenblade loots it."""
        w, live, lp = make()
        w.bags["Owenheal"]["free"] = 12
        w.bags["Owenblade"]["free"] = 5
        w.corpse("c1", (0, 1, 0), can=("Owentank", "Owenblade"), loot={"Owentank": loot(remaining=[self.LINEN])})
        warm(w, lp)
        started(w, lp)
        step(w, lp, 3)
        self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot"), ("Owenblade", "loot")])

    def test_a_reply_s_round_robin_turns_the_run_to_the_owners(self):
        """3.8 / 12.6: the config says free for all; Owentank's loot reply leaves a round_robin item: a method line
        (config free_for_all, reply round_robin) and the run goes on as round robin: c2's first looter, picked by can
        (Owenlight), is picked again by its loot_owner (Owenblade) before he set off."""
        w, live, lp = make()
        w.corpse("c1", (0, 1, 0), can=("Owentank",),
                 loot={"Owentank": loot(remaining=[dict(self.LINEN, reason="round_robin")])})
        w.corpse("c2", (1.5, 0, 0), owner="Owenblade")
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual([(t["corpse"], t["who"]) for t in lines(lp, "start")[0]["tasks"]],
                         [("c1", "Owentank"), ("c2", "Owenlight")])
        step(w, lp, 3)
        self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot"), ("Owenblade", "loot")])
        m = lines(lp, "method")
        self.assertEqual([(x["why"], x["method"], x["config"], x["place"], x["who"]) for x in m],
                         [("round_robin", "round_robin", "free_for_all", "continent", "Owentank")])
        self.assertIn("配置是 free_for_all", m[0]["text"])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_the_run_ends_while_a_leftover_waits_for_its_item_info(self):
        """Followup item 2: Owentank's loot leaves Odd Stone (not in the cache) and Linen Cloth; the next tick
        someone is hit (A) or the run times out (B) before item_info goes out: a manual line for Odd Stone ("物品未知，
        可能是蓝色拾取绑定"), no item_info, nobody else loots the corpse."""
        for how in ("fighting", "timeout"):
            w, live, lp = make({"auto": False})
            w.corpse("c1", (0, 1, 0), can=("Owentank", "Owenheal"), after=("Owenheal",),
                     loot={"Owentank": loot(remaining=[self.LINEN, {"id": 990777, "name": "Odd Stone",
                                                                    "reason": "unique"}])})
            warm(w, lp)
            r = lp.start_run("api", by="舵手", max_s=1.5 if how == "timeout" else None)
            step(w, lp)
            self.assertIn("rem_wait", lp.run["corpses"]["c1"], how)
            if how == "fighting":
                w.attacked.add("Owenblade")
            step(w, lp)
            self.assertEqual(lp.run_done(r["run"])["how"], how)
            self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot")], how)
            m = lines(lp, "manual")
            self.assertEqual([(x["item"], x["name"], x["why"]) for x in m],
                             [(990777, "Odd Stone", "物品未知，可能是蓝色拾取绑定（这一轮在等 item_info 时结束了）")], how)
            self.assertIn("待人工分配", lp.run_done(r["run"])["summary"])
            self.assertIn("c1", lp.done_ids, how)

    def test_a_leftover_without_an_id_closes_the_corpse(self):
        """E1 (5.2 / 11.4): a leftover with no id cannot be judged (quality, binding unknown): it counts as capped,
        the corpse is closed (Owenheal is not sent for the Linen beside it), a manual line with item None."""
        w, live, lp = make()
        w.corpse("c1", (0, 1, 0), can=("Owentank", "Owenheal"), after=("Owenheal",),
                 loot={"Owentank": loot(remaining=[self.LINEN, {"name": "Strange Thing", "reason": "unique"}])})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 4)
        self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot")])
        self.assertEqual([(x.get("item"), x["name"]) for x in lines(lp, "manual")], [(None, "Strange Thing")])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_not_next_to_it_and_the_walk_again_deferred_still_walks_first(self):
        """E11 (7.4): the loot refused as not next to it, then the collector backs off: the one more move_to waits
        for its pace (held) and still goes out before the loot."""
        w, live, lp = make({"auto": False})
        w.corpse("c1", (0, 6, 0), can=("Owenlight",))
        w.replies[("Owenlight", "loot")] = [GameError("loot: you are not next to it")]
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 2)
        self.assertEqual([c[2] for c in live.calls if c[1] == "Owenlight"], ["move_to", "loot"])
        w.backoff = 3.0                                     # each call of his 3 s apart from now on
        step(w, lp, 7)
        self.assertEqual([c[2] for c in live.calls if c[1] == "Owenlight"], ["move_to", "loot", "move_to", "loot"])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def escort_hit(self):
        """An escort step, someone hit, module 2 holding fire: run 1 ends (A), its summary waits for the delay."""
        w, live, lp = make({"auto": False})
        w.corpse("c1", (28, 0, 0), can=("Owenheal",))
        w.pos["Owenheal"] = [-1, 0, 0]
        warm(w, lp)
        started(w, lp)
        step(w, lp)
        w.attacked.add("Owenblade")
        w.travel = "hold"
        step(w, lp)
        self.assertEqual((lp.run_done(1)["how"], lines(lp, "summary")), ("fighting", []))
        return w, live, lp

    def test_a_waiting_summary_goes_out_first_at_the_exit_mode_off_and_a_second_hit(self):
        """E18 / E19 / E20 (7.1): the summary waiting for module 2's release is written (max_s null) when the
        service exits, when mode goes off, and before a second escort hit within 15 s starts its own wait."""
        w, live, lp = self.escort_hit()
        lp.stop("exit", halt=True)
        self.assertEqual([(s["run"], s["escort_hit"]) for s in lines(lp, "summary")], [(1, {"n": 1, "max_s": None})])
        w, live, lp = self.escort_hit()
        lp.stop("stop_all", halt=True)
        self.assertEqual(lines(lp, "summary"), [], "stop all (msg_b3ad6ef05219): the service goes on, it waits on")
        w, live, lp = self.escort_hit()
        set_cfg(w, lp, mode="off")
        step(w, lp)
        self.assertEqual([(s["run"], s["escort_hit"]) for s in lines(lp, "summary")], [(1, {"n": 1, "max_s": None})])
        w, live, lp = self.escort_hit()
        w.attacked.clear()
        w.travel = "idle"
        step(w, lp, 6)
        self.assertEqual(lines(lp, "summary"), [], "still within the 15 s")
        started(w, lp)
        step(w, lp)
        w.attacked.add("Owenblade")
        w.travel = "hold"
        step(w, lp)
        self.assertEqual(lp.run_done(2)["how"], "fighting")
        self.assertEqual([(s["run"], s["escort_hit"]) for s in lines(lp, "summary")], [(1, {"n": 1, "max_s": None})])
        self.assertEqual(lp.escort_watch["run"], 2)


class AfterReview1b(unittest.TestCase):
    """review-lootplus-1b-20261209 (Supervisor msg_b3ad6ef05219): master loot's first looter is the config's master
    looter, not the loot_owner (item 2); a free for all's switch at the corpse never closes the corpse by the
    loot_owner (X3) and counts the runner's free slots (X8, item 4)."""

    LINEN = {"id": 2589, "name": "Linen Cloth"}
    GLOVES = {"slot": 1, "id": 5195, "name": "Gold-flecked Gloves", "count": 1}

    def test_a_reply_s_master_loot_sends_the_next_corpse_to_the_master_looter_not_the_full_tagger(self):
        """Review item 2's scenario: the config says free for all; Owenlight's loot of c1 shows master_loot, the run
        goes on as master loot; c2's loot_owner is Owenfrost (the first to hit, bags full): c2, queued by can for
        Owenblade, is picked again for the master looter Owentank (the config's), who loots it. Owenfrost is never
        sent, nothing is cleared for him; the method line names the master looter, Owenlight's corpse line says his
        master_loot does not check him (master_checked false)."""
        w, live, lp = make()
        w.bags["Owenfrost"]["free"] = 0
        w.corpse("c1", (2, 1, 0), can=("Owenlight",), loot={"Owenlight": loot(master=[self.GLOVES])})
        w.corpse("c2", (1, 3, 0), owner="Owenfrost")
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual([(t["corpse"], t["who"]) for t in lines(lp, "start")[0]["tasks"]],
                         [("c1", "Owenlight"), ("c2", "Owenblade")])
        step(w, lp, 4)
        self.assertEqual([c[1:4] for c in live.calls if c[2] == "loot"],
                         [("Owenlight", "loot", {"target": "c1"}), ("Owentank", "loot", {"target": "c2"})])
        self.assertEqual([c for c in live.calls if c[1] == "Owenfrost"], [])
        self.assertEqual(lines(lp, "destroy"), [])
        self.assertEqual([s for s in lines(lp, "skip") if s.get("who") == "Owenfrost"], [])
        self.assertEqual([(m["why"], m["method"], m["config"], m["who"], m["master_looter"])
                          for m in lines(lp, "method")],
                         [("master_loot", "master", "free_for_all", "Owenlight", "Owentank")])
        self.assertEqual([(x["who"], x["id"], x.get("master_checked")) for x in lines(lp, "corpse")],
                         [("Owenlight", "c1", False), ("Owentank", "c2", None)])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_the_master_looter_s_own_master_loot_checks_him(self):
        """Master loot configured where the main is, master_looter Owenlight: the corpse's loot_owner Owentank (the
        first to hit) is not sent, Owenlight is (rule master); his reply with master_loot checks him (master_checked
        true); the start line names him."""
        w, live, lp = make({"loot_method": {"continent": "master"}, "master_looter": "Owenlight"})
        w.corpse("c1", (2, 1, 0), owner="Owentank", loot={"Owenlight": loot(master=[self.GLOVES])})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 3)
        start = lines(lp, "start")[0]
        self.assertEqual((start["method"], start["master_looter"], [(t["who"], t["rule"]) for t in start["tasks"]]),
                         ("master", "Owenlight", [("Owenlight", "master")]))
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "loot")])
        self.assertEqual([(x["who"], x.get("master_checked")) for x in lines(lp, "corpse")], [("Owenlight", True)])
        self.assertEqual(lines(lp, "method"), [])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_x3_a_free_for_all_s_switched_corpse_is_never_closed_by_its_loot_owner(self):
        """Review item 4 (X3): free for all, c1's loot_owner Owentank. The plan gives him c0 and c1 (he has room:
        9, usable 5, the most; Supervisor msg_06691eefe720, msg_33068adefa11); c0 gives him four new items (5 left,
        usable 1: the 4 he keeps), so at c1 he is switched to Owenlight (one with room); Owenlight's
        loot fails: c1 goes to a third one who sees can (Owenheal), it is not closed as Owentank's."""
        w, live, lp = make()
        w.bags["Owentank"]["free"] = 9
        w.bags["Owenlight"]["free"] = w.bags["Owenheal"]["free"] = 3
        w.corpse("c0", (0, 0.3, 0), can=("Owentank",), loot={"Owentank": loot(self.LINEN, *MAIN_LAST[:3])})
        w.corpse("c1", (-0.8, 0, 0), can=("Owentank", "Owenlight", "Owenheal"), owner="Owentank")
        w.replies[("Owenlight", "loot")] = [GameError("loot: it is locked")]
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual([(t["corpse"], t["who"]) for t in lines(lp, "start")[0]["tasks"]],
                         [("c0", "Owentank"), ("c1", "Owentank")])
        step(w, lp, 4)
        self.assertEqual([(c[1], c[3].get("target")) for c in live.calls if c[2] == "loot"],
                         [("Owentank", "c0"), ("Owenlight", "c1"), ("Owenheal", "c1")])
        self.assertIn("包满：换成 Owenlight（Owentank 空格 5，可用 1 < 2，主力不拾）",
                      [s["why"] for s in lines(lp, "skip") if s.get("who") == "Owentank"])
        self.assertFalse([s for s in lines(lp, "skip") if "尸体归" in s["why"]])
        self.assertEqual(lp.run_done(n)["how"], "done")
        self.assertIn("c1", lp.run_done(n)["looted"])

    def test_x8_the_switch_counts_what_loot_plus_made_the_candidate_take(self):
        """Review item 4 (X8): free for all; Owentank (9 free, usable 5: Supervisor msg_33068adefa11) and Owenlight
        (4 free) each loot a corpse that leaves them 5 / 1 (four / three new items; by the runner's count; the record
        still says 9 / 4), Owentank usable 1 (the 4 he keeps). At c1
        Owentank (the most usable at the plan, Supervisor msg_06691eefe720) is switched: not to
        Owenlight (4 by the record, the most; 1 now), to Owenheal (room): one switch, Owenlight never switched to."""
        w, live, lp = make()
        w.bags["Owentank"]["free"] = 9
        w.bags["Owenlight"]["free"] = 4
        w.bags["Owenheal"]["free"] = 3
        w.corpse("c0", (0, 0.3, 0), can=("Owentank",), loot={"Owentank": loot(self.LINEN, *MAIN_LAST[:3])})
        w.corpse("c9", (2, 0.3, 0), can=("Owenlight",), loot={"Owenlight": loot(self.LINEN, *MAIN_LAST[:2])})
        w.corpse("c1", (-0.8, 0, 0), can=("Owentank", "Owenlight", "Owenheal"))
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual([(t["corpse"], t["who"]) for t in lines(lp, "start")[0]["tasks"]],
                         [("c0", "Owentank"), ("c1", "Owentank"), ("c9", "Owenlight")])
        step(w, lp, 4)
        self.assertEqual([(c[1], c[3].get("target")) for c in live.calls if c[2] == "loot"],
                         [("Owentank", "c0"), ("Owenlight", "c9"), ("Owenheal", "c1")])
        self.assertEqual([(s["who"], s["why"]) for s in lines(lp, "skip")],
                         [("Owentank", "包满：换成 Owenheal（Owentank 空格 5，可用 1 < 2，主力不拾）")])
        self.assertEqual(lp.run_done(n)["how"], "done")


class FakeWalker:
    """The long move's walker as loot+ sees it: not moving; recent_loots by the ages given (seconds ago)."""
    phase = "idle"

    def __init__(self, ages):
        self.ages = dict(ages)

    def recent_loots(self, within_s=10.0):
        return {k: a for k, a in self.ages.items() if a <= within_s}


class AgingWalker:
    """The same by the world's clock: seen {corpse id: the world time of the walker's loot}; a loot not sent yet is
    not in it."""
    phase = "idle"

    def __init__(self, w, seen):
        self.w, self.seen = w, dict(seen)

    def recent_loots(self, within_s=10.0):
        return {k: round(self.w.t - t, 2) for k, t in self.seen.items() if 0 <= self.w.t - t <= within_s}


class Supervisor37f4(unittest.TestCase):
    """Supervisor msg_37f4bd51eda8: a loot answer "nothing to loot" (or "already looted") ends the corpse for the one
    who answered, no error (item 1, as review-lootplus-1b-postapproval item 1 left it: the others who still see can
    and have a need go on); the corpses the long move's walker looted within 10 s are left out of the plan and of the
    automatic run's start (item 2, the 1a run 1 at 13:25:23.06). Item 3 (the clearing's reads) went with the clearing
    (Supervisor msg_6391c15f140f: loot+ never destroys an item)."""

    # the loot tool's answer (logs/longmove.jsonl 2026-12-09T02:42:01, Owenfrost on Cursed Marine: ok, a note only)
    NOTHING = {"gold": 0, "items": [], "remaining": [], "all_stored": True, "note": "nothing to loot"}

    # --- item 1 (review-lootplus-1b-postapproval item 1: the answer ends the corpse for the one who answered)
    def test_the_first_looter_s_nothing_to_loot_is_an_empty_reply(self):
        """Item 1: Owenlight's loot answers "nothing to loot" (the tool's reply with that note, an error "already
        looted", a bare text): an empty reply, no error, no other first looter tried. Owenblade still sees its can:
        with his needs known to be empty, or not known, he is not sent (Supervisor msg_adabd22f49ee: can alone sends
        nobody; a switch would send him); with an open collect objective, this kind of mob not learnt yet, he goes
        for his own share as after any loot (5.2, the learning period). run_done names c1 looted, it is in the done
        set."""
        fin = [obj(1, 2000, 1, 5, "Murloc Fin")]
        for ans in (self.NOTHING, GameError("loot: ERR corpse already looted"), "nothing to loot"):
            for known, calls in (("empty", [("Owenlight", "loot")]), ("unknown", [("Owenlight", "loot")]),
                                 ("open", [("Owenlight", "loot"), ("Owenblade", "loot")])):
                k = (ans, known)
                w, live, lp = make()
                if known != "unknown":
                    party_items(w, Owenblade={"quests": fin if known == "open" else []})
                w.corpse("c1", (2, 1, 0), can=("Owenlight", "Owenblade"), after=("Owenblade",))
                w.replies[("Owenlight", "loot")] = [ans]
                warm(w, lp)
                n = started(w, lp)
                step(w, lp, 4)
                self.assertEqual([c[1:3] for c in live.calls], calls, k)
                self.assertEqual([(x["who"], x["ok"], x.get("nothing"), x.get("as_error"))
                                  for x in lines(lp, "corpse")][:1],
                                 [("Owenlight", True, True, True if isinstance(ans, Exception) else None)], k)
                self.assertEqual((lines(lp, "error"), lp.errors, lp.auto_off), ([], 0, None), k)
                self.assertEqual((lp.run_done(n)["how"], lp.run_done(n)["looted"]), ("done", ["c1"]), k)
                self.assertIn("c1", lp.done_ids, k)

    def test_ffa_the_first_looter_s_nothing_to_loot_leaves_owenheal_his_quest_item(self):
        """Item 1, the review's probe P1: a free for all, all five see c1's can (1a's usual case); only Owenheal is on
        the quest for Murloc Fin (2000), which 1.12 shows only to him. The first looter (nearest of the tank side:
        Owenlight) answers "nothing to loot"; after that only Owenheal sees can: he walks there and loots Murloc Fin
        (Q1 1→2/5). No error, no other first looter."""
        fin = {"id": 2000, "name": "Murloc Fin", "count": 1}
        w, live, lp = make()
        party_items(w, Owenheal={"quests": [obj(1, 2000, 1, 5, "Murloc Fin")]})
        w.corpse("c1", (2, 1, 0), after=("Owenheal",), loot={"Owenlight": self.NOTHING, "Owenheal": loot(fin)})
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual([(t["who"], t["rule"]) for t in lines(lp, "start")[0]["tasks"]], [("Owenlight", "near_free")])
        step(w, lp, 8)
        self.assertEqual([c[1:3] for c in live.calls if c[2] in ("loot", "move_to")],
                         [("Owenlight", "loot"), ("Owenheal", "move_to"), ("Owenheal", "loot")])
        self.assertEqual([(x["who"], x.get("nothing")) for x in lines(lp, "corpse")],
                         [("Owenlight", True), ("Owenheal", None)])
        self.assertIn("Owenheal 拾 Bluegill Forager (L20)：Murloc Fin（Q1 1→2/5）", lp.run_done(n)["summary"])
        self.assertEqual((lines(lp, "error"), lp.errors, lp.run_done(n)["how"]), ([], 0, "done"))

    def test_a_later_looter_s_nothing_to_loot_ends_only_his_share(self):
        """Item 1 for a later looter: Owenblade loots c1 first; Owenheal and Owenfrost still see its can (their own
        share), Owenheal's loot answers "nothing to loot": that ends his share only (not sent again), Owenfrost still
        loots his in the same tick; no error."""
        w, live, lp = make()
        fin = [obj(1, 2000, 1, 5, "Murloc Fin")]               # the learning period (msg_adabd22f49ee)
        party_items(w, Owenheal={"quests": fin}, Owenfrost={"quests": fin})
        w.corpse("c1", (-2, 1, 0), can=("Owenblade", "Owenheal", "Owenfrost"), after=("Owenheal", "Owenfrost"))
        w.replies[("Owenheal", "loot")] = [self.NOTHING]
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 6)
        self.assertEqual([c[1:3] for c in live.calls],
                         [("Owenblade", "loot"), ("Owenheal", "loot"), ("Owenfrost", "loot")])
        self.assertEqual([(x["who"], x.get("nothing")) for x in lines(lp, "corpse")],
                         [("Owenblade", None), ("Owenheal", True), ("Owenfrost", None)])
        self.assertEqual((lines(lp, "error"), lp.errors), ([], 0))
        self.assertEqual((lp.run_done(n)["how"], lp.run_done(n)["looted"]), ("done", ["c1"]))

    def test_a_reply_with_money_an_item_or_a_leftover_is_no_nothing_whatever_its_note(self):
        """Item 1's bound (the review's mutants Y2, Y3): a reply with the note "nothing to loot" that has money, an
        item or a leftover is a loot as any other: the corpse line has them and no nothing."""
        eye = {"id": 730, "name": "Murloc Eye", "count": 2}
        logged = dict(eye, quality=1, **{"class": "trade_goods"})     # the item cache's (msg_beb3531da368)
        for reply, want in ((dict(loot(gold=37), note="nothing to loot"), {"gold": 37}),
                            (dict(loot(eye), note="nothing to loot"), {"items": [logged]}),
                            (dict(loot(remaining=[dict(eye, reason="bags_full")]), note="nothing to loot"),
                             {"remaining": [dict(eye, reason="bags_full")]})):
            w, live, lp = make()
            w.corpse("c1", (2, 1, 0), can=("Owenlight",), loot={"Owenlight": reply})
            warm(w, lp)
            started(w, lp)
            step(w, lp, 3)
            x = lines(lp, "corpse")[0]
            self.assertEqual((x["who"], x["ok"], x.get("nothing")), ("Owenlight", True, None), reply)
            self.assertEqual({k: x.get(k) for k in want}, want, reply)

    def test_an_empty_reply_without_such_a_note_is_as_before(self):
        """Item 1's bound: a reply with nothing in it and no such note is a loot as before (Owenblade, who still
        sees can, takes his own share); a refusal that says nothing of the kind changes the first looter."""
        w, live, lp = make()
        party_items(w, Owenblade={"quests": [obj(1, 2000, 1, 5, "Murloc Fin")]})   # the learning period
        w.corpse("c1", (2, 1, 0), can=("Owenlight", "Owenblade"), after=("Owenblade",))
        warm(w, lp)
        started(w, lp)
        step(w, lp, 4)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "loot"), ("Owenblade", "loot")])
        w, live, lp = make()
        w.corpse("c1", (2, 1, 0), can=("Owenlight", "Owenblade"))
        w.replies[("Owenlight", "loot")] = [GameError("loot: it is locked")]
        warm(w, lp)
        started(w, lp)
        step(w, lp, 4)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "loot"), ("Owenblade", "loot")])

    def test_such_answers_never_turn_loot_plus_off(self):
        """Item 1: three runs in a row whose first looter's loot answers "nothing to loot" as an error: each corpse
        line ok true with nothing, no failed loot line and no other first looter (e2f1d02 wrote ok false and switched
        to Owenblade, who sees can too), no error line, the error count stays 0 after each run, loot+ is not turned
        off (auto_off: three failing ticks in a row) and takes the next run."""
        w, live, lp = make({"auto": False})
        party_items(w)                                   # everyone's needs known: none (no later looter goes)
        warm(w, lp)
        for i in range(3):
            w.corpse(f"c{i}", (2, 1, 0), can=("Owenlight", "Owenblade"))
            w.replies[("Owenlight", "loot")] = [GameError("loot: nothing to loot")]
            n = started(w, lp)
            step(w, lp, 3)
            self.assertEqual(lp.run_done(n)["how"], "done", i)
            self.assertEqual([(x["who"], x["ok"], x.get("nothing"))
                              for x in lines(lp, "corpse") if x["id"] == f"c{i}"], [("Owenlight", True, True)], i)
            self.assertEqual((lp.errors, lp.auto_off), (0, None), i)
        self.assertEqual((lp.errors, lp.auto_off, lines(lp, "error"), lines(lp, "auto_off")), (0, None, [], []))
        self.assertEqual([c[1:3] for c in live.calls if c[2] == "loot"], [("Owenlight", "loot")] * 3)
        w.corpse("c9", (2, 1, 0), can=("Owenlight",))
        self.assertTrue(lp.start_run("api", by="舵手")["accepted"])

    # --- item 2
    def test_1a_run_1_leaves_out_the_corpse_the_walker_had_just_looted(self):
        """Item 2, the 1a repro (mode dryrun): the walker looted Young Stranglethorn Tiger 17379390973454065426 at
        13:25:22.23 (Owentank, bags full, three items left); loot+'s dry run 1 at 13:25:23.06, 0.83 s later, planned
        it again. Now it is left out (no task, no corpse line; the start line's longmove_looted names it), at 9.9 s
        too; 10.5 s after the walker's loot it is planned as before. With c2 beside it the dry run after the fight
        plans c2; alone, no dry run starts while it is left out (review-lootplus-1b-postapproval item 2: the fight's
        one run is not spent on an empty plan)."""
        cid = "17379390973454065426"
        for age, planned in ((0.83, False), (9.9, False), (10.5, True)):
            for other in (True, False):
                k = (age, other)
                w, live, lp = make({"mode": "dryrun", "auto": False})
                lp.walker = FakeWalker({cid: age, "17379390000000000001": 1.0})   # the second: not in the record
                w.corpse(cid, (0.5, 0.2, 0), owner="Owentank", entry=681, name="Young Stranglethorn Tiger")
                if other:
                    w.corpse("c2", (3, 3, 0), owner="Owentank")
                warm(w, lp)
                calm(w, lp, 7)
                step(w, lp, 3)
                want = ([cid] if planned else []) + (["c2"] if other else [])
                if not want:
                    self.assertEqual((lines(lp, "start"), lines(lp, "corpse"), live.calls), ([], [], []), k)
                    continue
                start = lines(lp, "start")[0]
                self.assertEqual([t["corpse"] for t in start["tasks"]], want, k)
                self.assertEqual(start.get("longmove_looted"), None if planned else [cid], k)
                self.assertEqual([x["id"] for x in lines(lp, "corpse")], want, k)
                self.assertEqual(live.calls, [], k)

    def test_a_walker_that_fails_or_has_no_loots_leaves_the_plan_as_it_was(self):
        """Item 2: a walker without recent_loots, or one that raises: nothing is left out."""
        class Raises(FakeWalker):
            def recent_loots(self, within_s=10.0):
                raise RuntimeError("walker trouble")
        for walker in (None, Raises({}), mock.Mock()):
            w, live, lp = make({"auto": False})
            lp.walker = walker
            w.corpse("c1", (2, 1, 0), can=("Owenlight",))
            warm(w, lp)
            started(w, lp)
            self.assertEqual([t["corpse"] for t in lines(lp, "start")[0]["tasks"]], ["c1"], walker)

    def test_the_automatic_run_waits_out_the_walker_s_10_s(self):
        """Item 2 for the automatic run (review-lootplus-1b-postapproval item 2, the review's probe P5): auto on; the
        walker looted c1 4 s into the calm (Owentank's bags full: Owenlight still sees its can). While that loot is
        10 s old or less no automatic run starts (the fight's one run is not spent on an empty plan); after that the
        automatic run plans c1 and Owenlight loots it."""
        w, live, lp = make()
        warm(w, lp)
        w.corpse("c1", (2, 1, 0), can=("Owenlight",))
        w.combat.add("Owentank")
        step(w, lp)
        w.combat.discard("Owentank")
        lp.walker = AgingWalker(w, {"c1": w.t + 4.0})
        step(w, lp, 14)                                  # calm_s (5 s) is over at +6: the walker's loot 2 s old
        self.assertEqual((lines(lp, "start"), live.calls), ([], []))
        step(w, lp, 4)
        self.assertEqual([(x["why"], [t["corpse"] for t in x["tasks"]], x.get("longmove_looted"))
                          for x in lines(lp, "start")], [("auto", ["c1"], None)])
        step(w, lp, 3)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "loot")])
        self.assertEqual(lp.run_done(1)["how"], "done")


class FixRound1b(unittest.TestCase):
    """review-lootplus-1b-fixround-20261209 low 3 (Supervisor msg_d99ac460c2b6): the tests that kill the review's
    surviving mutants Z9 and Z13 (Z5, busy counted per member and tool, went with the clearing's reads: Supervisor
    msg_6391c15f140f). Its low 1 (a dry clearing for a single drop already taken) went with the clearing too."""

    NOTHING = Supervisor37f4.NOTHING

    def test_can_that_never_goes_away_is_looted_once_by_each(self):
        """Low 3, the review's mutant Z9 (a later looter's "nothing to loot" reopening the later looters): a server
        that keeps showing everyone's can after every loot (World.can_stays), every loot answers "nothing to loot",
        everyone with an open collect objective (the learning period, Supervisor msg_adabd22f49ee): each of the five
        loots c1 once (the later looters only ever get fewer), the run ends
        done in seconds (its stop line: done), far from its 60 s timeout; no error."""
        w, live, lp = make({"auto": False})
        party_items(w, **{k: {"quests": [obj(1, 2000, 1, 5, "Murloc Fin")]} for k in MEMBERS})   # learning
        w.can_stays = True
        w.corpse("c1", (2, 1, 0), loot={k: self.NOTHING for k in MEMBERS})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 10)
        self.assertEqual(sorted(c[1] for c in live.calls if c[2] == "loot"), sorted(MEMBERS))
        self.assertIsNone(lp.run)
        self.assertEqual((lp.run_done(n)["how"], lp.run_done(n)["looted"]), ("done", ["c1"]))
        self.assertEqual((lines(lp, "error"), lp.errors, [x.get("how") for x in lines(lp, "stop")]), ([], 0, ["done"]))

    def test_corpses_from_the_sightings_end_at_the_first_looter_s_nothing(self):
        """Low 3, the review's mutant Z13: corpses from the sightings cache (an old collector: no corpse_view, so no
        record ever shows a later looter's view) and the first looter's loot answers "nothing to loot": no later
        looter is waited for, the run ends done at once (not hung to its 60 s timeout)."""
        w, live, lp = make({"auto": False})
        w.corpse_view = {k: None for k in MEMBERS}
        w.sightings = [{"id": "c9", "entry": 100, "pos": [2, 1, 0], "map": 0, "viewer": "Owenlight", "age_s": 1.0,
                        "state": {"name": "Wolf", "can": ["loot"], "looted": False}}]
        w.corpse("c9", (2, 1, 0), can=("Owenlight",), loot={"Owenlight": self.NOTHING})
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual(lines(lp, "start")[0]["corpses_from"], "sightings")
        step(w, lp, 3)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "loot")])
        self.assertIsNone(lp.run)
        self.assertEqual((lp.run_done(n)["how"], lp.run_done(n)["looted"]), ("done", ["c9"]))


class NeverDestroy(unittest.TestCase):
    """Supervisor msg_6391c15f140f (the user's decision; ontology rule wow:team:owen-five:rule:loot-never-destroy:v1):
    loot+ never destroys an item, in any mode. No source of lootplus/ or of the long move's loot+ host names the tool
    except the one refusal; the layer every send of loot+ goes through (runner.NeverDestroy, Looter.live) refuses it
    before anything reaches the game, whichever way it is sent."""

    TOOL = "destroy_item"

    def test_no_source_sends_it(self):
        """lootplus/*.py and longmove/*.py (tests aside): the tool's name only in runner.FORBIDDEN_TOOLS; and no clearing
        call (clear_plan, destroy_args, a dry clearing) left anywhere."""
        root = Path(__file__).resolve().parents[2]
        hits = []
        for d in ("lootplus", "longmove"):
            for f in sorted((root / d).glob("*.py")):
                for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                    if self.TOOL in line or any(k in line for k in ("clear_plan", "destroy_args", "_clear_dry",
                                                                    "_clear_step", "dry_counted")):
                        hits.append((f"{d}/{f.name}", i, line.strip()))
        self.assertEqual([(f, line) for f, _, line in hits],
                         [("lootplus/runner.py", 'FORBIDDEN_TOOLS = frozenset({"destroy_item"})')])
        self.assertEqual(runner.FORBIDDEN_TOOLS, frozenset({self.TOOL}))

    def test_the_send_layer_refuses_it(self):
        """call_once (via _call), call_now and call_now_once: refused with a GameError, nothing reaches the fake game,
        one error line each names the rule; move_to still goes."""
        w, live, lp = make()
        st, why = lp._call("Owenlight", self.TOOL, item=878, **{"from": "backpack", "slot": 4})
        self.assertEqual(st, "error")
        self.assertIn("loot+ never destroys an item (wow:team:owen-five:rule:loot-never-destroy:v1)", why)
        for send in (lp.live.call_now, lp.live.call_now_once, lp.live.call_once):
            with self.assertRaises(GameError):
                send("Owenlight", self.TOOL, item=878)
        self.assertEqual((live.calls, live.now_calls), ([], []))
        errs = lines(lp, "error")
        self.assertEqual([(x["who"], x["refused"]) for x in errs], [("Owenlight", self.TOOL)] * 4)
        self.assertIn("loot 永远不销毁物品（wow:team:owen-five:rule:loot-never-destroy:v1）", errs[0]["error"])
        self.assertEqual((lp.stats["refused"], lp.stats["calls"].get(self.TOOL, 0), lp.day_calls.get(self.TOOL, 0)),
                         (4, 0, 0), "a refusal is no call")
        self.assertEqual(lp._call("Owenlight", "move_to", x=1, y=2, z=0)[0], "ok")
        self.assertEqual([c[2] for c in live.calls], ["move_to"])

    def test_full_bags_in_every_mode_send_no_destroy(self):
        """Every member full, a corpse left for bags_full, an old config asking for a live clearing (parts.clear
        live, the iron rule's cap lifted in the test): no destroy, no inventory or quest_log read in off, dryrun or
        live."""
        with mock.patch.object(config, "IRREVERSIBLE_CAP", "live"):
            for mode in ("off", "dryrun", "live"):
                w, live, lp = make({"mode": mode, "auto": mode != "off",
                                    "parts": {"loot": "live", "clear": "live", "gear": "live"}})
                party_items(w, Owentank={"inventory": [{"id": 878, "name": "Fist-sized Spinneret", "count": 3,
                                                        "quality": 0, "container": "backpack", "slot": 4}]})
                for k in MEMBERS:
                    w.bags[k]["free"] = 6 if k == "Owentank" else 0       # 6: usable 2 (msg_33068adefa11)
                w.corpse("c1", (1, 1, 0), can=("Owentank", "Owenheal"),
                         loot={"Owentank": loot(remaining=[{"id": 2589, "name": "Linen Cloth", "reason": "bags_full"}])})
                w.corpse("c2", (2, 1, 0), can=("Owenheal",))
                warm(w, lp)
                calm(w, lp, 8)                               # an automatic run (live) or the 1a dry run
                step(w, lp, 6)
                if mode == "live":
                    self.assertIn(("Owentank", "loot"), [c[1:3] for c in live.calls])
                self.assertEqual([c for c in live.calls + live.now_calls
                                  if c[2] in (self.TOOL, "inventory", "quest_log")], [], mode)
                self.assertEqual(lines(lp, "destroy"), [], mode)


class NeverDestroyFollowup(unittest.TestCase):
    """review-lootplus-1b-neverdestroy-20261210 (APPROVED, 4 low; Supervisor msg_6391c15f140f, msg_9dfc03ceb94a; rule
    wow:team:owen-five:rule:loot-never-destroy:v1). Low 1: the send layer fails closed. Low 2: the need-a-vendor hint
    is taken back when loot+ goes off or auto off. Low 3: a quest item bags_full left goes to one who needs it; a
    share of what was left that finds no room is passed on. Low 4: the review's surviving mutants X1-X6, X12."""

    TOOL = "destroy_item"
    EAR = {"ok": True, "id": 4875, "name": "Ear-ish quest item", "class": "quest", "bind": "quest", "quality": 1,
           "sell": 0, "stackable": 20}
    EAR_LEFT = {"id": 4875, "name": "Ear-ish quest item", "reason": "bags_full"}
    LINEN = {"id": 2589, "name": "Linen Cloth", "reason": "bags_full"}
    FIN = [obj(1, 2000, 1, 5, "Murloc Fin")]

    class Stub:
        """A Live with every way to the game longmove/live.Live has: each send is noted, none is made."""

        def __init__(self):
            self.sent = []
            self.sent_t = {"Owenlight": 1.0}
            self.clients = {"Owenlight": "session"}
            self.members = {"Owenlight": "wow_owenlight"}
            self.client_factory = lambda server: self.sent.append(("client_factory", server, None))

        def _note(self, how, m, tool):
            self.sent.append((how, m, tool))
            return {"ok": True}

        def call(self, member, tool, **a):
            return self._note("call", member, tool)

        def call_patient(self, member, tool, on_busy=None, cancelled=None, **a):
            return self._note("call_patient", member, tool)

        def _send(self, member, tool, args, patient, on_busy, cancelled=None, unpaced=False):
            return self._note("_send", member, tool)

        def call_once(self, member, tool, **a):
            return self._note("call_once", member, tool)

        def call_now(self, member, tool, **a):
            return self._note("call_now", member, tool)

        def call_now_once(self, member, tool, limit_s=None, **a):
            return self._note("call_now_once", member, tool)

        def plan(self, req):
            return self._note("plan", None, None)

        def notify(self, to, subject, body, reply_to=None):
            return self._note("notify", to, None)

        def flight_masters(self, member):
            return self._note("flight_masters", member, None)

        def record(self):
            return {"ts": 1.0}

        def view(self):
            return {"main": "Owentank"}

        def pace_wait(self, member):
            return 0.0

        def mono(self):
            return 5.0

        def _get(self, path, **q):
            self.sent.append(("_get", path, None))
            return {"items": []}

    # ---------------------------------------------------------------- low 1
    def test_every_other_way_to_the_game_is_closed(self):
        """Low 1, the review's probe D: call_patient and _send with the tool reach nothing (AttributeError: the names
        are closed whatever the tool); so are call, clients, client_factory, members, plan, notify, flight_masters and
        the wrapped Live itself. Through a Looter too (its Live given those paths): nothing sent, no error line."""
        s = self.Stub()
        told = []
        nd = runner.NeverDestroy(s, lambda m, t: told.append((m, t)))
        with self.assertRaises(AttributeError):
            nd.call_patient("Owenlight", self.TOOL, item=878)
        with self.assertRaises(AttributeError):
            nd._send("Owenlight", self.TOOL, {"item": 878}, False, None)
        closed = ("call", "call_patient", "_send", "clients", "client_factory", "members", "plan", "notify",
                  "flight_masters", "_live", "live")
        for name in closed:
            self.assertFalse(hasattr(nd, name), name)
        self.assertEqual((s.sent, told), ([], []))
        w, live, lp = make()
        live.call = lambda m, tool, **a: live.calls.append(("call", m, tool))
        live.call_patient = lambda m, tool, **a: live.calls.append(("call_patient", m, tool))
        live._send = lambda m, tool, args, *r, **k: live.calls.append(("_send", m, tool))
        live.clients, live.client_factory = {"Owenlight": object()}, (lambda server: None)
        for name in closed:
            with self.assertRaises(AttributeError, msg=name):
                getattr(lp.live, name)
        self.assertEqual((live.calls, live.now_calls, lines(lp, "error")), ([], [], []))

    def test_the_tool_is_looked_at_however_it_is_passed(self):
        """Low 1: call_once, call_now and call_now_once refuse it by position or as tool= (the member as member= too),
        in capitals, with blanks, behind a server's prefix; a send whose tool cannot be told (none, not a string) is
        refused as well. Each: GameError refused, on_refuse told, nothing sent. move_to and loot go, either way."""
        s = self.Stub()
        told = []
        nd = runner.NeverDestroy(s, lambda m, t: told.append((m, t)))
        sends = [lambda: nd.call_once("Owenlight", self.TOOL, item=878),
                 lambda: nd.call_once("Owenlight", tool=self.TOOL, item=878),
                 lambda: nd.call_once(member="Owenlight", tool=self.TOOL, item=878),
                 lambda: nd.call_now("Owenlight", " " + self.TOOL.upper() + " ", item=878),
                 lambda: nd.call_now_once("Owenlight", "wow_owenlight::" + self.TOOL, limit_s=1.0),
                 lambda: nd.call_once("Owenlight", "mcp__wow__" + self.TOOL),
                 lambda: nd.call_once("Owenlight"),
                 lambda: nd.call_once("Owenlight", None),
                 lambda: nd.call_now("Owenlight", self.TOOL.encode())]
        for i, send in enumerate(sends):
            with self.assertRaises(GameError, msg=i) as cm:
                send()
            self.assertTrue(cm.exception.refused, i)
        self.assertEqual(s.sent, [])
        self.assertEqual([m for m, _ in told], ["Owenlight"] * len(sends))
        nd.call_once("Owenlight", "move_to", x=1, y=2)
        nd.call_now(member="Owenlight", tool="move_to", x=1, y=2)
        nd.call_now_once("Owenlight", tool="loot", target="c1", limit_s=1.0)
        self.assertEqual(s.sent, [("call_once", "Owenlight", "move_to"), ("call_now", "Owenlight", "move_to"),
                                  ("call_now_once", "Owenlight", "loot")])

    def test_the_reads_loot_plus_uses_pass_and_only_those(self):
        """Low 1: record, view, pace_wait, mono and sent_t pass; _get only for the sightings (runner._sightings), any
        other path is closed."""
        s = self.Stub()
        nd = runner.NeverDestroy(s)
        self.assertEqual((nd.record(), nd.view(), nd.pace_wait("Owenlight"), nd.mono(), nd.sent_t),
                         ({"ts": 1.0}, {"main": "Owentank"}, 0.0, 5.0, {"Owenlight": 1.0}))
        self.assertEqual(nd._get("/api/sightings", category="corpse"), {"items": []})
        with self.assertRaises(AttributeError):
            nd._get("/api/party")
        self.assertEqual(s.sent, [("_get", "/api/sightings", None)])

    # ---------------------------------------------------------------- low 2
    def test_off_and_auto_off_take_the_hint_back(self):
        """Low 2, the review's probe C: the hint stands; loot+ turned off: the state has no hint at once (status off),
        one end line (why off); Owenheal sells meanwhile: no second line (off reads nothing). Back to live, everyone
        short again: the next loot given up for room says it again. Then three failing ticks (auto off): taken back in
        the tick that turns it off (why auto_off), the state never shows it."""
        w, live, lp = make({"auto": False})
        for k in MEMBERS:
            w.bags[k]["free"] = 0
        w.corpse("c1", (2, 1, 0))
        warm(w, lp)
        started(w, lp)
        step(w, lp, 2)
        self.assertIsNotNone(lp.state()["need_vendor"])
        set_cfg(w, lp, mode="off")
        step(w, lp)
        st = lp.state()
        self.assertEqual((st["status"], st["need_vendor"]), ("off", None))
        end = lines(lp, "need_vendor")[-1]
        self.assertEqual((end["end"], end["why"], end["need"], end["text"]),
                         (True, "off", 2, "需要卖店的提示撤掉：loot+ 关了（off），不再看背包"))
        w.bags["Owenheal"]["free"] = 8
        step(w, lp, 3)
        self.assertEqual(len(lines(lp, "need_vendor")), 2, "off: nothing read, no second end line")
        w.bags["Owenheal"]["free"] = 0
        set_cfg(w, lp, mode="live")
        w.corpse("c2", (1, 2, 0))
        warm(w, lp)
        started(w, lp)
        step(w, lp, 2)
        self.assertEqual([x.get("end") for x in lines(lp, "need_vendor")], [None, True, None])
        self.assertIsNotNone(lp.state()["need_vendor"])
        with mock.patch.object(lp, "_tick", side_effect=RuntimeError("boom")):
            step(w, lp, 3)
        st = lp.state()
        self.assertEqual((st["status"], bool(st["auto_off"]), st["need_vendor"]), ("off", True, None))
        end = lines(lp, "need_vendor")[-1]
        self.assertEqual((end["end"], end["why"], end["text"]),
                         (True, "auto_off", "需要卖店的提示撤掉：loot+ 自动变 off，不再看背包"))
        self.assertEqual(len(lines(lp, "need_vendor")), 4)

    # ---------------------------------------------------------------- low 3
    def _quest_world(self, heal_free, frost_free=8, can_stays=False, stack=False):
        """The review's probe A: Owentank's loot leaves a quest item (bags_full) only Owenheal (2 / 15) and Owenfrost
        (10 / 15) need; Owenblade (13 free) needs a Murloc Fin only. Who still sees can after the first loot: Owenheal
        and Owenblade."""
        w, live, lp = make()
        lp.items[4875] = dict(self.EAR)
        ear = {"Owenheal": [obj(1387, 4875, 2, 15, "Ear-ish quest item")],
               "Owenfrost": [obj(1387, 4875, 10, 15, "Ear-ish quest item")]}
        by = {k: {"quests": ear.get(k, self.FIN)} for k in MEMBERS}
        if stack:
            by["Owenheal"]["inventory"] = [{"id": 4875, "name": "Ear-ish quest item", "count": 2, "quality": 1,
                                            "container": "backpack", "slot": 3}]
        party_items(w, **by)
        w.bags["Owenheal"]["free"] = heal_free
        w.bags["Owenfrost"]["free"] = frost_free
        w.bags["Owenblade"]["free"] = 13
        w.bags["Owentank"]["free"] = 18                  # usable 14, the most: the first looter (msg_33068adefa11)
        w.can_stays = can_stays
        w.corpse("c1", (0, 0.5, 0), can=MEMBERS, after=("Owenheal", "Owenblade"),
                 loot={"Owentank": loot(remaining=[self.EAR_LEFT])})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 10)
        return w, live, lp, n

    def test_a_quest_item_bags_full_left_goes_to_one_who_needs_it(self):
        """Low 3, the review's probe A: the quest item goes to Owenheal, who needs it (the lowest have / need of the
        two who do, though Owenfrost has more room), not to Owenblade (the most room, no need of it); Owenblade loots
        his own share after. Owenheal without room: to Owenfrost, who needs it too; Owenheal's own share is skipped.
        Neither has room: as the design's 5.3, the one with the most room (Owenblade, "别人接了任务也能捡").
        Owenheal without a slot but with a stack of it not full: he goes. A server that keeps everyone's can: each
        loots c1 once (the one it went to is not judged again as a later looter)."""
        heal_skip = [("Owenheal", "包满：跳过他这份（loot 不销毁物品）")]
        for heal, frost, stack, want, skips in (
                (3, 8, False, ["Owentank", "Owenheal", "Owenblade"], []),
                (0, 8, False, ["Owentank", "Owenfrost", "Owenblade"], heal_skip),
                (0, 0, False, ["Owentank", "Owenblade"], heal_skip),
                (0, 8, True, ["Owentank", "Owenheal", "Owenblade"], [])):
            w, live, lp, n = self._quest_world(heal, frost, stack=stack)
            case = (heal, frost, stack)
            self.assertEqual([c[1] for c in live.calls if c[2] == "loot"], want, case)
            self.assertEqual([(s.get("who"), s["why"]) for s in lines(lp, "skip")], skips, case)
            self.assertEqual((lp.run_done(n)["how"], lines(lp, "need_vendor")), ("done", []), case)
        w, live, lp, n = self._quest_world(3, can_stays=True)
        loots = [c[1] for c in live.calls if c[2] == "loot"]
        self.assertEqual((loots[:2], sorted(loots)), (["Owentank", "Owenheal"], sorted(MEMBERS)))

    def test_a_share_of_what_was_left_without_room_is_passed_on(self):
        """Low 3: Owentank's Linen Cloth (bags_full) goes to Owenblade (most room), who first loots c2; his next bag
        read is full: on his way to c1 it is passed on once more by the same rule ("包满：剩下的东西换成 Owenlight"):
        not to Owenheal (done with c1: he looted it as the later looter for the first looter's remaining), so to
        Owenlight. Owenlight full too: it stays (LEFT_NOBODY_WHY), Owenheal's room means no need_vendor."""
        for case in ("next", "nobody"):
            w, live, lp = make()
            party_items(w)                                  # everyone's needs known: none
            w.bags["Owenblade"]["free"] = 13
            w.bags["Owenheal"]["free"] = 12
            w.bags["Owentank"]["free"] = 18                 # usable 14, the most: c1's first looter (msg_33068adefa11)
            if case == "nobody":
                w.bags["Owenlight"]["free"] = 0
            w.corpse("c1", (0, 1, 0), can=("Owentank", "Owenblade", "Owenheal", "Owenlight"),
                     after=("Owenblade", "Owenheal", "Owenlight"), loot={"Owentank": loot(remaining=[self.LINEN])})
            w.corpse("c2", (14, 2, 0), can=("Owenblade",))
            warm(w, lp)
            n = started(w, lp)
            self.assertEqual([(t["corpse"], t["who"]) for t in lines(lp, "start")[0]["tasks"]],
                             [("c1", "Owentank"), ("c2", "Owenblade")], case)
            step(w, lp)
            w.bags["Owenblade"]["free"] = 0
            step(w, lp, 8)
            on = {cid: [c[1] for c in live.calls if c[2] == "loot" and c[3]["target"] == cid] for cid in ("c1", "c2")}
            want = ["Owentank", "Owenheal"] + (["Owenlight"] if case == "next" else [])
            self.assertEqual(on, {"c1": want, "c2": ["Owenblade"]}, case)
            why = "包满：剩下的东西换成 Owenlight" if case == "next" else runner.Looter.LEFT_NOBODY_WHY
            self.assertEqual([s["why"] for s in lines(lp, "skip") if s.get("who") == "Owenblade"], [why], case)
            self.assertEqual(lines(lp, "need_vendor"), [], case)
            self.assertEqual(lp.run_done(n)["how"], "done", case)

    def test_a_later_looter_s_rest_without_room_is_passed_on_too(self):
        """Low 3, plan.after_looters' rest (the first looter's remaining, here a unique Linen Cloth, to the later
        looter whose needs are known empty with the most room: Owenheal, 12): a record with a full look freezes his
        start; his next bag read is full: passed on by the same rule to Owenlight ("包满：剩下的东西换成 Owenlight"),
        not skipped as his own share."""
        w, live, lp = make()
        party_items(w)
        w.bags["Owenheal"]["free"] = 12
        w.bags["Owentank"]["free"] = 17                     # usable 13, the most: the first looter (msg_33068adefa11)
        w.corpse("c1", (0, 1, 0), can=("Owentank", "Owenheal", "Owenlight"), after=("Owenheal", "Owenlight"),
                 loot={"Owentank": loot(remaining=[dict(self.LINEN, reason="unique")])})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp)
        self.assertEqual([c[1] for c in live.calls if c[2] == "loot"], ["Owentank"])
        w.look_full["Owentank"] = True
        step(w, lp)
        self.assertEqual([t["rule"] for t in lp.run["queues"].get("Owenheal", [])], ["rest"])
        w.look_full["Owentank"] = False
        w.bags["Owenheal"]["free"] = 0
        step(w, lp, 4)
        self.assertEqual([c[1] for c in live.calls if c[2] == "loot"], ["Owentank", "Owenlight"])
        self.assertEqual([s["why"] for s in lines(lp, "skip") if s.get("who") == "Owenheal"],
                         ["包满：剩下的东西换成 Owenlight"])
        self.assertEqual(lp.run_done(n)["how"], "done")

    # ---------------------------------------------------------------- low 4: X1-X6, X12
    def test_one_member_unread_no_hint_else_the_room_skip_says_it(self):
        """X1 (Supervisor msg_9dfc03ceb94a: one whose free slots are not read may have room: no hint) and X5 (_room's
        skip asks): Owentank's loot takes five new items of his 6 free (6: usable 2, a first looter's min_free;
        Supervisor msg_33068adefa11): 1 left, one of the 4 he keeps, so usable 0. Owenlight's own share is skipped
        for room, the other three
        are full. Owenheal's bag read 900 s old: no need_vendor line, no hint. All read: one line (need 1, everyone
        0, Owentank 1 with 0 usable), the summary ends with it."""
        for case in ("unread", "read"):
            w, live, lp = make()
            party_items(w, Owenlight={"quests": self.FIN})
            for k in MEMBERS:
                w.bags[k]["free"] = 0
            w.bags["Owentank"]["free"] = 6
            if case == "unread":
                w.bags["Owenheal"]["age_s"] = 900
            got = MAIN_LAST
            w.corpse("c1", (1, 1, 0), can=("Owentank", "Owenlight"), after=("Owenlight",),
                     loot={"Owentank": loot(*got)})
            warm(w, lp)
            n = started(w, lp)
            step(w, lp, 6)
            self.assertEqual([s["why"] for s in lines(lp, "skip") if s.get("who") == "Owenlight"],
                             ["包满：跳过他这份（loot 不销毁物品）"], case)
            if case == "unread":
                self.assertEqual((lines(lp, "need_vendor"), lp.state()["need_vendor"]), ([], None))
                continue
            nv = lines(lp, "need_vendor")
            self.assertEqual([(x["need"], x["free"], x.get("usable")) for x in nv],
                             [(1, dict({k: 0 for k in MEMBERS}, Owentank=1), {"Owentank": 0})])
            self.assertEqual(nv[0]["text"], "需要卖店：五个人的空格都不够这次拾取（要 1 格；Owentank 1（可用 0）、Owenlight 0、"
                                            "Owenheal 0、Owenfrost 0、Owenblade 0）")
            self.assertTrue(lp.run_done(n)["summary"].endswith("；" + nv[0]["text"]), lp.run_done(n)["summary"])
            step(w, lp, 2)
            self.assertEqual((len(lines(lp, "need_vendor")), lp.state()["need_vendor"]["text"]), (1, nv[0]["text"]),
                             "his 1 free slot is a kept one: the hint stands (_vendor_end by his usable 0)")
            w.bags["Owentank"]["free"] = 6                  # he sold: usable 2 (a fresh bag read)
            w.bag_read["Owentank"] = w.t
            step(w, lp)
            end = lines(lp, "need_vendor")[-1]
            self.assertEqual((end.get("end"), end["text"], end.get("usable")),
                             (True, "不再需要卖店：Owentank 6 格空（Owentank 可用 2）", {"Owentank": 2}))

    def test_exactly_enough_room_is_room(self):
        """X2 / X3: Owenlight has exactly the 2 a first looter needs (he does not see the corpse's can): the corpse is
        given up, no hint. He has 1: the hint (need 2); Owenheal's next read has exactly 2: it ends ("不再需要卖店：
        Owenheal 2 格空")."""
        w, live, lp = make({"auto": False})
        for k in MEMBERS:
            w.bags[k]["free"] = 0
        w.bags["Owenlight"]["free"] = 2
        w.corpse("c1", (2, 1, 0), can=("Owentank",))
        warm(w, lp)
        started(w, lp)
        step(w, lp, 2)
        self.assertEqual([(s["id"], s["why"]) for s in lines(lp, "skip")], [("c1", "包满：没有空格够的人能捡")])
        self.assertEqual((lines(lp, "need_vendor"), lp.state()["need_vendor"]), ([], None))
        w.bags["Owenlight"]["free"] = 1
        w.corpse("c2", (1, 2, 0), can=("Owentank",))
        started(w, lp)
        step(w, lp, 2)
        self.assertEqual([(x["need"], x.get("end")) for x in lines(lp, "need_vendor")], [(2, None)])
        w.bags["Owenheal"]["free"] = 2
        step(w, lp)
        end = lines(lp, "need_vendor")[-1]
        self.assertEqual((end.get("end"), end["text"]), (True, "不再需要卖店：Owenheal 2 格空"))
        self.assertIsNone(lp.state()["need_vendor"])

    def test_a_first_looter_s_failed_loot_with_everyone_short_needs_a_vendor(self):
        """X4 (_pick_first, nobody with room for a new first looter, asks): Owenlight (2 free) sets off for c1, his
        next bag read is full, his loot fails: the next first looter would be Owentank (0): the corpse is given up
        (FULL_WHY), everyone short: one need_vendor line (need 2)."""
        w, live, lp = make({"auto": False})
        for k in MEMBERS:
            w.bags[k]["free"] = 0
        w.bags["Owenlight"]["free"] = 2
        w.corpse("c1", (8, 0, 0), can=("Owenlight", "Owentank"))
        w.replies[("Owenlight", "loot")] = [GameError("loot: the server refused it")]
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual([t["who"] for t in lines(lp, "start")[0]["tasks"]], ["Owenlight"])
        step(w, lp)
        w.bags["Owenlight"]["free"] = 0
        step(w, lp, 4)
        self.assertEqual([c[1:3] for c in live.calls if c[2] == "loot"], [("Owenlight", "loot")])
        self.assertEqual([(s["id"], s["why"]) for s in lines(lp, "skip")], [("c1", "包满：没有空格够的人能捡")])
        nv = lines(lp, "need_vendor")
        self.assertEqual([(x["need"], x["free"]) for x in nv], [(2, {k: 0 for k in MEMBERS})])
        self.assertTrue(lp.run_done(n)["summary"].endswith("；" + nv[0]["text"]), lp.run_done(n)["summary"])

    def test_at_the_corpse_an_owner_s_corpse_is_given_up_and_ffa_switches(self):
        """X6, the review's probe E: the first looter's bag read is full only after the plan. Free for all: Owenheal is
        switched for Owenfrost ("包满：换成 Owenfrost"), the main walks Owenfrost there and he loots. Master loot
        (Owentank) and round robin (Owenheal the loot_owner): "包满：尸体归 X", nothing sent, the main not walked."""
        pos = {"Owentank": (0, 0, 0), "Owenlight": (30, 0, 0), "Owenheal": (-3, 0, 0), "Owenfrost": (-3, 2, 0),
               "Owenblade": (25, 0, 0)}
        want = {"free_for_all": ("Owenheal", "包满：换成 Owenfrost", [("Owenfrost", "loot")]),
                "master": ("Owentank", "包满：尸体归 Owentank", []),
                "round_robin": ("Owenheal", "包满：尸体归 Owenheal", [])}
        for method, (first, why, loots) in want.items():
            w, live, lp = make({"loot_method": {"continent": method, "instance": "master"}, "auto": False},
                               positions=pos)
            w.corpse("c1", (-12, 0, 0), can=("Owenheal", "Owenfrost") if method == "free_for_all" else MEMBERS,
                     owner="Owenheal" if method == "round_robin" else None)
            warm(w, lp)
            n = started(w, lp)
            self.assertEqual([t["who"] for t in lines(lp, "start")[0]["tasks"]], [first], method)
            w.bags[first]["free"] = 0
            step(w, lp, 8)
            self.assertEqual([(s.get("who"), s["why"]) for s in lines(lp, "skip")], [(first, why)], method)
            self.assertEqual([c[1:3] for c in live.calls if c[2] == "loot"], loots, method)
            if method == "free_for_all":
                self.assertIn(("Owentank", "move_to"), [c[1:3] for c in live.calls], "the main walks along")
            else:
                self.assertEqual(live.calls, [], method)
            self.assertEqual((lp.run_done(n)["how"], lines(lp, "need_vendor")), ("done", []), method)

    def test_a_later_run_that_gives_up_for_room_says_the_standing_hint(self):
        """X12: the hint raised in run 1 still stands when run 2 gives up c2 for room: no second line, and run 2's
        summary ends with it too."""
        w, live, lp = make({"auto": False})
        for k in MEMBERS:
            w.bags[k]["free"] = 0
        w.corpse("c1", (2, 1, 0))
        warm(w, lp)
        n1 = started(w, lp)
        step(w, lp, 2)
        text = lines(lp, "need_vendor")[0]["text"]
        self.assertTrue(lp.run_done(n1)["summary"].endswith("；" + text))
        w.corpse("c2", (1, 2, 0))
        step(w, lp, 3)
        n2 = started(w, lp)
        step(w, lp, 2)
        self.assertEqual(len(lines(lp, "need_vendor")), 1)
        self.assertIn("c2", [s["id"] for s in lines(lp, "skip") if s["run"] == n2])
        self.assertTrue(lp.run_done(n2)["summary"].endswith("；" + text), lp.run_done(n2)["summary"])


class PostApproval2(unittest.TestCase):
    """review-lootplus-1b-postapproval2-20261210 (APPROVED, 4 low). Low 1: _give_left's pick already going to the
    corpse takes what was left with his task, so that short of room on arrival he passes it on. Low 2: _give_left
    judges a candidate as the first and the later looters (plan._looter_reason: no living hostile within line_yd of
    his straight walk). Low 3: the tests that kill the review's surviving mutants Y1-Y7 of _give_left's bookkeeping,
    and a guard against loops (nobody loots a corpse twice in a run, every run ends by itself)."""

    EAR, EAR_LEFT = NeverDestroyFollowup.EAR, NeverDestroyFollowup.EAR_LEFT
    LINEN, FIN = NeverDestroyFollowup.LINEN, NeverDestroyFollowup.FIN

    @staticmethod
    def loots(live, cid=None):
        return [c[1] for c in live.calls if c[2] == "loot" and (cid is None or c[3]["target"] == cid)]

    @staticmethod
    def skips(lp):
        return [(s.get("who"), s["why"]) for s in lines(lp, "skip")]

    # ---------------------------------------------------------------- low 1
    def test_a_share_given_to_one_already_going_there_is_passed_on_without_room(self):
        """Low 1, the review's probe Q: Owentank loots c1 (nothing left); Owenblade loots it as a later looter and
        leaves a Linen Cloth (bags_full). _give_left gives it to Owenlight (9 free, the most), who first walks to c2.
        "queued": Owenlight is already queued on c1 for his own share (a Murloc Fin): no second task, the Linen goes
        with that task (left). "new": he needs nothing: a new task (rule rest, left). Either way his next bag read is
        full before c1: the Linen is passed on by the same rule to Owenheal (5 free; "包满：剩下的东西换成 Owenheal";
        "queued": "包满：跳过他这份，剩下的东西换成 Owenheal", his own share is skipped too and the line says so,
        review-lootplus-1b-postapproval3-20261210 1),
        not skipped as his own share ("new" pins the review's mutant Y6: what is passed on is the task's left, not the
        first looter's remaining, here empty)."""
        for case in ("queued", "new"):
            w, live, lp = make()
            party_items(w, Owenblade={"quests": self.FIN}, Owenlight={"quests": self.FIN if case == "queued" else []})
            w.bags["Owenlight"]["free"] = 9
            w.bags["Owenheal"]["free"] = 5
            w.corpse("c1", (0, 0.5, 0), can=("Owentank",), after=("Owenblade", "Owenlight", "Owenheal"),
                     loot={"Owentank": loot(), "Owenblade": loot(remaining=[self.LINEN])})
            w.corpse("c2", (22, 0, 0), can=("Owenlight",))
            warm(w, lp)
            n = started(w, lp)
            for _ in range(16):
                step(w, lp)
                if "Owenblade" in self.loots(live, "c1") and w.bags["Owenlight"]["free"] != 0:
                    mine = [t for t in lp.run["queues"].get("Owenlight", []) if t["cid"] == "c1"]
                    self.assertEqual([(t["rule"], t["left"]) for t in mine],
                                     [("learn" if case == "queued" else "rest", [2589])], case)
                    w.bags["Owenlight"]["free"] = 0
                    w.bag_read["Owenlight"] = w.t
            self.assertEqual((self.loots(live, "c1"), self.loots(live, "c2")),
                             (["Owentank", "Owenblade", "Owenheal"], ["Owenlight"]), case)
            self.assertEqual(self.skips(lp), [("Owenlight", ("包满：跳过他这份，" if case == "queued" else "包满：")
                                                + "剩下的东西换成 Owenheal")], case)
            self.assertEqual((lp.run_done(n)["how"], lines(lp, "need_vendor")), ("done", []), case)

    def test_his_own_share_with_nobody_to_pass_the_rest_on_says_both(self):
        """review-lootplus-1b-postapproval4-20261210 low 1: as the "queued" case above, but Owenheal has no room either:
        nobody takes the Linen, and the line still says his own share is skipped ("包满：跳过他这份，留在尸体上的
        东西没有空格够的人能捡")."""
        w, live, lp = make()
        party_items(w, Owenblade={"quests": self.FIN}, Owenlight={"quests": self.FIN})
        w.bags["Owenlight"]["free"] = 9
        w.bags["Owenheal"]["free"] = 0
        w.corpse("c1", (0, 0.5, 0), can=("Owentank",), after=("Owenblade", "Owenlight", "Owenheal"),
                 loot={"Owentank": loot(), "Owenblade": loot(remaining=[self.LINEN])})
        w.corpse("c2", (22, 0, 0), can=("Owenlight",))
        warm(w, lp)
        started(w, lp)
        for _ in range(16):
            step(w, lp)
            if "Owenblade" in self.loots(live, "c1") and w.bags["Owenlight"]["free"] != 0:
                w.bags["Owenlight"]["free"] = 0
                w.bag_read["Owenlight"] = w.t
        self.assertIn(("Owenlight", "包满：跳过他这份，" + lp.LEFT_NOBODY_WHY.removeprefix("包满：")), self.skips(lp))
        self.assertNotIn("Owenlight", self.loots(live, "c1"))

    def test_a_quest_item_given_to_one_already_going_there_cuts_his_drink(self):
        """Low 1: Owenheal (drinking) waits on c1 for his own share (quest false: nothing proves his quest item drops
        here). Owenblade's later loot leaves that quest item (bags_full); Owenheal needs it: it goes with his task,
        which now counts as a quest item, so after drink_wait_s he goes and loots c1 (no "在喝水" skip)."""
        w, live, lp = make()
        lp.items[4875] = dict(self.EAR)
        party_items(w, Owenheal={"quests": [obj(1387, 4875, 2, 15, "Ear-ish quest item")]},
                    Owenblade={"quests": self.FIN})
        w.auras["Owenheal"] = ["Drink"]
        w.corpse("c1", (0, 0.5, 0), can=MEMBERS, after=("Owenblade", "Owenheal"),
                 loot={"Owentank": loot(), "Owenblade": loot(remaining=[self.EAR_LEFT])})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 2)
        self.assertEqual(self.loots(live, "c1"), ["Owentank", "Owenblade"])
        t = lp.run["cur"]["Owenheal"]
        self.assertEqual((t["cid"], t["rule"], t["left"], t["quest"]), ("c1", "learn", [4875], True))
        step(w, lp, int(lp.cfg["drink_wait_s"]) + 4)
        self.assertEqual((self.loots(live, "c1"), self.skips(lp), lp.run_done(n)["how"]),
                         (["Owentank", "Owenblade", "Owenheal"], [], "done"))

    # ---------------------------------------------------------------- low 2
    def test_a_walk_past_a_live_mob_is_never_picked(self):
        """Low 2, the review's probe G: Owentank's loot of c1 leaves a Linen Cloth (bags_full); the only one with room
        who sees can is Owenblade (13 free, 26 yd off), and a living Murloc stands 10 yd from his straight walk to c1
        (line_yd 12; 26 yd from c1, so the corpse is planned). He is not sent: no move_to, the Linen stays
        (LEFT_NOBODY_WHY), as after_looters would judge him. The Murloc 25 yd from his walk: he loots it; unless he is
        in a water hand-off (the record the first and the later looters are judged on): not picked either."""
        pos = {"Owentank": (0, 0, 0), "Owenlight": (2, 0, 0), "Owenheal": (-3, 0, 0), "Owenfrost": (-3, 2, 0),
               "Owenblade": (26, 0, 0)}
        for case, mob in (("near", [24, -10, 0]), ("far", [24, -25, 0]), ("trading", [24, -25, 0])):
            w, live, lp = make(positions=pos)
            party_items(w)
            for k in ("Owenlight", "Owenheal", "Owenfrost"):
                w.bags[k]["free"] = 0
            w.bags["Owenblade"]["free"] = 13
            w.mobs = [{"id": "m1", "name": "Murloc", "reaction": "hostile", "alive": True, "pos": mob,
                       "rank": "normal"}]
            w.corpse("c1", (0, 1, 0), can=("Owentank", "Owenblade"), loot={"Owentank": loot(remaining=[self.LINEN])})
            warm(w, lp, 62)                      # past the start-up "recent retreat" (60 s: every distance doubled)
            if case == "trading":
                t = w.root / "data" / "trade" / "Owenblade.json"
                t.parent.mkdir(parents=True, exist_ok=True)
                t.write_text(json.dumps({"schema": 1, "self": "Owenblade",
                                         "trade": {"to": "Owenheal", "state": "offered"}}), encoding="utf-8")
                step(w, lp)
            n = started(w, lp)
            step(w, lp, 10)
            sent = case == "far"
            self.assertEqual(self.loots(live, "c1"), ["Owentank"] + (["Owenblade"] if sent else []), case)
            self.assertEqual(any(c[1:3] == ("Owenblade", "move_to") for c in live.calls), sent, case)
            self.assertEqual(self.skips(lp), [] if sent else [("Owentank", runner.Looter.LEFT_NOBODY_WHY)], case)
            self.assertEqual(lp.run_done(n)["how"], "done", case)

    def test_a_share_passed_on_for_room_skips_a_walk_past_a_live_mob(self):
        """Low 2 on _room's pass-on: plan.after_looters gives the first looter's unique Linen Cloth to Owenheal (12
        free, rule rest); his next bag read is full: passed on to Owenlight (26 yd off), unless a living Murloc stands
        10 yd from Owenlight's straight walk to c1: then it stays (LEFT_NOBODY_WHY)."""
        pos = {"Owentank": (0, 0, 0), "Owenlight": (-26, 0, 0), "Owenheal": (-3, 0, 0), "Owenfrost": (-3, 2, 0),
               "Owenblade": (1, 2, 0)}
        for case in ("mob", "none"):
            w, live, lp = make(positions=pos)
            party_items(w)
            w.bags["Owenheal"]["free"] = 12
            w.bags["Owentank"]["free"] = 17             # usable 13, the most: the first looter (msg_33068adefa11)
            if case == "mob":
                w.mobs = [{"id": "m1", "name": "Murloc", "reaction": "hostile", "alive": True, "pos": [-24, -10, 0],
                           "rank": "normal"}]
            w.corpse("c1", (0, 1, 0), can=("Owentank", "Owenheal", "Owenlight"), after=("Owenheal", "Owenlight"),
                     loot={"Owentank": loot(remaining=[dict(self.LINEN, reason="unique")])})
            warm(w, lp, 62)
            n = started(w, lp)
            step(w, lp)
            w.look_full["Owentank"] = True                   # Owenheal's start waits one record
            step(w, lp)
            self.assertEqual([t["rule"] for t in lp.run["queues"].get("Owenheal", [])], ["rest"], case)
            w.look_full["Owentank"] = False
            w.bags["Owenheal"]["free"] = 0
            step(w, lp, 8)
            why = "包满：剩下的东西换成 Owenlight" if case == "none" else runner.Looter.LEFT_NOBODY_WHY
            self.assertEqual([s["why"] for s in lines(lp, "skip") if s.get("who") == "Owenheal"], [why], case)
            self.assertEqual(self.loots(live), ["Owentank"] + (["Owenlight"] if case == "none" else []), case)
            self.assertEqual(lp.run_done(n)["how"], "done", case)

    # ---------------------------------------------------------------- low 3: Y1-Y7, a loop guard
    def test_y1_equal_have_need_the_most_free_first(self):
        """Y1: Owenheal and Owenfrost both need the quest item at 2 / 15: the one with more free slots gets it, the
        other still loots his own share as a later looter."""
        for heal, frost, want in ((3, 8, ["Owentank", "Owenfrost", "Owenheal", "Owenblade"]),
                                  (8, 3, ["Owentank", "Owenheal", "Owenblade"])):
            w, live, lp = make()
            lp.items[4875] = dict(self.EAR)
            ear = [obj(1387, 4875, 2, 15, "Ear-ish quest item")]
            party_items(w, **{k: {"quests": ear if k in ("Owenheal", "Owenfrost") else self.FIN} for k in MEMBERS})
            w.bags["Owenheal"]["free"], w.bags["Owenfrost"]["free"] = heal, frost
            w.bags["Owenblade"]["free"] = 13
            w.bags["Owentank"]["free"] = 18             # usable 14, the most: the first looter (msg_33068adefa11)
            w.corpse("c1", (0, 0.5, 0), can=MEMBERS, after=("Owenheal", "Owenblade"),
                     loot={"Owentank": loot(remaining=[self.EAR_LEFT])})
            warm(w, lp)
            n = started(w, lp)
            step(w, lp, 10)
            self.assertEqual(self.loots(live, "c1"), want, (heal, frost))
            self.assertEqual((self.skips(lp), lp.run_done(n)["how"]), ([], "done"), (heal, frost))

    def test_y2_the_main_walking_along_is_not_going_there_himself(self):
        """Y2: the main walks Owenheal to c1 (its escort entry in run["cur"]) when Owenblade's loot of c1 leaves a Linen
        Cloth: the main, the one with the most room who sees can, gets a task of his own for it (he had none there).
        c1 16 yd from the main: not within 15 yd, so Owenblade (1.4 yd) is its first looter by the most free within
        15 yd (Supervisor msg_06691eefe720), Owentank's 20 free or not."""
        pos = {"Owentank": (0, 0, 0), "Owenlight": (2, 0, 0), "Owenheal": (-3, 0, 0), "Owenfrost": (-3, 2, 0),
               "Owenblade": (15, 1, 0)}
        w, live, lp = make(positions=pos)
        party_items(w)
        w.bags["Owentank"]["free"] = 20
        w.corpse("c1", (16, 0, 0), can=("Owenblade", "Owentank"))
        warm(w, lp)
        started(w, lp)                                       # the plan: Owenblade first looter of c1, nothing sent
        cs = lp.run["corpses"]["c1"]
        self.assertEqual((cs["first"], cs["planned"], live.calls), ("Owenblade", {"Owenblade"}, []))
        lp.run["cur"]["Owentank"] = {"cid": "c1", "name": cs["name"], "who": "Owentank", "kind": "escort",
                                     "escort_of": {"cid": "c1", "who": "Owenheal"}, "order": None, "esc": None}
        self.assertEqual(lp._give_left("Owenblade", cs, [2589], live.record(), w.t), "Owentank")
        self.assertEqual([(t["cid"], t["rule"], t["left"]) for t in lp.run["queues"]["Owentank"]],
                         [("c1", "rest", [2589])])
        self.assertEqual(cs["planned"], {"Owenblade", "Owentank"})

    def test_y3_y4_y5_each_loots_a_corpse_once(self):
        """Y3 / Y4 / Y5, the review's p_y34 scenes (Y3 and Y4 on a server that keeps everyone's can).
        Y3: Owenlight, queued on c1 for his own share, gets Owenblade's left Linen Cloth: one loot of c1, not two.
        Y4: every loot of c1 leaves a Linen Cloth: it goes Owenblade, then on; the one it went to counts as planned
        (done once he looted), so nobody loots c1 twice and the run ends by itself (not Owenblade and Owenheal back
        and forth until run_max_s).
        Y5: Owenlight is walking to c1 (his own share) when Owenblade's loot leaves the Linen: he is already going
        there, it goes with his task (left), nobody else is sent."""
        w, live, lp = make()
        party_items(w, Owenblade={"quests": self.FIN}, Owenlight={"quests": self.FIN})
        w.bags["Owenlight"]["free"] = 9
        w.bags["Owenheal"]["free"] = 5
        w.can_stays = True
        w.corpse("c1", (0, 0.5, 0), can=("Owentank", "Owenblade", "Owenlight", "Owenheal"),
                 after=("Owenblade", "Owenlight", "Owenheal"),
                 loot={"Owentank": loot(), "Owenblade": loot(remaining=[self.LINEN])})
        w.corpse("c2", (22, 0, 0), can=("Owenlight",))
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 16)
        self.assertEqual((self.loots(live, "c1"), self.loots(live, "c2")),
                         (["Owentank", "Owenblade", "Owenlight"], ["Owenlight"]), "Y3")
        self.assertEqual((self.skips(lp), lp.run_done(n)["how"]), ([], "done"), "Y3")

        w, live, lp = make()
        party_items(w)
        w.bags["Owenblade"]["free"] = 13
        w.bags["Owentank"]["free"] = 18                 # usable 14, the most: the first looter (msg_33068adefa11)
        w.bags["Owenheal"]["free"] = 2
        w.bags["Owenlight"]["free"] = 1
        w.can_stays = True
        w.corpse("c1", (0, 1, 0), can=("Owentank", "Owenblade", "Owenheal", "Owenlight"),
                 after=("Owenblade", "Owenheal", "Owenlight"),
                 loot={k: loot(remaining=[self.LINEN]) for k in ("Owentank", "Owenblade", "Owenheal")})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 16)
        self.assertEqual(self.loots(live, "c1"), ["Owentank", "Owenblade", "Owenlight", "Owenheal"], "Y4")
        self.assertEqual(self.skips(lp), [("Owenheal", runner.Looter.LEFT_NOBODY_WHY)], "Y4")
        self.assertEqual((lp.run, lp.run_done(n)["how"]), (None, "done"), "Y4")

        pos = {"Owentank": (0, 0, 0), "Owenlight": (-20, 0.5, 0), "Owenheal": (-3, 0, 0), "Owenfrost": (-3, 2, 0),
               "Owenblade": (1, 2, 0)}
        w, live, lp = make(positions=pos)
        party_items(w, Owenblade={"quests": self.FIN}, Owenlight={"quests": self.FIN})
        w.bags["Owenlight"]["free"] = 9
        w.bags["Owenheal"]["free"] = 5
        w.corpse("c1", (0, 0.5, 0), can=MEMBERS, after=("Owenblade", "Owenlight", "Owenheal"),
                 loot={"Owentank": loot(), "Owenblade": loot(remaining=[self.LINEN])})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 2)
        self.assertEqual(self.loots(live, "c1"), ["Owentank", "Owenblade"], "Y5")
        t = lp.run["cur"]["Owenlight"]
        self.assertEqual((t["cid"], t["rule"], t["left"], t["order"] is not None), ("c1", "learn", [2589], True), "Y5")
        step(w, lp, 6)
        self.assertEqual((self.loots(live, "c1"), self.skips(lp), lp.run_done(n)["how"]),
                         (["Owentank", "Owenblade", "Owenlight"], [], "done"), "Y5")

    def test_y7_the_sightings_read_keeps_its_query(self):
        """Y7: NeverDestroy._get passes the query on (runner._sightings: category, near, limit)."""
        s = NeverDestroyFollowup.Stub()
        got = []
        s._get = lambda path, **q: got.append((path, q)) or {"items": []}
        nd = runner.NeverDestroy(s)
        self.assertEqual(nd._get("/api/sightings", category="corpse", near="Owentank", limit=60), {"items": []})
        self.assertEqual(got, [("/api/sightings", {"category": "corpse", "near": "Owentank", "limit": 60})])
        w, live, lp = make()
        seen = []
        live._get = lambda path, **q: seen.append((path, q)) or {"items": []}
        self.assertEqual(lp._sightings({"main": "Owentank"}), [])
        self.assertEqual(seen, [("/api/sightings", {"category": "corpse", "near": "Owentank", "limit": 60})])

    def test_no_member_loots_a_corpse_twice_and_every_run_ends_by_itself(self):
        """Low 3's loop guard: two corpses, every loot by anyone leaves the same things for bags_full (a Linen Cloth, a
        quest item Owenheal and Owenfrost need, or both), a server that drops can after a loot or keeps it, four
        spreads of free slots. In each of the 24 runs no member loots one corpse more than once, the run ends done by
        itself before run_max_s (no timeout), no error line."""
        spreads = ({"Owentank": 10, "Owenlight": 9, "Owenheal": 5, "Owenfrost": 2, "Owenblade": 13},
                   {"Owentank": 6, "Owenlight": 1, "Owenheal": 1, "Owenfrost": 1, "Owenblade": 1},   # 6: usable 2
                   {"Owentank": 0, "Owenlight": 0, "Owenheal": 0, "Owenfrost": 0, "Owenblade": 13},
                   {"Owentank": 2, "Owenlight": 13, "Owenheal": 1, "Owenfrost": 13, "Owenblade": 1})
        runs = 0
        for can_stays in (False, True):
            for frees in spreads:
                for left in ([self.LINEN], [self.EAR_LEFT], [self.LINEN, self.EAR_LEFT]):
                    case = (can_stays, tuple(frees.values()), [x["id"] for x in left])
                    w, live, lp = make()
                    lp.items[4875] = dict(self.EAR)
                    party_items(w, Owenheal={"quests": [obj(1387, 4875, 2, 15, "Ear-ish quest item")]},
                                Owenfrost={"quests": [obj(1387, 4875, 10, 15, "Ear-ish quest item")]},
                                Owenlight={"quests": self.FIN})
                    for k, f in frees.items():
                        w.bags[k]["free"] = f
                    w.can_stays = can_stays
                    for cid, p in (("c1", (0, 0.5, 0)), ("c2", (6, 1, 0))):
                        w.corpse(cid, p, can=MEMBERS, after=MEMBERS, loot={k: loot(remaining=left) for k in MEMBERS})
                    warm(w, lp)
                    n = started(w, lp)
                    for _ in range(int(lp.cfg["run_max_s"]) - 1):
                        if lp.run is None:
                            break
                        step(w, lp)
                    self.assertIsNone(lp.run, case)
                    self.assertEqual(lp.run_done(n)["how"], "done", case)
                    per = {}
                    for c in live.calls:
                        if c[2] == "loot":
                            per[(c[1], c[3]["target"])] = per.get((c[1], c[3]["target"]), 0) + 1
                    self.assertTrue(per, case)
                    self.assertEqual({k: v for k, v in per.items() if v > 1}, {}, case)
                    self.assertEqual(lines(lp, "error"), [], case)
                    runs += 1
        self.assertEqual(runs, 24)


class Logs(unittest.TestCase):
    def test_every_line_has_loot_and_none_of_the_generic_keys(self):
        w, live, lp = make()
        w.corpse("c1", (8, 0, 0))
        warm(w, lp)
        calm(w, lp, 8)
        lp.start_run("api", by="x")
        lp.hold("x", 5)
        step(w, lp, 3)
        ls = lines(lp)
        self.assertTrue(ls)
        for x in ls:
            self.assertIn("loot", x)
            self.assertFalse(GENERIC & set(x), x)

    def test_the_hourly_stats_line(self):
        w, live, lp = make()
        w.corpse("c1", (8, 0, 0))
        warm(w, lp)
        calm(w, lp, 8)
        step(w, lp, 4)
        w.t += 3600
        lp.tick()
        s = lines(lp, "stats")[-1]
        self.assertEqual((s["calls"].get("move_to"), s["calls"].get("loot")), (1, 1))
        self.assertIn("escort", s)
        self.assertEqual(lp.state()["calls_today"]["loot"], 1)

    def test_state(self):
        w, live, lp = make()
        st = lp.state()
        self.assertEqual((st["status"], st["mode"], st["levels"]["gear"]["level"]), ("idle", "live", "dryrun"))
        self.assertEqual((st["need_vendor"], sorted(st["levels"]), "dry_counted" in st),
                         (None, ["gear", "gear_bop_rare", "loot"], False))
        self.assertEqual(make({"mode": "off"})[2].state()["status"], "off")


class Texts(unittest.TestCase):
    """Supervisor msg_beb3531da368 (display / log text only, nothing loot+ does changes): the summary says, one part
    per corpse looted, who looted it, the corpse with its level when known ("Worg (L18)"), the items with their
    counts and equipment's quality ("[绿] Feral Leggings"); not looted: the reasons as before, the corpse with its
    level; the corpse lines carry level and items[].quality / class. What is not known is left out (no "(L?)", no
    "[?]"), and nothing is read from the game for it (the item_info loot+ already sends for a new item only)."""

    def test_two_corpses_of_one_member_levels_money_and_gear_quality(self):
        """Run 10's form (two corpses, one member) with money (run 2) and gear: one part per corpse joined with "；",
        one level known and one not, armor of uncommon and of poor quality; a material is no equipment (no tag)."""
        w, live, lp = make()
        w.corpse("c1", (1, 0, 0), can=("Owentank",), name="Worg", level=10,
                 loot={"Owentank": loot({"id": 730, "name": "Murloc Eye", "count": 2},
                                        {"id": 14162, "name": "Pagan Mitts", "count": 1}, gold=16)})
        w.corpse("c2", (2, 1, 0), can=("Owentank",), name="Worg", level=None,
                 loot={"Owentank": loot({"id": 1750, "name": "Linked Chain Gloves", "count": 1})})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 8)
        self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "loot"), ("Owentank", "loot")],
                         "no call for the text: both items known")
        s = lp.run_done(n)["summary"]
        self.assertEqual(s.split("）：", 1)[1], "Owentank 拾 Worg (L10)：16 铜、Murloc Eye x2、[绿] Pagan Mitts"
                                               "（选 Owentank：空格 14，可用 10 最多（15 码内））；"
                                               "Owentank 拾 Worg：[灰] Linked Chain Gloves（选 Owentank：空格 14，可用 10 最多（15 码内））")
        self.assertNotIn("(L?", s)
        c1, c2 = lines(lp, "corpse")
        self.assertEqual((c1["who"], c1["corpse"], c1["level"], c1["gold"]), ("Owentank", "Worg", 10, 16))
        self.assertEqual(c1["items"], [
            {"id": 730, "name": "Murloc Eye", "count": 2, "quality": 1, "class": "trade_goods"},
            {"id": 14162, "name": "Pagan Mitts", "count": 1, "quality": 2, "class": "armor"}])
        self.assertNotIn("level", c2, "not known: no level key")
        self.assertEqual(c2["items"], [{"id": 1750, "name": "Linked Chain Gloves", "count": 1, "quality": 0,
                                        "class": "armor"}])

    LEGS = {"ok": True, "id": 990901, "name": "Feral Leggings", "class": "armor", "subclass_id": 2, "slot": "legs",
            "quality": "uncommon", "quality_id": 2, "bind": "on_equip", "required_level": 15, "sell_price": 300}

    def _legs_run(self, info_ok):
        w, live, lp = make()
        if info_ok:
            w.items[990901] = dict(self.LEGS)
        w.corpse("c1", (2, 1, 0), can=("Owenlight",), name="Worg", level=18,
                 loot={"Owenlight": loot({"id": 730, "name": "Murloc Eye", "count": 2},
                                         {"id": 990901, "name": "Feral Leggings", "count": 1})})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 4)
        return w, live, lp, n

    def test_an_item_not_seen_before_gets_its_quality_from_the_item_info_loot_plus_already_sends(self):
        """Not in the item cache at the loot: the corpse line has no quality for it (none known then); loot+'s one
        item_info for a new item (as before) comes back within the run, so the summary has "[绿]"."""
        w, live, lp, n = self._legs_run(True)
        self.assertEqual([c[2] for c in live.calls], ["loot", "item_info"], "the one item_info loot+ always sent")
        legs = lines(lp, "corpse")[0]["items"][1]
        self.assertEqual(legs, {"id": 990901, "name": "Feral Leggings", "count": 1})
        self.assertEqual(lp.run_done(n)["summary"].split("）：", 1)[1],
                         "Owenlight 拾 Worg (L18)：Murloc Eye x2、[绿] Feral Leggings"
                         "（选 Owenlight：空格 10 最多（15 码内））")

    def test_an_item_whose_quality_stays_unknown_has_no_tag(self):
        """item_info failed: the quality is not known: the item without a tag (no "[?]")."""
        w, live, lp, n = self._legs_run(False)
        s = lp.run_done(n)["summary"]
        self.assertEqual(s.split("）：", 1)[1], "Owenlight 拾 Worg (L18)：Murloc Eye x2、Feral Leggings"
                                               "（选 Owenlight：空格 10 最多（15 码内））")
        self.assertNotIn("[", s)

    def test_nothing_looted_keeps_the_reasons_with_the_corpse_s_level(self):
        """Run 11's form: a living Worg within 20 yd: nothing looted, the reason as before, the corpse with its
        level; without a level the old text."""
        for level, want in ((10, "没拾取：Worg (L10)（20 码内有活着的敌人 Worg）"), (None, "没拾取：Worg（20 码内有活着的敌人 Worg）")):
            w, live, lp = make()
            w.corpse("c1", (2, 1, 0), name="Worg", level=level)
            w.mobs = [{"id": "m1", "name": "Worg", "pos": [12, 1, 0], "reaction": "hostile", "alive": True}]
            warm(w, lp, 62)                              # past the service start's 60 s of doubled margins (3.2)
            n = started(w, lp)
            step(w, lp, 2)
            self.assertEqual(live.calls, [])
            self.assertEqual(lp.run_done(n)["summary"].split("）：", 1)[1], want)

    def test_a_dry_run_corpse_line_and_a_later_looter_s_part(self):
        """The dry run's corpse line has the level too; a second member's own share is a part of its own, the
        corpse named again with its level."""
        w, live, lp = make({"mode": "dryrun", "auto": False})
        w.corpse("c1", (8, 0, 0), level=12)
        warm(w, lp)
        calm(w, lp, 7)
        step(w, lp, 4)
        x = lines(lp, "corpse")[0]
        self.assertEqual((x.get("dry_run"), x["level"]), (True, 12))
        w, live, lp = make(drops={"100": {"3716": {"per_person": True}}})
        party_items(w, Owenheal={"quests": [obj(559, 3716, 4, 10, "Murloc Head")]})
        w.corpse("c1", (1, 1, 0), can=("Owentank", "Owenheal"), after=("Owenheal",), name="Murloc", level=9,
                 loot={"Owentank": loot({"id": 730, "name": "Murloc Eye", "count": 1}, gold=37),
                       "Owenheal": loot({"id": 3716, "name": "Murloc Head"})})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 5)
        self.assertEqual(lp.run_done(n)["summary"].split("）：", 1)[1],
                         "Owentank 拾 Murloc (L9)：37 铜、Murloc Eye（选 Owentank：空格 14，可用 10 最多（15 码内））；"
                         "Owenheal 拾 Murloc (L9)：Murloc Head（Q559 4→5/10）")
        self.assertEqual([(x["who"], x["level"]) for x in lines(lp, "corpse")], [("Owentank", 9), ("Owenheal", 9)])

    def test_the_failed_and_the_nothing_corpse_lines_have_the_level(self):
        w, live, lp = make()
        w.corpse("c1", (2, 1, 0), can=("Owenlight", "Owenblade"), name="Worg", level=11,
                 loot={"Owenblade": {"note": "nothing to loot"}})
        w.replies[("Owenlight", "loot")] = [GameError("loot: it is locked")]
        warm(w, lp)
        started(w, lp)
        step(w, lp, 6)
        self.assertEqual([(x["who"], x["ok"], x.get("nothing"), x["level"]) for x in lines(lp, "corpse")],
                         [("Owenlight", False, None, 11), ("Owenblade", True, True, 11)])

    def test_manual_names_the_corpse_with_its_level(self):
        """A capped leftover (as test_a_capped_leftover_closes_the_corpse): the summary's 待人工分配 names the corpse
        (its name and level, not its id); the money looted is the first looter's part."""
        w, live, lp = make()
        w.corpse("c1", (1, 1, 0), can=("Owentank", "Owenheal"), after=("Owenheal",), name="Worg", level=18,
                 loot={"Owentank": loot(gold=7, remaining=[{"id": 5201, "name": "Emberstone Staff",
                                                            "reason": "round_robin"}])})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 4)
        s = lp.run_done(n)["summary"]
        self.assertEqual(s.split("）：", 1)[1],
                         "Owentank 拾 Worg (L18)：7 铜（选 Owentank：空格 14，可用 10 最多（15 码内））；"
                         "待人工分配：Emberstone Staff（尸体 Worg (L18)，建议给 Owentank）")


class PickRules(unittest.TestCase):
    """Supervisor msg_06691eefe720 (small-6, the pick only): the free for all's first looter is the most free within
    15 yd without an escort; the main with 4 free or fewer is none (a quest item aside); the why in the start line's
    tasks and in the summary. Nothing is destroyed or dropped (no destroy_item is ever sent)."""
    LIVE13 = {"Owentank": 2, "Owenlight": 16, "Owenheal": 23, "Owenfrost": 22, "Owenblade": 19}

    def test_the_live_run_13(self):
        """Run 13 (12:18:00, Owentank 2 free, Vampiric Duskbat 4.6 yd from him): Owenblade (19, the most of those who
        need no escort there) loots it, not Owentank; the start line's task and the summary say why."""
        w, live, lp = make()
        for k, f in self.LIVE13.items():
            w.bags[k]["free"] = f
        w.corpse("c1", (4.6, 0, 0), name="Vampiric Duskbat", level=11,
                 loot={"Owenblade": loot({"id": 6293, "name": "Dried Bat Blood", "count": 1})})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 4)
        why = "选 Owenblade：空格 19 最多（15 码内）；Owentank 空格 2，可用 0 < 2，主力不拾"
        self.assertEqual([(t["who"], t["rule"], t["escort"], t["why"]) for t in lines(lp, "start")[0]["tasks"]],
                         [("Owenblade", "near_free", None, why)])
        self.assertEqual([c[1] for c in live.calls if c[2] == "loot"], ["Owenblade"])
        self.assertEqual(lp.run_done(n)["summary"].split("）：", 1)[1],
                         f"Owenblade 拾 Vampiric Duskbat (L11)：Dried Bat Blood（{why}）")
        self.assertEqual([c for c in live.calls + live.now_calls if c[2] == "destroy_item"], [])

    def test_the_main_keeps_4_slots_nobody_else_sees_can(self):
        """Supervisor msg_33068adefa11: the main alone sees can, 4 free (usable 0): the corpse is given up for room
        (one skip line, the summary says why); the others have room: no need_vendor. The others full too: only the
        main has room, within the 4 he keeps: need_vendor (item 4)."""
        for others in (10, 0):
            w, live, lp = make()
            w.bags["Owentank"]["free"] = 4
            for k in MEMBERS[1:]:
                w.bags[k]["free"] = others
            w.corpse("c1", (1, 1, 0), can=("Owentank",))
            warm(w, lp)
            n = started(w, lp)
            step(w, lp, 2)
            why = "Owentank 空格 4，可用 0 < 2，主力不拾"
            self.assertEqual(live.calls, [])
            self.assertEqual(lp.run_done(n)["summary"].split("）：", 1)[1].split("；")[0],
                             f"没拾取：Bluegill Forager (L20)（{why}）", others)
            self.assertEqual([(s["id"], s["why"]) for s in lines(lp, "skip")], [("c1", why)], others)
            nv = lines(lp, "need_vendor")
            if others:
                self.assertEqual((nv, lp.state()["need_vendor"]), ([], None))
                continue
            self.assertEqual([(x["need"], x["free"]["Owentank"], x["usable"]) for x in nv], [(2, 4, {"Owentank": 0})])
            self.assertEqual(lp.state()["need_vendor"]["text"], nv[0]["text"])
            self.assertTrue(lp.run_done(n)["summary"].endswith("；" + nv[0]["text"]))

    def test_the_main_keeps_4_slots_but_for_a_quest_item(self):
        """The quest rule takes the main's free slots as they are (Supervisor msg_33068adefa11, the exception): 4
        free, usable 0, he is the first looter for the quest item, the why says so, and _room lets him go."""
        drops = {"100": {"4875": {"per_person": False}}}
        w, live, lp = make(drops=drops)
        party_items(w, Owentank={"quests": [obj(1387, 4875, 3, 15, "Ear-ish quest item")]})
        w.bags["Owentank"]["free"] = 4
        w.corpse("c1", (1, 1, 0), can=("Owentank", "Owenheal"))
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual([(t["who"], t["rule"], t["why"]) for t in lines(lp, "start")[0]["tasks"]],
                         [("Owentank", "drops", "选 Owentank：任务物品 Q1387 3/15 最低（Owentank 空格 4，可用 0，任务物品不留 4 格）")])
        step(w, lp, 3)
        self.assertEqual(([c[1:3] for c in live.calls if c[2] == "loot"], lines(lp, "skip")), ([("Owentank", "loot")], []))
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_the_main_by_his_usable_slots(self):
        """Supervisor msg_33068adefa11: the main 6 free (usable 2), Owenblade 5: Owenblade is the first looter, the why
        has the main's slots; the main 10 (usable 6): he is."""
        for main, who, why in ((6, "Owenblade", "选 Owenblade：空格 5 最多（15 码内）；Owentank 空格 6，可用 2"),
                               (10, "Owentank", "选 Owentank：空格 10，可用 6 最多（15 码内）")):
            w, live, lp = make()
            for k, f in {"Owentank": main, "Owenlight": 3, "Owenheal": 3, "Owenfrost": 3, "Owenblade": 5}.items():
                w.bags[k]["free"] = f
            w.corpse("c1", (1, 1, 0))
            warm(w, lp)
            n = started(w, lp)
            self.assertEqual([(t["who"], t["why"]) for t in lines(lp, "start")[0]["tasks"]], [(who, why)], main)
            step(w, lp, 3)
            self.assertEqual([c[1] for c in live.calls if c[2] == "loot"], [who], main)
            self.assertEqual(lp.run_done(n)["how"], "done", main)

    def test_the_main_s_own_quest_share_takes_his_free_slots_as_they_are(self):
        """Supervisor (review-small5-small6-followup-20261210 medium 1, the reviewer's reading of msg_33068adefa11's
        "quest items exempt": every loot loot+ sends the main because he himself needs a quest item), the review's
        probe: the main as a later looter for a per-person quest item he needs, 4 free (usable 0): that share is his
        alone, so he loots it by his free slots as they are (rule per_person in plan.RAW_FREE_RULES), the why says
        so. A learning-period share (rule learn) keeps free - 4: skipped for his kept slots, the line says so.
        (eab1464: the per-person share skipped as the learning one.)"""
        fin = {"id": 2000, "name": "Murloc Fin", "count": 1}
        for drops, rule, why, loots, skips in (
                ({"100": {"2000": {"per_person": True}}}, "per_person",
                 "派 Owentank：掉落表记着这种怪按人掉 Murloc Fin，他需要（Q1 1/5）；Owentank 空格 4，可用 0，任务物品不留 4 格",
                 ["Owenblade", "Owentank"], []),
                ({}, "learn", "派 Owentank：学习期（这种怪还没学到按人掉的东西，已连续 0/3 具没人拾到），他有没完成的收集任务；"
                              "Owentank 空格 4，可用 0",
                 ["Owenblade"], [("Owentank", "包满：跳过他这份（Owentank 空格 4，可用 0 < 1，主力不拾）")])):
            w, live, lp = make(drops=drops)
            party_items(w, Owentank={"quests": [obj(1, 2000, 1, 5, "Murloc Fin")]})
            for k, f in {"Owentank": 4, "Owenlight": 0, "Owenheal": 3, "Owenfrost": 0, "Owenblade": 9}.items():
                w.bags[k]["free"] = f
            w.corpse("c1", (1, 1.5, 0), can=("Owenblade", "Owentank"), after=("Owentank",),
                     loot={"Owenblade": loot(fin), "Owentank": loot(fin)})
            warm(w, lp)
            n = started(w, lp)
            step(w, lp, 6)
            self.assertEqual([c[1] for c in live.calls if c[2] == "loot"], loots, rule)
            a = lines(lp, "after")[0]
            self.assertEqual([(x["who"], x["rule"], x["why"]) for x in a["sent"]], [("Owentank", rule, why)])
            self.assertEqual([(s["who"], s["why"]) for s in lines(lp, "skip")], skips, rule)
            self.assertEqual(lp.run_done(n)["how"], "done", rule)

    def test_the_hand_over_s_quest_step_takes_the_main_s_free_slots_as_they_are(self):
        """Supervisor (review-small5-small6-followup-20261210 medium 1), the review's second probe: what did not fit
        Owenblade's bags holds a quest item only the main needs (4875), the main 4 free (usable 0): _give_left's step
        1 (a quest item he himself needs) gives it to him by his free slots as they are, the task says so (for_quest)
        and _room lets him loot it on arrival (eab1464: Owenheal, who does not need it); 0 free: step 2, the most free
        (Owenheal). A Linen Cloth (nobody's need, step 2): Owenheal (3), not the main (5, usable 1)."""
        ear = dict(NeverDestroyFollowup.EAR)
        for main, want, loots in ((4, "Owentank", ["Owenblade", "Owentank"]), (0, "Owenheal", ["Owenblade", "Owenheal"])):
            w, live, lp = make()
            lp.items[4875] = dict(ear)
            party_items(w, Owentank={"quests": [obj(1387, 4875, 2, 15, "Ear-ish quest item")]})
            for k, f in {"Owentank": main, "Owenlight": 0, "Owenheal": 3, "Owenfrost": 0, "Owenblade": 9}.items():
                w.bags[k]["free"] = f
            w.corpse("c1", (1, 1.5, 0), can=("Owenblade", "Owentank", "Owenheal"),
                     loot={"Owenblade": loot(remaining=[NeverDestroyFollowup.EAR_LEFT])})
            warm(w, lp)
            n = started(w, lp)
            self.assertEqual([t["who"] for t in lines(lp, "start")[0]["tasks"]], ["Owenblade"], main)
            for _ in range(6):
                step(w, lp)
                if any(c[1] == "Owenblade" and c[2] == "loot" for c in live.calls):
                    break
            given = [o for o in [o for q in lp.run["queues"].values() for o in q] + list(lp.run["cur"].values())
                     if o["who"] != "Owenblade" and o.get("kind") != "escort"]
            self.assertEqual([(o["who"], o["rule"], o.get("for_quest")) for o in given],
                             [(want, "rest", True if main else None)], main)
            step(w, lp, 6)
            self.assertEqual([c[1] for c in live.calls if c[2] == "loot"], loots, main)
            self.assertEqual((lines(lp, "skip"), lines(lp, "need_vendor"), lp.run_done(n)["how"]), ([], [], "done"), main)
        w, live, lp = make()
        party_items(w)
        for k, f in {"Owentank": 5, "Owenlight": 0, "Owenheal": 3, "Owenfrost": 0, "Owenblade": 9}.items():
            w.bags[k]["free"] = f
        w.corpse("c1", (1, 1.5, 0), can=("Owenblade", "Owentank", "Owenheal"))
        warm(w, lp)
        started(w, lp)                                       # the plan: Owenblade (9) first looter, nothing sent
        cs = lp.run["corpses"]["c1"]
        self.assertEqual((cs["first"], live.calls), ("Owenblade", []))
        self.assertEqual(lp._give_left("Owenblade", cs, [2589], live.record(), w.t), "Owenheal",
                         "Owenheal 3 before the main's 5 (usable 1)")
        self.assertEqual([(t["cid"], t["rule"], t.get("for_quest")) for t in lp.run["queues"]["Owenheal"]],
                         [("c1", "rest", None)])

    def test_the_hand_over_s_quest_step_ranks_the_main_by_his_free_slots_and_marks_his_own_task(self):
        """Step 1 ranks the ones who need the quest item by have / need, then the most free slots: the main's as they
        are (6 before Owenheal's 5; by usable 2 Owenheal would go). The main already going to this corpse for his own
        learning-period share: what was left joins that task, which now takes his free slots as they are
        (for_quest)."""
        ear = dict(NeverDestroyFollowup.EAR)
        w, live, lp = make()
        lp.items[4875] = dict(ear)
        q = [obj(1387, 4875, 2, 15, "Ear-ish quest item")]
        party_items(w, Owentank={"quests": q}, Owenheal={"quests": q})
        for k, f in {"Owentank": 6, "Owenlight": 0, "Owenheal": 5, "Owenfrost": 0, "Owenblade": 9}.items():
            w.bags[k]["free"] = f
        w.corpse("c1", (1, 1.5, 0), can=("Owenblade", "Owentank", "Owenheal"))
        warm(w, lp)
        started(w, lp)
        cs = lp.run["corpses"]["c1"]
        self.assertEqual(lp._give_left("Owenblade", cs, [4875], live.record(), w.t), "Owentank")
        self.assertEqual([(t["rule"], t.get("for_quest")) for t in lp.run["queues"]["Owentank"]], [("rest", True)])
        w, live, lp = make()
        lp.items[4875] = dict(ear)
        party_items(w, Owentank={"quests": q})
        w.bags["Owentank"]["free"] = 4
        w.corpse("c1", (1, 1.5, 0), can=("Owenblade", "Owentank"))
        warm(w, lp)
        started(w, lp)
        cs = lp.run["corpses"]["c1"]
        own = lp._task({"who": "Owentank", "kind": "own", "rule": "learn", "quest": True}, cs)
        lp.run["queues"].setdefault("Owentank", []).append(own)
        self.assertIsNone(own.get("for_quest"))
        self.assertEqual(lp._give_left("Owenblade", cs, [4875], live.record(), w.t), "Owentank")
        self.assertEqual((len(lp.run["queues"]["Owentank"]), own["left"], own.get("for_quest")), (1, [4875], True))

    def test_room_keeps_free_minus_4_for_the_rest_not_for_the_hand_over_s_quest_step(self):
        """_room on arrival (review-small5-small6-followup-20261210 medium 1): the main's rest task (what was left,
        for nobody's need) keeps his free - 4: 4 free, usable 0 < 1: passed on (to Owenblade, the most free, whose
        first looter's task takes it along), the line says it is his kept slots; the same task from the hand-over's
        quest step (for_quest: a quest item he needs) takes his 4 as they are: he goes on to loot it."""
        for mark, want, skips in (
                (None, False, [("Owentank", "包满：剩下的东西换成 Owenblade（Owentank 空格 4，可用 0 < 1，主力不拾）")]),
                (True, True, [])):
            w, live, lp = make()
            party_items(w)
            for k, f in {"Owentank": 4, "Owenlight": 0, "Owenheal": 3, "Owenfrost": 0, "Owenblade": 9}.items():
                w.bags[k]["free"] = f
            w.corpse("c1", (1, 1.5, 0), can=("Owenblade", "Owentank", "Owenheal"))
            warm(w, lp)
            started(w, lp)
            cs = lp.run["corpses"]["c1"]
            t = lp._task({"who": "Owentank", "kind": "own", "rule": "rest", "quest": bool(mark), "left": [2589],
                          "for_quest": mark}, cs)
            rec = live.record()
            self.assertEqual(lp._room("Owentank", t, rec["members"]["Owentank"], rec, None, w.t), want, mark)
            self.assertEqual([(s["who"], s["why"]) for s in lines(lp, "skip")], skips, mark)
            self.assertEqual([o.get("left") for o in lp.run["queues"]["Owenblade"]], [None if mark else [2589]], mark)

    def test_the_rest_by_the_runner_s_count_of_the_main_s_slots(self):
        """after_looters gets the runner's free slots (Supervisor msg_33068adefa11): the main's loot of c0 took five
        new items (9 by the record, 4 now: usable 0), so the Linen Cloth Owenblade's loot of c1 left goes to Owenheal
        (3), not to the main."""
        w, live, lp = make()
        party_items(w)
        for k, f in {"Owentank": 9, "Owenlight": 0, "Owenheal": 3, "Owenfrost": 0, "Owenblade": 12}.items():
            w.bags[k]["free"] = f
        w.corpse("c0", (0, 0.3, 0), can=("Owentank",), loot={"Owentank": loot(*MAIN_LAST)})
        w.corpse("c1", (1, 1.5, 0), can=("Owenblade", "Owenheal"), after=("Owentank", "Owenheal"),
                 loot={"Owenblade": loot(remaining=[dict(CodeReview.LINEN, reason="unique")])})
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual([(t["corpse"], t["who"]) for t in lines(lp, "start")[0]["tasks"]],
                         [("c0", "Owentank"), ("c1", "Owenblade")])
        step(w, lp, 8)
        a = [x for x in lines(lp, "after") if x["id"] == "c1"]
        self.assertEqual([(x["who"], x["rule"]) for x in a[0]["sent"]], [("Owenheal", "rest")])
        self.assertTrue(a[0]["sent"][0]["why"].endswith("；Owentank 空格 4，可用 0"), a[0]["sent"][0]["why"])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_a_corpse_that_is_the_main_s_takes_his_free_slots_as_they_are(self):
        """Round robin (the loot_owner's corpse) and master loot (the master looter's): nobody else may loot it, so
        the main's 4 kept slots do not stop him (plan.RAW_FREE_RULES, Supervisor msg_33068adefa11)."""
        for method in ("round_robin", "master"):
            w, live, lp = make({"loot_method": {"continent": method, "instance": "master"}})
            w.bags["Owentank"]["free"] = 3
            w.corpse("c1", (1, 1, 0), owner="Owentank")
            warm(w, lp)
            n = started(w, lp)
            step(w, lp, 3)
            self.assertEqual([c[1:3] for c in live.calls if c[2] == "loot"], [("Owentank", "loot")], method)
            self.assertEqual((lines(lp, "skip"), lp.run_done(n)["how"]), ([], "done"), method)

    def test_a_switch_for_room_picks_by_the_same_rule(self):
        """_room's switch (the first looter short of room at the corpse) asks first_looter again: the most free
        (Owenheal 6) before the tank side's nearer (Owenblade 3)."""
        w, live, lp = make()
        for k, f in {"Owentank": 0, "Owenlight": 7, "Owenheal": 6, "Owenfrost": 0, "Owenblade": 3}.items():
            w.bags[k]["free"] = f
        six = MAIN_LAST + ({"id": 2453, "name": "Bruiseweed"},)
        w.corpse("c1", (1, 0.5, 0), can=("Owenlight",), loot={"Owenlight": loot(*six)})
        w.corpse("c2", (2, 0.5, 0), can=("Owenlight", "Owenheal", "Owenblade"))
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual([(t["corpse"], t["who"]) for t in lines(lp, "start")[0]["tasks"]],
                         [("c1", "Owenlight"), ("c2", "Owenlight")])
        step(w, lp, 6)
        self.assertEqual([(c[1], c[3]["target"]) for c in live.calls if c[2] == "loot"],
                         [("Owenlight", "c1"), ("Owenheal", "c2")])
        self.assertEqual([(s["who"], s["why"]) for s in lines(lp, "skip")], [("Owenlight", "包满：换成 Owenheal")])
        self.assertEqual(lp.run_done(n)["how"], "done")


class LaterLooters(unittest.TestCase):
    """Supervisor msg_adabd22f49ee (b): a later looter only for a per-person item of this kind he needs (have <
    need), or, while this kind is learnt (no per-person item known, fewer than 3 corpses in a row tried without one),
    with an open collect objective; nobody else; an "after" line says who and why, sent or not."""
    FIN = [obj(1, 2000, 1, 5, "Murloc Fin")]

    def run_one(self, w, lp, cid, loots, can=("Owentank", "Owenheal", "Owenfrost")):
        w.corpses.clear()
        w.corpse(cid, (0, 0.5, 0), can=can, after=tuple(k for k in can if k != "Owentank"),
                 loot={k: loot(*v) for k, v in loots.items()})
        n = started(w, lp)
        for _ in range(12):
            step(w, lp)
            if lp.run is None:
                break
        self.assertEqual(lp.run_done(n)["how"], "done", cid)
        return n

    def test_the_after_line_says_who_and_why(self):
        w, live, lp = make()
        party_items(w, Owenheal={"quests": self.FIN})
        warm(w, lp)
        n = self.run_one(w, lp, "c1", {}, can=("Owentank", "Owenheal", "Owenfrost", "Owenblade"))
        self.assertEqual([c[1] for c in live.calls if c[2] == "loot"], ["Owentank", "Owenheal"])
        a = lines(lp, "after")
        self.assertEqual(len(a), 1)
        self.assertEqual((a[0]["corpse"], a[0]["id"], a[0]["level"], a[0]["entry"], a[0]["learning"]),
                         ("Bluegill Forager", "c1", 20, 100, {"misses": 0, "of": 3}))
        self.assertEqual(a[0]["sent"], [{"who": "Owenheal", "rule": "learn",
                                         "why": "派 Owenheal：学习期（这种怪还没学到按人掉的东西，已连续 0/3 具没人拾到），他有没完成的收集任务"}])
        self.assertEqual(a[0]["not_sent"], [{"who": "Owenfrost", "why": "不派：没有没完成的收集任务"},
                                            {"who": "Owenblade", "why": "不派：没有没完成的收集任务"}])
        self.assertNotIn("不派", lp.run_done(n)["summary"], "the reasons not to send are in the after line only")

    def test_three_corpses_in_a_row_without_a_per_person_item_end_the_learning_period(self):
        w, live, lp = make()
        party_items(w, Owenheal={"quests": self.FIN}, Owenfrost={"quests": self.FIN})
        warm(w, lp)
        for k in range(1, 4):
            if k == 2:                                   # a "nothing to loot" answer is a try as well
                for m in ("Owenheal", "Owenfrost"):
                    w.replies[(m, "loot")] = [dict(Supervisor37f4.NOTHING)]
            self.run_one(w, lp, f"c{k}", {})
            want = {"misses": k} if k < 3 else {"misses": 3, "open": ["Owenfrost:1:2000", "Owenheal:1:2000"]}
            self.assertEqual(lp.drops["100"]["_learn"], want, k)
        self.assertEqual(json.loads((w.root / "data" / "lootplus" / "drops.json").read_text(encoding="utf-8"))
                         ["100"]["_learn"], {"misses": 3, "open": ["Owenfrost:1:2000", "Owenheal:1:2000"]},
                         "closed: the open collect objectives then recorded (Supervisor msg_32f5906e5ee8 A)")
        self.assertEqual([c[1] for c in live.calls if c[2] == "loot"], ["Owentank", "Owenheal", "Owenfrost"] * 3)
        self.run_one(w, lp, "c4", {})
        self.assertEqual([c[1] for c in live.calls if c[2] == "loot"][9:], ["Owentank"], "the 4th: nobody after him")
        a = lines(lp, "after")[-1]
        self.assertEqual((a["id"], a.get("sent"), a.get("learning"), [x["why"] for x in a["not_sent"]]),
                         ("c4", None, None, ["不派：这种怪没有按人掉的东西（连续 3 具没人拾到，学习期已过）"] * 2))

    def test_five_corpses_of_a_new_kind_in_one_run_send_for_three(self):
        """review-small5-small6-20261210 low 4: one run, five corpses of a kind not learnt yet (no misses): the
        learning period's later looter goes to the first 3 (this run's sent ones count), the 4th and 5th say why
        not; at the run's end the misses are 3. Two misses before: only the first corpse. (33eeb04: all five.)"""
        for misses, sent in ((0, 3), (2, 1)):
            w, live, lp = make(drops={"100": {"_learn": {"misses": misses}}} if misses else {})
            party_items(w, Owenheal={"quests": self.FIN})
            warm(w, lp)
            for k in range(5):
                w.corpse(f"c{k}", (0.5 * k, 0.5, 0), can=("Owentank", "Owenheal"), after=("Owenheal",))
            n = started(w, lp)
            for _ in range(60):
                step(w, lp)
                if lp.run is None:
                    break
            self.assertEqual(lp.run_done(n)["how"], "done", misses)
            heal = [c[3]["target"] for c in live.calls if c[2] == "loot" and c[1] == "Owenheal"]
            self.assertEqual(len(heal), sent, (misses, heal))
            a = lines(lp, "after")
            self.assertEqual([[x["rule"] for x in (y.get("sent") or [])] for y in a],
                             [["learn"]] * sent + [[]] * (5 - sent), misses)
            self.assertEqual([y["learning"] for y in a[:sent]],
                             [dict({"misses": misses, "of": 3}, **({"sent": k} if k else {})) for k in range(sent)])
            self.assertEqual([y.get("learning") for y in a[sent:]], [None] * (5 - sent), "no longer learnt this run")
            self.assertEqual(a[-1]["not_sent"], [{"who": "Owenheal", "why": f"不派：学习期的 3 具这一轮已派满（连续 {misses} 具"
                                                                          f"没人拾到，这一轮又派了 {sent} 具）"}], misses)
            self.assertEqual(lp.drops["100"]["_learn"]["misses"], 3, misses)

    def test_this_run_s_count_is_per_kind(self):
        """Low 4's count is per kind of mob: two kinds with two misses each, one corpse of each in one run: both get
        their learning later looter (the first one's does not count against the second kind)."""
        w, live, lp = make(drops={"100": {"_learn": {"misses": 2}}, "200": {"_learn": {"misses": 2}}})
        party_items(w, Owenheal={"quests": self.FIN})
        warm(w, lp)
        w.corpse("c1", (0, 0.5, 0), can=("Owentank", "Owenheal"), after=("Owenheal",))
        w.corpse("c2", (0.5, 0.5, 0), can=("Owentank", "Owenheal"), after=("Owenheal",), entry=200, name="Worg")
        n = started(w, lp)
        for _ in range(30):
            step(w, lp)
            if lp.run is None:
                break
        self.assertEqual(sorted(c[3]["target"] for c in live.calls if c[2] == "loot" and c[1] == "Owenheal"),
                         ["c1", "c2"])
        self.assertEqual((lp.run_done(n)["how"], lp.drops["100"]["_learn"]["misses"],
                          lp.drops["200"]["_learn"]["misses"]), ("done", 3, 3))

    def test_one_corpse_judged_in_two_records_counts_once(self):
        """Low 4's count is of corpses: two misses before, Owenheal and Owenfrost both with an open collect
        objective, Owenfrost's look without corpse_view for a few records: both go to c1 for learning, each when his
        record comes (c1 itself is not counted against its second later looter)."""
        w, live, lp = make(drops={"100": {"_learn": {"misses": 2}}})
        party_items(w, Owenheal={"quests": self.FIN}, Owenfrost={"quests": self.FIN})
        warm(w, lp)
        w.corpse("c1", (0, 0.5, 0), can=("Owentank", "Owenheal", "Owenfrost"), after=("Owenheal", "Owenfrost"))
        w.corpse_view["Owenfrost"] = False
        n = started(w, lp)
        step(w, lp, 3)
        w.corpse_view["Owenfrost"] = True
        for _ in range(20):
            step(w, lp)
            if lp.run is None:
                break
        self.assertEqual([c[1] for c in live.calls if c[2] == "loot"], ["Owentank", "Owenheal", "Owenfrost"])
        self.assertEqual([[x["who"] for x in y["sent"]] for y in lines(lp, "after")], [["Owenheal"], ["Owenfrost"]])
        self.assertEqual((lp.run_done(n)["how"], lp.drops["100"]["_learn"]["misses"]), ("done", 3))

    def test_a_new_collection_quest_reopens_the_learning_period(self):
        """Supervisor msg_32f5906e5ee8 A (msg_499b7a04d9e2: reopen, 3 more corpses; msg_73237288b14f: only for an item
        this kind's drop table has shown): closed with Owenheal's and Owenfrost's Q1 open, the table showing Kodo Horn
        (2001, one a corpse); the same quests: nobody after the first looter (as before). Owenblade takes Q3 for a Bat
        Wing this kind never dropped: still closed (eab1464: reopened). He takes Q2 for the Kodo Horn: he is the first
        looter now (the single-drop quest rule), and the corpse reopens it for the Kodo Horn only (misses 0,
        "reopened" in drops.json and on the after line, the learn whys say so); the two with an open objective go; 3
        corpses tried without a per-person item close it again with the objectives then; nothing new: closed. (33eeb04:
        never reopens.)"""
        closed = {"misses": 3, "open": ["Owenfrost:1:2000", "Owenheal:1:2000"]}
        w, live, lp = make(drops={"100": {"2001": {"per_person": False}, "_learn": dict(closed)}})
        party_items(w, Owenheal={"quests": self.FIN}, Owenfrost={"quests": self.FIN})
        warm(w, lp)
        can = ("Owentank", "Owenheal", "Owenfrost", "Owenblade")
        self.run_one(w, lp, "c1", {}, can=can)
        self.assertEqual(([c[1] for c in live.calls if c[2] == "loot"], lp.drops["100"]["_learn"]), (["Owentank"], closed))
        bat = [obj(3, 2002, 0, 3, "Bat Wing")]
        party_items(w, Owenheal={"quests": self.FIN}, Owenfrost={"quests": self.FIN}, Owenblade={"quests": bat})
        self.run_one(w, lp, "c2", {}, can=can)
        self.assertEqual(([c[1] for c in live.calls if c[2] == "loot"][1:], lp.drops["100"]["_learn"]),
                         (["Owentank"], closed), "a quest for an item this kind never dropped: still closed")
        self.assertNotIn("reopened", lines(lp, "after")[-1])
        horn = [obj(2, 2001, 0, 3, "Kodo Horn")]
        party_items(w, Owenheal={"quests": self.FIN}, Owenfrost={"quests": self.FIN}, Owenblade={"quests": horn + bat})
        step(w, lp)                                          # read before the plan: the first looter's quest rule
        self.run_one(w, lp, "c3", {}, can=can)
        self.assertEqual([c[1] for c in live.calls if c[2] == "loot"][2:], ["Owenblade", "Owenheal", "Owenfrost"])
        a = lines(lp, "after")[-1]
        self.assertEqual((a["id"], a["reopened"], [x["rule"] for x in a["sent"]], a["learning"]),
                         ("c3", ["Owenblade:2:2001"], ["learn"] * 2, {"misses": 0, "of": 3}))
        self.assertEqual(a["sent"][0]["why"], "派 Owenheal：学习期（重开（有人接了新的收集任务），这种怪还没学到按人掉的东西，"
                                              "已连续 0/3 具没人拾到），他有没完成的收集任务")
        self.assertEqual(lp.drops["100"]["_learn"], {"misses": 1, "reopened": ["Owenblade:2:2001"]})
        for k in (4, 5):
            self.run_one(w, lp, f"c{k}", {}, can=can)
            self.assertNotIn("reopened", lines(lp, "after")[-1], "said once, where it reopened")
        self.assertEqual(lp.drops["100"]["_learn"],
                         {"misses": 3, "open": ["Owenblade:2:2001", "Owenblade:3:2002", "Owenfrost:1:2000",
                                                "Owenheal:1:2000"]})
        self.run_one(w, lp, "c6", {}, can=can)
        self.assertEqual(lines(lp, "after")[-1]["not_sent"][0]["why"], "不派：这种怪没有按人掉的东西（连续 3 具没人拾到，学习期已过）")
        self.assertEqual([c[1] for c in live.calls if c[2] == "loot"][-1:], ["Owenblade"], "closed again: nobody after")

    def test_a_reopening_is_written_at_once(self):
        """The reopening is in drops.json at once (_learn_reopen), not only at the run's end: here its only learner
        (Owenblade, the new quest for an item this kind has dropped) has no room, nobody tries the corpse, so _learn_end
        writes nothing."""
        w, live, lp = make(drops={"100": {"2001": {"per_person": False}, "_learn": {"misses": 3, "open": ["Owenheal:1:2000"]}}})
        party_items(w, Owenheal={"quests": [obj(1, 2000, 5, 5, "Murloc Fin")]},
                    Owenblade={"quests": [obj(2, 2001, 0, 3, "Kodo Horn")]})
        w.bags["Owenblade"]["free"] = 0
        warm(w, lp)
        self.run_one(w, lp, "c1", {}, can=("Owentank", "Owenblade"))
        self.assertEqual([(s["who"], s["why"]) for s in lines(lp, "skip")], [("Owenblade", "包满：跳过他这份（loot 不销毁物品）")])
        self.assertEqual(json.loads((w.root / "data" / "lootplus" / "drops.json").read_text(encoding="utf-8"))
                         ["100"]["_learn"], {"misses": 0, "reopened": ["Owenblade:2:2001"]})

    def test_a_per_person_item_found_then_only_who_needs_it(self):
        """Owenheal and Owenfrost both get a Murloc Fin from one corpse: per person (the drop table), the count of
        misses back to 0; on the next corpse only who still needs it goes (Owenfrost's quest full now: 5 / 5)."""
        fin = {"id": 2000, "name": "Murloc Fin", "count": 1}
        w, live, lp = make(drops={"100": {"_learn": {"misses": 2}}})
        party_items(w, Owenheal={"quests": self.FIN}, Owenfrost={"quests": self.FIN})
        warm(w, lp)
        self.run_one(w, lp, "c1", {"Owenheal": [fin], "Owenfrost": [fin]})
        self.assertEqual(lp.drops["100"], {"_learn": {"misses": 0}, "2000": {"per_person": True}})
        party_items(w, Owenheal={"quests": self.FIN}, Owenfrost={"quests": [obj(1, 2000, 5, 5, "Murloc Fin")]})
        self.run_one(w, lp, "c2", {"Owenheal": [fin]})
        self.assertEqual([c[1] for c in live.calls if c[2] == "loot"][3:], ["Owentank", "Owenheal"])
        a = lines(lp, "after")[-1]
        self.assertEqual(([(x["who"], x["rule"]) for x in a["sent"]], a["not_sent"], a.get("learning")),
                         ([("Owenheal", "per_person")], [{"who": "Owenfrost", "why": "不派：没有没完成的收集任务"}], None))
        self.assertEqual(a["sent"][0]["why"], "派 Owenheal：掉落表记着这种怪按人掉 Murloc Fin，他需要（Q1 1/5）")

    def test_the_live_runs_13_and_14(self):
        """12-10 #13 / #14 (Vampiric Duskbat 1554, Ravenous Darkhound 1549, each the first of its kind): Owenheal,
        Owenfrost and Owenblade had open collect objectives (Stranglethorn's, Q1387 ...), so in the learning period
        they are still sent, the first 3 corpses of each kind; from the 4th corpse of a kind on nobody after the
        first looter (before: all who saw can, every corpse)."""
        for misses, want in ((0, ["Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"]), (3, ["Owentank"])):
            w, live, lp = make(drops={"1554": {"6293": {"per_person": False}, "_learn": {"misses": misses}}})
            party_items(w, **{k: {"quests": self.FIN} for k in MEMBERS})
            warm(w, lp)
            w.corpse("c13", (0, 0.5, 0), entry=1554, name="Vampiric Duskbat",
                     after=("Owenlight", "Owenheal", "Owenfrost", "Owenblade"))
            n = started(w, lp)
            step(w, lp, 8)
            self.assertEqual(([c[1] for c in live.calls if c[2] == "loot"], lp.run_done(n)["how"]), (want, "done"),
                             misses)


if __name__ == "__main__":
    unittest.main()
