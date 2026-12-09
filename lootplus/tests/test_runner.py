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
        w, live, lp = make()
        c = w.corpse("c1", (0, 20, 0), can=(), owner="Owenlight")   # his by the owner rule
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
        self.assertEqual(lp.run_done(n), {"how": "nodata", "summary": lp.run_done(n)["summary"]})
        self.assertIn("采集器没有给尸体数据", lp.run_done(n)["summary"])

    def test_an_old_collector_falls_back_on_the_sightings(self):
        w, live, lp = make()
        w.corpse_view = {n: None for n in MEMBERS}       # no key at all
        w.sightings = [{"id": "c9", "entry": 100, "pos": [6, 0, 0], "map": 0, "viewer": "Owenblade",
                        "state": {"name": "Wolf", "can": ["loot"], "looted": False}}]
        w.corpse("c9", (6, 0, 0), can=("Owenblade",))
        warm(w, lp)
        n = started(w, lp)
        self.assertEqual(lines(lp, "start")[0]["corpses_from"], "sightings")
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
        """5.3 / 11.4: the first looter has no room; clearing is dryrun under the cap (parts.clear live): destroy
        lines with dry_run and the reason, no slot counted; another first looter goes (Owentank: his bag read too
        old, so not known: he is tried second and goes)."""
        w, live, lp = make({"parts": {"loot": "live", "clear": "live", "gear": "dryrun"}})
        w.bags["Owentank"]["age_s"] = 900
        party_items(w, Owenlight={"inventory": [{"id": 878, "name": "Fist-sized Spinneret", "count": 3, "quality": 0,
                                                 "container": "backpack", "slot": 4}]})
        w.bags["Owenlight"]["free"] = 0
        w.corpse("c1", (2, 1, 0), can=("Owenlight", "Owentank"))
        warm(w, lp)
        n = started(w, lp)
        step(w, lp, 3)
        d = lines(lp, "destroy")
        self.assertEqual([(x["id"], x["dry_run"], x["capped"], x["counted"], x["from"], x["slot"]) for x in d],
                         [(878, True, config.IRREVERSIBLE_REASON, True, "backpack", 4)])
        self.assertEqual([c[1:3] for c in live.calls if c[2] == "destroy_item"], [])
        self.assertEqual([c[1] for c in live.calls if c[2] == "loot"], ["Owentank"])
        self.assertEqual(lp.run_done(n)["how"], "done")
        self.assertIn("清理 Owenlight（只演练：铁律未改）：会删 Fist-sized Spinneret x3（灰）", lp.run_done(n)["summary"])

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
        not to Owentank); Gold-flecked Gloves (green) goes out with loot_assign to who 5.5 picks."""
        w, live, lp = make({"parts": {"loot": "live", "clear": "dryrun", "gear": "live"}})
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
        self.assertEqual((assigns[0]["item"], assigns[0]["target"]), (1, "c1"))
        self.assertEqual([x["item"] for x in lines(lp, "manual")], [5201])
        self.assertEqual((lines(lp, "assign")[0]["to"], assigns[0]["player"]), ("Owenlight", "Owenlight"))
        self.assertEqual(lines(lp, "manual")[0]["suggest"], "Owenheal")
        self.assertEqual(lp.run_done(n)["how"], "done")

    def test_gear_dryrun_logs_the_choice(self):
        w, live, lp = make()
        w.corpse("c1", (1, 1, 0), can=("Owentank",), owner="Owentank",
                 loot={"Owentank": loot(master=[{"slot": 1, "id": 5195, "name": "Gold-flecked Gloves", "count": 1}])})
        warm(w, lp)
        started(w, lp)
        step(w, lp, 3)
        self.assertEqual([c for c in live.calls if c[2] in ("loot_assign", "equipment")], [])
        row = (lines(lp, "assign") + lines(lp, "unsure"))[0]
        self.assertEqual((row["dry_run"], row["item"]), (True, 5195))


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
        want = {"deferred": (["inventory"], "backoff", 0), "unread": (["quest_log"], "quests_unread", 0),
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
