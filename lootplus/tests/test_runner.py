"""lootplus.runner (Looter) in the fake world of tests/world.py: the switches (3.5), the starts (3.1, 3.2), the stops
A / B (3.3), the yield signs (3.4), the backoff and the tick's budget (2.2), the escort in steps (3.7), the corpses
(3.6, 5.2), space and clearing (5.3, 5.4, 11.4), master loot (5.5), the logs (7.1). docs/design-loot-plus-20261209.md
section 9. python -m unittest discover -s lootplus/tests -t ."""
import json
import unittest
from unittest import mock

from longmove.live import GameError
from lootplus import config
from lootplus.tests.world import MEMBERS, calm, lines, make, set_cfg, step

GENERIC = {"started", "stopped", "exit", "interrupted", "round_error", "summary"}


def loot(*items, gold=0, remaining=(), master=()):
    return {"gold": gold, "items": [dict(i) for i in items], "remaining": [dict(r) for r in remaining],
            "master_loot": [dict(m) for m in master]}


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

    def test_iron_rule_caps_clearing_and_rare_bop_even_when_configured_live(self):
        """11.4: parts.clear / parts.gear live: destroy and a rare+ bind-on-pickup hand-out still dryrun, the reason
        in the config line; green hand-outs and ordinary loot are not capped."""
        w, live, lp = make({"parts": {"loot": "live", "clear": "live", "gear": "live"}})
        lv = lp.levels()
        self.assertEqual(lv["clear"], {"level": "dryrun", "capped": config.IRREVERSIBLE_REASON})
        self.assertEqual(lv["gear_bop_rare"], {"level": "dryrun", "capped": config.IRREVERSIBLE_REASON})
        self.assertEqual((lv["gear"], lv["loot"]), ({"level": "live"}, {"level": "live"}))
        self.assertEqual(lines(lp, "config")[0]["levels"]["clear"]["capped"], config.IRREVERSIBLE_REASON)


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
        self.assertIn("Owentank 37 铜、Murloc Eye x2", s)
        self.assertIn("Owenheal Murloc Head（Q559 4→5/10）", s)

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
    def test_full_bags_a_dry_clearing_and_another_first_looter(self):
        """5.3 / 11.4 (Supervisor msg_bba252347100: switch before clearing): the nearest first looter (Owenlight) has
        no room, Owentank's room is not known (his bag read too old: no clearing either): Owentank loots it,
        nothing is cleared. Nobody who sees can has room (both full): clearing for the one picked (Owenlight, the
        nearest), dryrun under the cap (parts.clear live): destroy lines with dry_run and the reason, no slot
        counted, and the corpse is given up (a dry clearing frees nothing)."""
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
            d = lines(lp, "destroy")
            self.assertEqual([c[1:3] for c in live.calls if c[2] == "destroy_item"], [])
            self.assertEqual(lp.run_done(n)["how"], "done")
            if tank == "unknown":
                self.assertEqual(d, [], "switch before clearing: no clearing at all")
                self.assertEqual([t["who"] for t in lines(lp, "start")[0]["tasks"]], ["Owentank"])
                self.assertEqual([c[1] for c in live.calls if c[2] == "loot"], ["Owentank"])
                continue
            self.assertEqual([(x["id"], x["dry_run"], x["capped"], x["counted"], x["from"], x["slot"]) for x in d],
                             [(878, True, config.IRREVERSIBLE_REASON, True, "backpack", 4)])
            self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "inventory")],
                             "nobody with room: the corpse is not looted (his bags read for the plan)")
            self.assertIn("包满，清理只演练：没有空格够的人能捡", [s["why"] for s in lines(lp, "skip")])
            self.assertIn("清理 Owenlight（只演练：铁律未改）：会删 Fist-sized Spinneret x3（灰）",
                          lp.run_done(n)["summary"])

    def test_live_clearing_once_the_cap_is_lifted(self):
        """5.4 live (a test lifts the cap): the five quest logs within 120 s, his inventory, then per stack the
        check read and destroy_item in the same tick, never an id alone; backoff: not started (skip backoff)."""
        with mock.patch.object(config, "IRREVERSIBLE_CAP", "live"):
            w, live, lp = make({"parts": {"loot": "live", "clear": "live", "gear": "dryrun"}})
            party_items(w)
            w.bags["Owenlight"]["free"] = 0
            inv = {"slots_free": 0, "slots_total": 54,
                   "items": [{"id": 878, "name": "Fist-sized Spinneret", "count": 3, "quality": 0,
                              "container": "backpack", "slot": 4}, {"id": 6948, "count": 1, "quality": 1,
                                                                    "container": "backpack", "slot": 0}],
                   "containers": [{"container": c, "id": 5573, "size": 8, "free": 0}
                                  for c in ("bag1", "bag2", "bag3", "bag4")]}
            inv["items"].append({"id": 990008, "count": 1, "quality": 0, "container": "bag1", "slot": 2})
            w.replies[("Owenlight", "inventory")] = [inv, inv, inv]
            w.replies[("Owenlight", "destroy_item")] = [{"ok": True, "item": 990008}, {"ok": True, "item": 878}]
            w.corpse("c1", (0, 6, 0), can=("Owenlight",))
            warm(w, lp)
            n = started(w, lp)
            step(w, lp, 6)
            tools = [c[2] for c in live.calls if c[1] == "Owenlight"]
            self.assertEqual(tools, ["inventory", "destroy_item", "inventory", "destroy_item", "move_to", "loot"],
                             "each stack: the check read and destroy_item in one tick; then the loot")
            ticks = [c[0] for c in live.calls if c[1] == "Owenlight"]
            self.assertEqual((ticks[0] == ticks[1], ticks[2] == ticks[3], ticks[1] < ticks[2]), (True, True, True))
            de = [c[3] for c in live.calls if c[2] == "destroy_item"]
            self.assertEqual(de, [{"item": 990008, "from": "bag1", "slot": 2}, {"item": 878, "from": "backpack", "slot": 4}])
            self.assertEqual(len(lines(lp, "destroy")), 2)
            self.assertEqual(lp.run_done(n)["how"], "done")
            self.assertEqual(lp.stats["dry_reads"], {}, "a live clearing's reads are no dry run's")
            w, live, lp = make({"parts": {"loot": "live", "clear": "live", "gear": "dryrun"}})
            party_items(w)
            w.bags["Owenlight"]["free"] = 0
            w.backoff = 3.0
            w.corpse("c1", (0, 6, 0), can=("Owenlight",))
            warm(w, lp)
            started(w, lp)
            step(w, lp, 2)
            self.assertEqual([c for c in live.calls if c[2] in ("inventory", "destroy_item", "quest_log")], [])
            self.assertTrue(any(x.get("key") == "backoff" for x in lines(lp, "skip")))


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

    def test_live_clearing_ends_on_a_deferred_destroy_quests_unread_slot_changed_and_backoff(self):
        """5.4 live (the cap lifted in the test): destroy Deferred after its check -> the clearing ends (backoff), the
        destroy not sent; a quest log that cannot be read -> nothing (quests_unread); the check read showing another
        item at that slot -> slot_changed, that stack kept; the backoff starting mid-way -> it ends (backoff)."""
        from longmove.live import Deferred
        two = [{"id": 878, "count": 3, "quality": 0, "container": "backpack", "slot": 4},
               {"id": 990008, "count": 1, "quality": 0, "container": "bag1", "slot": 2}]

        def inv(items):
            return {"slots_free": 0, "slots_total": 54, "items": items,
                    "containers": [{"container": c, "id": 5573, "size": 8, "free": 0}
                                   for c in ("bag1", "bag2", "bag3", "bag4")]}
        want = {"deferred": (["inventory"], "backoff", 0), "unread": (["inventory", "quest_log"], "quests_unread", 0),
                "slot": (["inventory", "destroy_item", "inventory"], "slot_changed", 1),
                "backoff_mid": (["inventory", "destroy_item"], "backoff", 1)}
        with mock.patch.object(config, "IRREVERSIBLE_CAP", "live"):
            for case, (tools, key, destroyed) in want.items():
                w, live, lp = make({"parts": {"loot": "live", "clear": "live", "gear": "dryrun"}})
                party_items(w)
                w.bags["Owenlight"]["free"] = 0
                w.corpse("c1", (0, 6, 0), can=("Owenlight",))
                moved = [dict(two[0], id=2251), two[1]]                      # slot 4 holds another item now
                w.replies[("Owenlight", "inventory")] = [inv(two), inv(moved if case == "slot" else two)]
                w.replies[("Owenlight", "destroy_item")] = (
                    [Deferred("Owenlight", "destroy_item", "pace", 3.0)] if case == "deferred"
                    else [{"ok": True, "item": 990008}, {"ok": True, "item": 878}])
                warm(w, lp)
                if case == "unread":
                    p = w.root / "data" / "party_items.json"
                    d = json.loads(p.read_text(encoding="utf-8"))
                    d["members"]["Owenfrost"]["quests"]["t"] -= 500
                    p.write_text(json.dumps(d), encoding="utf-8")
                    w.replies[("Owenfrost", "quest_log")] = [GameError("quest_log: timeout", lost=True)]
                started(w, lp)
                step(w, lp, 2)
                if case == "backoff_mid":
                    w.backoff = 3.0
                step(w, lp, 2)
                self.assertEqual([c[2] for c in live.calls if c[2] in ("inventory", "destroy_item", "quest_log")],
                                 tools, case)
                self.assertIn(key, [x.get("key") for x in lines(lp, "skip")], case)
                self.assertEqual(len([x for x in lines(lp, "destroy") if not x.get("dry_run")]), destroyed, case)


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
        bags: Owenheal (most room, then the order) loots it."""
        w, live, lp = make()
        w.bags["Owenheal"]["free"] = 12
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
        self.assertIn("Owenheal Murloc Head（Q559 4→5/10）", lp.run_done(n)["summary"])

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

    def test_clearing_looks_at_its_level_again_right_before_destroy(self):
        """Item 13 (the cap lifted in the test): parts.clear lowered between two stacks: the check read of the
        second, then no destroy_item (skip key level)."""
        inv = {"slots_free": 0, "slots_total": 54,
               "items": [{"id": 878, "count": 3, "quality": 0, "container": "backpack", "slot": 4},
                         {"id": 990008, "count": 1, "quality": 0, "container": "bag1", "slot": 2}],
               "containers": [{"container": c, "id": 5573, "size": 8, "free": 0} for c in ("bag1", "bag2", "bag3", "bag4")]}
        with mock.patch.object(config, "IRREVERSIBLE_CAP", "live"):
            w, live, lp = make({"parts": {"loot": "live", "clear": "live", "gear": "dryrun"}})
            party_items(w)
            w.bags["Owenlight"]["free"] = 0
            w.replies[("Owenlight", "inventory")] = [inv, inv, inv]
            w.replies[("Owenlight", "destroy_item")] = [{"ok": True, "item": 990008}, {"ok": True, "item": 878}]
            w.corpse("c1", (0, 6, 0), can=("Owenlight",))
            warm(w, lp)
            started(w, lp)
            step(w, lp, 2)
            set_cfg(w, lp, parts={"loot": "live", "clear": "dryrun", "gear": "dryrun"})
            step(w, lp, 2)
        self.assertEqual([c[2] for c in live.calls if c[2] in ("inventory", "destroy_item")],
                         ["inventory", "destroy_item", "inventory"])
        self.assertIn("level", [x.get("key") for x in lines(lp, "skip")])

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
        """Free for all (config): the first looter is not Owentank but the nearest tank side member with room who
        sees can (Owenlight); Owentank's bags are not cleared (no destroy line, live run and the 1a dry run); the
        start line's method is free_for_all from the config."""
        for mode in ("live", "dryrun"):
            w, live, lp = self.stv({"mode": mode, "auto": mode == "dryrun"})
            warm(w, lp)
            if mode == "live":
                n = started(w, lp)
                step(w, lp, 3)
                self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "loot")])
                self.assertEqual(lp.run_done(n)["how"], "done")
            else:
                calm(w, lp, 8)
                self.assertEqual(live.calls, [])
                self.assertEqual([(x["who"], x["rule"]) for x in lines(lp, "corpse")], [("Owenlight", "nearest")])
            start = lines(lp, "start")[0]
            self.assertEqual((start["method"], start["method_from"], start["method_place"]),
                             ("free_for_all", "config", "continent"), mode)
            self.assertEqual([(t["who"], t["rule"]) for t in start["tasks"]], [("Owenlight", "nearest")], mode)
            self.assertEqual(lines(lp, "destroy"), [], f"{mode}: Owentank's bags are not cleared")
            self.assertFalse([s for s in lines(lp, "skip") if s.get("who") == "Owentank"], mode)

    def test_stv_on_master_loot_the_owner_is_first_and_cleared_for(self):
        """The same corpse with master loot configured where the main is: the corpse is the master looter's
        (Owentank, the config's; review-lootplus-1b item 2), he is the first looter, the slots are cleared for him
        alone (a dry run under the cap) and nobody else loots it; the start line names him."""
        w, live, lp = self.stv({"loot_method": {"continent": "master"}})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 3)
        start = lines(lp, "start")[0]
        self.assertEqual((start["method"], start["master_looter"], [(t["who"], t["rule"]) for t in start["tasks"]]),
                         ("master", "Owentank", [("Owentank", "master")]))
        self.assertEqual([(x["who"], x["id"], x["dry_run"], x["read"]) for x in lines(lp, "destroy")],
                         [("Owentank", 878, True, True)])
        self.assertEqual([c[1:3] for c in live.calls], [("Owentank", "inventory")],
                         "msg_37f4bd51eda8 item 3: his bags read first (the quest logs are fresh), no loot")
        self.assertIn("包满，清理只演练：尸体归 Owentank", [s["why"] for s in lines(lp, "skip")])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_the_room_gone_at_the_corpse_another_one_with_room_loots_it(self):
        """5.3 (switch before clearing) at the corpse: Owenlight had 2 free at the plan, his first corpse gave him a
        new item (1 left): his second corpse goes to Owenblade (sees can, room), no clearing planned for him (the
        dry run would have listed his gray spinneret)."""
        w, live, lp = make()
        w.bags["Owenlight"]["free"] = 2
        w.bags["Owentank"]["free"] = 0
        party_items(w, Owenlight={"inventory": [{"id": 878, "name": "Fist-sized Spinneret", "count": 3, "quality": 0,
                                                 "container": "backpack", "slot": 4}]})
        w.corpse("c1", (2, 1, 0), loot={"Owenlight": loot(dict(self.LINEN, reason=None))})
        w.corpse("c2", (3, 0, 0))
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual([t["who"] for t in lines(lp, "start")[0]["tasks"]], ["Owenlight", "Owenlight"])
        step(w, lp, 4)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "loot"), ("Owenblade", "loot")])
        self.assertIn("包满：换成 Owenblade（先换人再清理）", [s["why"] for s in lines(lp, "skip") if s.get("who") == "Owenlight"])
        self.assertEqual(lines(lp, "destroy"), [])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_the_plan_counts_what_loot_plus_made_him_take(self):
        """5.3: the plan's free slots are the runner's (the record's minus what loot+ made him take since that bag
        read): a second run right after the first does not pick Owenlight (2 free by the record, 1 now)."""
        w, live, lp = make({"auto": False})
        w.bags["Owenlight"]["free"] = 2
        w.corpse("c1", (2, 1, 0), can=("Owenlight",), loot={"Owenlight": loot(dict(self.LINEN, reason=None))})
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 3)
        self.assertEqual(lp.run_done(n)["how"], "done")
        w.corpse("c3", (3, 0, 0), can=("Owenlight", "Owenblade"))
        step(w, lp)
        started(w, lp)
        self.assertEqual([(t["corpse"], t["who"]) for t in lines(lp, "start")[-1]["tasks"]], [("c3", "Owenblade")])
        # review-lootplus-1b item 3: the start line's free is what the plan used (the runner's count), not the read
        self.assertEqual([s["free"]["Owenlight"] for s in lines(lp, "start")], [2, 1])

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
        2); c0 gives him Linen (1 left), so at c1 he is switched to Owenlight (switch before clearing); Owenlight's
        loot fails: c1 goes to a third one who sees can (Owenheal), it is not closed as Owentank's."""
        w, live, lp = make()
        w.bags["Owentank"]["free"] = 2
        w.corpse("c0", (0, 0.3, 0), can=("Owentank",), loot={"Owentank": loot(self.LINEN)})
        w.corpse("c1", (-0.8, 0, 0), can=("Owentank", "Owenlight", "Owenheal"), owner="Owentank")
        w.replies[("Owenlight", "loot")] = [GameError("loot: it is locked")]
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual([(t["corpse"], t["who"]) for t in lines(lp, "start")[0]["tasks"]],
                         [("c0", "Owentank"), ("c1", "Owentank")])
        step(w, lp, 4)
        self.assertEqual([(c[1], c[3].get("target")) for c in live.calls if c[2] == "loot"],
                         [("Owentank", "c0"), ("Owenlight", "c1"), ("Owenheal", "c1")])
        self.assertIn("包满：换成 Owenlight（先换人再清理）", [s["why"] for s in lines(lp, "skip") if s.get("who") == "Owentank"])
        self.assertFalse([s for s in lines(lp, "skip") if "尸体归" in s["why"]])
        self.assertEqual(lp.run_done(n)["how"], "done")
        self.assertIn("c1", lp.run_done(n)["looted"])

    def test_x8_the_switch_counts_what_loot_plus_made_the_candidate_take(self):
        """Review item 4 (X8): free for all; Owentank (2 free) and Owenlight (2 free) each loot a corpse that gives
        them Linen (1 left each, by the runner's count; the record still says 2). At c1 Owentank is switched: not to
        Owenlight (2 by the record, 1 now), to Owenheal (room): one switch, Owenlight never switched to."""
        w, live, lp = make()
        w.bags["Owentank"]["free"] = 2
        w.bags["Owenlight"]["free"] = 2
        w.corpse("c0", (0, 0.3, 0), can=("Owentank",), loot={"Owentank": loot(self.LINEN)})
        w.corpse("c9", (2, 0.3, 0), can=("Owenlight",), loot={"Owenlight": loot(self.LINEN)})
        w.corpse("c1", (-0.8, 0, 0), can=("Owentank", "Owenlight", "Owenheal"))
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual([(t["corpse"], t["who"]) for t in lines(lp, "start")[0]["tasks"]],
                         [("c0", "Owentank"), ("c1", "Owentank"), ("c9", "Owenlight")])
        step(w, lp, 4)
        self.assertEqual([(c[1], c[3].get("target")) for c in live.calls if c[2] == "loot"],
                         [("Owentank", "c0"), ("Owenlight", "c9"), ("Owenheal", "c1")])
        self.assertEqual([(s["who"], s["why"]) for s in lines(lp, "skip")],
                         [("Owentank", "包满：换成 Owenheal（先换人再清理）")])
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
    automatic run's start (item 2, the 1a run 1 at 13:25:23.06); a clearing reads his bags first, then the quest logs
    not read within quest_fresh_s, and plans from what it read, a dry run too (item 3)."""

    SPINNERET = {"id": 878, "name": "Fist-sized Spinneret", "count": 3, "quality": 0, "container": "backpack",
                 "slot": 4}
    # the loot tool's answer (logs/longmove.jsonl 2026-12-09T02:42:01, Owenfrost on Cursed Marine: ok, a note only)
    NOTHING = {"gold": 0, "items": [], "remaining": [], "all_stored": True, "note": "nothing to loot"}
    CLEAR = {"parts": {"loot": "live", "clear": "live", "gear": "dryrun"}}     # clearing capped at dryrun

    @staticmethod
    def age_quests(w, who, s):
        """The collector's quest reads of these members s seconds older (data/party_items.json)."""
        p = w.root / "data" / "party_items.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        for k in who:
            d["members"][k]["quests"]["t"] -= s
        p.write_text(json.dumps(d), encoding="utf-8")

    def full(self, cfg=None, **inv):
        """Owenlight with no room is the only one who sees c1's can; inv: what his fresh inventory read answers."""
        w, live, lp = make(dict(self.CLEAR, **(cfg or {})))
        party_items(w, Owenlight={"inventory": [self.SPINNERET]})
        if "slot" in inv:
            w.inv_items["Owenlight"] = [dict(self.SPINNERET, slot=inv["slot"])]
        w.bags["Owenlight"]["free"] = 0
        w.corpse("c1", (2, 1, 0), can=("Owenlight",))
        return w, live, lp

    # --- item 1 (review-lootplus-1b-postapproval item 1: the answer ends the corpse for the one who answered)
    def test_the_first_looter_s_nothing_to_loot_is_an_empty_reply(self):
        """Item 1: Owenlight's loot answers "nothing to loot" (the tool's reply with that note, an error "already
        looted", a bare text): an empty reply, no error, no other first looter tried. Owenblade still sees its can:
        with his needs known to be empty he is not sent (a switch would send him), with them not known he goes for
        his own share as after any loot (5.2). run_done names c1 looted, it is in the done set."""
        for ans in (self.NOTHING, GameError("loot: ERR corpse already looted"), "nothing to loot"):
            for known, calls in ((True, [("Owenlight", "loot")]),
                                 (False, [("Owenlight", "loot"), ("Owenblade", "loot")])):
                k = (ans, known)
                w, live, lp = make()
                if known:
                    party_items(w)                       # everyone's quest log read: no needs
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
        self.assertEqual([(t["who"], t["rule"]) for t in lines(lp, "start")[0]["tasks"]], [("Owenlight", "nearest")])
        step(w, lp, 8)
        self.assertEqual([c[1:3] for c in live.calls if c[2] in ("loot", "move_to")],
                         [("Owenlight", "loot"), ("Owenheal", "move_to"), ("Owenheal", "loot")])
        self.assertEqual([(x["who"], x.get("nothing")) for x in lines(lp, "corpse")],
                         [("Owenlight", True), ("Owenheal", None)])
        self.assertIn("Owenheal Murloc Fin（Q1 1→2/5）", lp.run_done(n)["summary"])
        self.assertEqual((lines(lp, "error"), lp.errors, lp.run_done(n)["how"]), ([], 0, "done"))

    def test_a_later_looter_s_nothing_to_loot_ends_only_his_share(self):
        """Item 1 for a later looter: Owenblade loots c1 first; Owenheal and Owenfrost still see its can (their own
        share), Owenheal's loot answers "nothing to loot": that ends his share only (not sent again), Owenfrost still
        loots his in the same tick; no error."""
        w, live, lp = make()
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
        for reply, want in ((dict(loot(gold=37), note="nothing to loot"), {"gold": 37}),
                            (dict(loot(eye), note="nothing to loot"), {"items": [eye]}),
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

    # --- item 3
    def test_a_dry_clearing_reads_his_bags_then_the_old_quest_logs_and_plans_from_them(self):
        """Item 3 (parts.clear live under the iron rule's cap: dryrun): his bags are read first (the spinneret is at
        slot 7 now, the collector's read says 4), then the quest logs older than quest_fresh_s (Owenheal's,
        Owenfrost's; the collector read the other three seconds ago: not again); the dry plan is made from these
        (slot 7; every input fresh: counted, no stale input) and the corpse is given up as before; nothing
        destroyed, nothing looted; the reads in stats dry_reads and the hourly stats line."""
        w, live, lp = self.full(slot=7)
        self.age_quests(w, ("Owenheal", "Owenfrost"), 500)
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 3)
        self.assertEqual([c[1:3] for c in live.calls],
                         [("Owenlight", "inventory"), ("Owenheal", "quest_log"), ("Owenfrost", "quest_log")])
        self.assertEqual([(x["id"], x["slot"], x["dry_run"], x["read"], x["counted"], x.get("stale_inputs"))
                          for x in lines(lp, "destroy")], [(878, 7, True, True, True, None)])
        self.assertIn("包满，清理只演练：没有空格够的人能捡", [s["why"] for s in lines(lp, "skip")])
        self.assertEqual(lp.run_done(n)["how"], "done")
        self.assertEqual(lp.stats["dry_reads"], {"inventory": 1, "quest_log": 2})
        w.t += 3600
        lp.tick()
        self.assertEqual(lines(lp, "stats")[-1]["dry_reads"], {"inventory": 1, "quest_log": 2})

    def test_one_clearing_at_a_time_and_a_quest_log_read_within_120_s_is_not_read_again(self):
        """Item 3: Owenlight (c1) and Owenblade (c2) both without room, each the only one who sees his corpse's can:
        one clearing at a time (Owenblade's after Owenlight's), each one's bags read; Owenheal's old quest log is read
        for Owenlight's clearing and not again for Owenblade's (loot+'s own read counts as the collector's)."""
        w, live, lp = self.full()
        party_items(w, Owenlight={"inventory": [self.SPINNERET]},
                    Owenblade={"inventory": [dict(self.SPINNERET, slot=5)]})
        self.age_quests(w, ("Owenheal",), 500)
        w.bags["Owenblade"]["free"] = 0
        w.corpse("c2", (1, 3, 0), can=("Owenblade",))
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 5)
        self.assertEqual([c[1:3] for c in live.calls],
                         [("Owenlight", "inventory"), ("Owenheal", "quest_log"), ("Owenblade", "inventory")])
        self.assertEqual([(x["who"], x["slot"]) for x in lines(lp, "destroy")], [("Owenlight", 4), ("Owenblade", 5)])
        self.assertEqual(lp.stats["dry_reads"], {"inventory": 2, "quest_log": 1})
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_the_reads_never_wait_and_a_busy_one_is_read_again_later(self):
        """Item 3 / 2.2: his inventory read Deferred (his lock): not sent, a later tick; Owenheal's quest_log refused
        as busy ("ERR server busy") twice: sent again at the next two ticks, then read, the plan follows. Refused
        more than CLEAR_BUSY_TRIES (3) times: nothing (fail closed: quests_unread), the corpse given up."""
        from longmove.live import Deferred
        for busy, planned in ((2, True), (4, False)):
            w, live, lp = self.full()
            self.age_quests(w, ("Owenheal",), 500)
            w.replies[("Owenlight", "inventory")] = [Deferred("Owenlight", "inventory", "lock")]
            w.replies[("Owenheal", "quest_log")] = [GameError("quest_log: ERR server busy")] * busy
            warm(w, lp)
            n = started(w, lp)
            step(w, lp, 8)
            ql = [c[0] for c in live.calls if c[2] == "quest_log"]
            self.assertEqual(len([c for c in live.calls if c[2] == "inventory"]), 1, busy)
            self.assertEqual(lp.stats["deferred"], 1, busy)
            self.assertEqual(len(ql), min(busy, 3) + 1, busy)
            self.assertEqual(len(set(ql)), len(ql), "one send a tick")
            self.assertEqual(len(lines(lp, "destroy")), 1 if planned else 0, busy)
            self.assertEqual("quests_unread" in [x.get("key") for x in lines(lp, "skip")], not planned, busy)
            self.assertIn("包满，清理只演练：没有空格够的人能捡", [s["why"] for s in lines(lp, "skip")], busy)
            self.assertEqual(lp.run_done(n)["how"], "done", busy)
            self.assertEqual([c for c in live.calls if c[2] == "loot"], [], busy)

    def test_no_reads_in_the_backoff_nor_in_a_dry_run_of_the_whole_run(self):
        """Item 3: the collector backs off: a dry clearing reads nothing (退避中不清理, key backoff), the corpse is given
        up; mode dryrun (1a: the whole run a plan, zero calls): the dry clearing plans from data/party_items.json
        without a read (read null)."""
        w, live, lp = self.full()
        warm(w, lp)
        n = started(w, lp)
        w.backoff = 3.0
        step(w, lp, 3)
        self.assertEqual(live.calls, [])
        self.assertIn(("backoff", True), [(x.get("key"), x.get("dry_run")) for x in lines(lp, "skip")])
        self.assertIn("包满，清理只演练：没有空格够的人能捡", [s["why"] for s in lines(lp, "skip")])
        self.assertEqual(lines(lp, "destroy"), [])
        self.assertEqual(lp.run_done(n)["how"], "done")
        w, live, lp = self.full({"mode": "dryrun", "auto": False}, slot=7)
        warm(w, lp)
        calm(w, lp, 7)
        step(w, lp, 3)
        self.assertEqual(live.calls, [])
        self.assertEqual([(x["slot"], x.get("read")) for x in lines(lp, "destroy")], [(4, None)])

    def test_a_clearing_whose_task_is_gone_reads_nothing_more(self):
        """Item 3: his inventory read is Deferred twice, he dies meanwhile (his task dropped): the clearing ends with
        no read and no plan."""
        from longmove.live import Deferred
        w, live, lp = self.full()
        w.replies[("Owenlight", "inventory")] = [Deferred("Owenlight", "inventory", "lock")] * 2
        warm(w, lp)
        started(w, lp)
        step(w, lp, 2)
        w.life["Owenlight"] = "dead"
        step(w, lp, 3)
        self.assertEqual([c for c in live.calls if c[1] == "Owenlight"], [])
        self.assertEqual(lines(lp, "destroy"), [])
        self.assertIsNone(lp.run)

    # --- review-lootplus-1b-postapproval items 3-5: the clearing's reads
    def test_four_busy_quest_logs_in_one_tick_each_keep_their_resends(self):
        """Item 3 (review-lootplus-1b-postapproval item 3, the review's probe P6): every quest log older than
        quest_fresh_s; the server answers busy to the first quest_log of Owentank, Owenlight, Owenheal and Owenfrost,
        all in one tick. Each read has its own CLEAR_BUSY_TRIES (a burst does not spend them at once): the four are
        sent again at the next tick and read, the dry plan follows (no quests_unread)."""
        w, live, lp = self.full()
        self.age_quests(w, MEMBERS, 300)
        for k in MEMBERS[:4]:
            w.replies[(k, "quest_log")] = [GameError("quest_log: ERR server busy (sidecar)")]
        warm(w, lp)
        n = started(w, lp)
        ticks = []
        for _ in range(5):
            k0 = len(live.calls)
            step(w, lp)
            ticks.append([c[1] for c in live.calls[k0:] if c[2] == "quest_log"])
        self.assertEqual([t for t in ticks if t], [list(MEMBERS), list(MEMBERS[:4])])
        self.assertNotIn("quests_unread", [x.get("key") for x in lines(lp, "skip")])
        self.assertEqual([(x["who"], x["read"]) for x in lines(lp, "destroy")], [("Owenlight", True)])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_a_bags_reply_without_slot_counts_or_an_error_fails_closed(self):
        """Item 3's bags read (review-lootplus-1b-postapproval item 4, the review's probe P7, mutant Y1): his
        inventory read answers without slot counts (a dict without them, a bare text) or with an error: nothing is
        planned from data/party_items.json's old bags: no destroy line, the clearing ends (inv_unread, the dry run's
        skip line says why), no quest log is read, the corpse is given up as before."""
        for ans, why in (({"items": []}, "背包读不到：回复里没有格子数（{'items': []}）"),
                         ("inventory: 54 slots", "背包读不到：回复里没有格子数（inventory: 54 slots）"),
                         (GameError("inventory: ERR bags locked"), "背包读不到：inventory: ERR bags locked")):
            w, live, lp = self.full()
            self.age_quests(w, MEMBERS, 500)
            w.replies[("Owenlight", "inventory")] = [ans]
            warm(w, lp)
            n = started(w, lp)
            step(w, lp, 4)
            self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "inventory")], ans)
            self.assertEqual(lines(lp, "destroy"), [], ans)
            self.assertIn((why, "inv_unread", True),
                          [(x["why"], x.get("key"), x.get("dry_run")) for x in lines(lp, "skip")], ans)
            self.assertIn("包满，清理只演练：没有空格够的人能捡", [s["why"] for s in lines(lp, "skip")], ans)
            self.assertEqual(lp.run_done(n)["how"], "done", ans)

    def test_a_later_looter_s_dry_clearing_skips_his_share_only(self):
        """Item 3 for a later looter (the review's mutant Y7): Owentank loots c1 first; Owenlight (no room) and
        Owenblade (9 yd off) still see its can and need its Murloc Fin. Owenlight's dry clearing reads his bags and
        skips his own share ("包满，清理只演练"); the corpse stays open: Owenblade walks there and loots his."""
        fin = [obj(1, 2000, 1, 5, "Murloc Fin")]
        pos = {"Owentank": (0, 0, 0), "Owenlight": (2, 0, 0), "Owenheal": (-3, 0, 0), "Owenfrost": (-3, 2, 0),
               "Owenblade": (10, 1, 0)}
        w, live, lp = make(self.CLEAR, positions=pos)
        party_items(w, Owenlight={"inventory": [self.SPINNERET], "quests": fin}, Owenblade={"quests": fin})
        w.bags["Owenlight"]["free"] = 0
        w.corpse("c1", (1, 1, 0), can=("Owentank", "Owenlight", "Owenblade"), after=("Owenlight", "Owenblade"))
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 6)
        self.assertEqual([c[1:3] for c in live.calls if c[2] in ("loot", "inventory")],
                         [("Owentank", "loot"), ("Owenlight", "inventory"), ("Owenblade", "loot")])
        self.assertEqual([(x["who"], x["dry_run"]) for x in lines(lp, "destroy")], [("Owenlight", True)])
        self.assertEqual([s["why"] for s in lines(lp, "skip") if s.get("who") == "Owenlight" and not s.get("key")],
                         ["包满，清理只演练"])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_a_member_s_bags_are_read_for_one_dry_clearing_a_run(self):
        """Item 3 (the review's mutant Y8): Owenlight without room is the only one who sees the can of c1 and of c2:
        his dry clearing for c1 reads his bags and plans; for c2 nothing is read again (one dry plan a member a run)
        and the corpse is given up at once."""
        w, live, lp = self.full()
        w.corpse("c2", (2, 3, 0), can=("Owenlight",))
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 6)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "inventory")])
        self.assertEqual(len(lines(lp, "destroy")), 1)
        self.assertEqual(sorted(s["id"] for s in lines(lp, "skip")
                                if s.get("why") == "包满，清理只演练：没有空格够的人能捡"), ["c1", "c2"])
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_a_quest_log_200_s_old_is_read_again(self):
        """Item 3 (the review's mutant Y9): quest_fresh_s (120 s) is the window: Owenheal's quest read 200 s ago is
        read again, Owenfrost's 100 s ago is not."""
        w, live, lp = self.full()
        self.age_quests(w, ("Owenheal",), 200)
        self.age_quests(w, ("Owenfrost",), 100)
        warm(w, lp)
        started(w, lp)
        step(w, lp, 3)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "inventory"), ("Owenheal", "quest_log")])
        self.assertEqual(len(lines(lp, "destroy")), 1)

    def test_a_quest_log_error_that_is_not_busy_fails_closed_at_once(self):
        """Item 3 (the review's mutant Y14): Owenheal's old quest log answers an error that is not busy: not sent
        again, the clearing ends in that tick (quests_unread), nothing planned, the corpse given up."""
        w, live, lp = self.full()
        self.age_quests(w, ("Owenheal",), 500)
        w.replies[("Owenheal", "quest_log")] = [GameError("quest_log: ERR no such player")] * 4
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 6)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "inventory"), ("Owenheal", "quest_log")])
        self.assertIn(("quests_unread", True), [(x.get("key"), x.get("dry_run")) for x in lines(lp, "skip")])
        self.assertEqual(lines(lp, "destroy"), [])
        self.assertEqual(lp.run_done(n)["how"], "done")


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
        self.assertEqual((st["status"], st["mode"], st["levels"]["clear"]["level"]), ("idle", "live", "dryrun"))
        self.assertEqual(make({"mode": "off"})[2].state()["status"], "off")


if __name__ == "__main__":
    unittest.main()
