"""small-10 (Supervisor msg_c784e1577409 / msg_05e9d91e37fd): two switches on 3.4 Y3, both off by default (then Y3 is
exactly as before). y3_end_still: Y3 ends once its member stood Y3_STILL_S (3 s), yield_s stays the upper bound.
y3_regroup: within REGROUP_S (10 s) of the calm after a fight a move of Y3 (a) that ends within REGROUP_YD (10 yd) of
the main is regrouping, no sign, unless it ends at a corpse loot+ plans; Y3 (b) (loot+'s own walker off its target)
is untouched. The executor's (大副's) move_to is the fake world's target set by hand: not through Live, so loot+ does
not count it as its own (Live.sent_t). python -m unittest discover -s lootplus/tests -t ."""
import json
import unittest

from lootplus import config, runner
from lootplus.tests.world import T0, lines, make, set_cfg, step

OFF = {"y3_end_still": False, "y3_regroup": False}
HOME = {"Owentank": (0, 0, 0), "Owenlight": (2, 0, 0), "Owenheal": (-3, 0, 0), "Owenfrost": (-3, 2, 0),
        "Owenblade": (1, 2, 0)}                         # the fake world's own start


def at(**over):
    return dict(HOME, **over)


def hand(w, n, p):
    """The executor's move_to for n (by hand: Live never sees it)."""
    w.target[n], w.following[n] = [float(v) for v in p], None


def fight(w, lp):
    """A one-second fight, then the first calm record: -> calm_t (w.t is it)."""
    w.combat.add("Owentank")
    step(w, lp)
    w.combat.discard("Owentank")
    step(w, lp)
    assert lp.calm_t == w.t and lp.fight_seq >= 1
    return w.t


def kinds(lp):
    """The log without the config lines and the times: what a run did, to compare two configs."""
    return [{k: v for k, v in x.items() if k != "t"} for x in lines(lp) if x["loot"] != "config"]


def yields(lp):
    return [(x["kind"], x["who"], bool(x.get("end"))) for x in lines(lp, "yield")]


# ---------------------------------------------------------------------------------------------- the 22:42 run #1
# logs/archive/lootplus-20261210-000023.jsonl 22:42:17.51-22:42:21.51: run #1 (auto) picks Owenblade (near_free,
# Decrepit Darkhound 6.5 yd from the main; free 12 / 11 / 19 / 25 / 14), the executor's 2 s move_to takes him off his
# way, he stands outside his corpse: "Owenblade 偏离 loot+ 的目标点（停在目标外）" 4 s after the start, the run ends
# "让位 Y3（Owenblade）", yield_s 5 (the live config since 22:41).
POS_2242 = {"Owentank": (0, 0, 0), "Owenlight": (3, -1, 0), "Owenheal": (-4, 1, 0), "Owenfrost": (-4, 3, 0),
            "Owenblade": (2, 2, 0)}
FREE_2242 = {"Owentank": 12, "Owenlight": 11, "Owenheal": 19, "Owenfrost": 25, "Owenblade": 14}


def replay_2242(cfg):
    """-> (w, live, lp, timeline [(s after T0, status, yield kind)])."""
    w, live, lp = make(dict({"yield_s": 5}, **cfg), positions=POS_2242)
    for n, f in FREE_2242.items():
        w.bags[n]["free"] = f
    w.corpse("c1", (0, -6.5, 0), name="Decrepit Darkhound", entry=1547, owner="Owenlight")
    step(w, lp, 6)
    fight(w, lp)
    timeline, executor = [], False
    for i in range(15):
        step(w, lp)
        if not executor and (lp.run or {}).get("cur", {}).get("Owenblade", {}).get("order"):
            executor = i                                  # loot+ sent him: the executor's move_to from now, every 2 s
        if executor is not False and (i - executor) % 2 == 0:
            hand(w, "Owenblade", (3, 3, 0))
        st = lp.state()
        timeline.append((round(w.t - T0), st["status"], (st["yield"] or {}).get("kind")))
    return w, live, lp, timeline


class Replay2242(unittest.TestCase):
    def check_today(self, w, live, lp, timeline):
        start = lines(lp, "start")[0]
        self.assertEqual([(t["who"], t["rule"]) for t in start["tasks"]], [("Owenblade", "near_free")])
        y = lines(lp, "yield")[0]
        self.assertEqual((y["kind"], y["who"], y["why"]), ("Y3", "Owenblade", "Owenblade 偏离 loot+ 的目标点（停在目标外）"))
        self.assertEqual(runner.parse_utc(y["until"]) - runner.parse_utc(y["t"]), 5.0, "yield_s 5")
        self.assertEqual(lines(lp, "summary")[0]["text"], "拾取 #1（自动，1 具，4.0 秒）：没捡到东西（让位 Y3（Owenblade））")
        self.assertEqual(lines(lp, "stop")[0]["how"], "yield")
        self.assertEqual([c[1:3] for c in live.calls], [("Owenblade", "move_to")])
        self.assertEqual([x[1:] for x in timeline if x[0] in range(16, 23)],
                         [("running", None), ("yielded", "Y3"), ("yielded", "Y3"), ("yielded", "Y3"),
                          ("yielded", "Y3"), ("yielded", "Y3"), ("idle", None)], timeline)

    def test_switches_off_yield_as_today(self):
        """Both switches off (no key, or false): the run yields 4 s after its start, the yield lasts yield_s 5 s,
        line for line the same."""
        a = replay_2242({})
        self.check_today(*a)
        b = replay_2242(OFF)
        self.check_today(*b)
        self.assertEqual((kinds(a[2]), a[1].calls, a[3]), (kinds(b[2]), b[1].calls, b[3]))

    def test_regroup_on_leaves_y3_b_alone(self):
        """y3_regroup on: Owenblade is loot+'s walker (an order out for him): Y3 (a) never judges him, his deviation
        from loot+'s target (Y3 (b)) still yields, though the executor's move ends 4 yd from the main inside the
        10 s after the calm."""
        w, live, lp, timeline = replay_2242({"y3_regroup": True})
        self.check_today(w, live, lp, timeline)

    def test_end_still_on_ends_once_he_stood_3s(self):
        """y3_end_still on: he stands at (3, 3) from 15 s on; the yield (17 s) ends at 18 s, once he stood 3 s, with an
        end line; yield_s (5 s, until 22 s) is not waited for."""
        w, live, lp, timeline = replay_2242({"y3_end_still": True})
        self.assertEqual(yields(lp), [("Y3", "Owenblade", False), ("Y3", "Owenblade", True)])
        self.assertEqual(lines(lp, "yield")[1]["still_s"], 3.0)
        self.assertEqual(runner.parse_utc(lines(lp, "yield")[1]["t"]) - T0, 18.0)
        self.assertEqual([x[1:] for x in timeline if x[0] in (17, 18)], [("yielded", "Y3"), ("idle", None)])
        self.assertEqual(len(lines(lp, "start")), 1, "the fight's one automatic run is spent: no second one after it")


# ---------------------------------------------------------------------------------------------- a: y3_end_still
class EndStill(unittest.TestCase):
    def moved(self, cfg):
        """Owenlight's guard never moves him out of combat: the executor walks him 8 yd (2 s), he stands at (10, 0)
        from T0 + 8 on. -> (w, live, lp) at T0 + 8."""
        w, live, lp = make(cfg)
        step(w, lp, 6)
        hand(w, "Owenlight", (10, 0, 0))
        step(w, lp, 2)
        self.assertEqual((w.pos["Owenlight"], lp.state()["yield"]), ([10.0, 0.0, 0.0], {"kind": "Y3", "who": "Owenlight"}))
        return w, live, lp

    def test_ends_3s_after_he_stands(self):
        w, live, lp = self.moved({"y3_end_still": True})
        step(w, lp, 2)
        self.assertEqual(lp.state()["status"], "yielded", "stood 2 s")
        step(w, lp)
        self.assertEqual((lp.state()["yield"], yields(lp)), (None, [("Y3", "Owenlight", False), ("Y3", "Owenlight", True)]))
        self.assertEqual(runner.parse_utc(lines(lp, "yield")[1]["t"]) - T0, 11.0)

    def test_off_it_lasts_yield_s_after_the_last_sign(self):
        """Off: no end line; the last sign is at T0 + 9 (his start at T0 + 6 still in the 3 s window, 8 yd away), the
        yield lasts until T0 + 39 (yield_s 30)."""
        for cfg in ({}, OFF):
            w, live, lp = self.moved(cfg)
            step(w, lp, 30)
            self.assertEqual(lp.state()["yield"], {"kind": "Y3", "who": "Owenlight"}, cfg)
            step(w, lp)
            self.assertEqual((lp.state()["yield"], yields(lp)), (None, [("Y3", "Owenlight", False)]), cfg)

    def test_yield_s_is_the_upper_bound(self):
        """On, but he never stands: after the walk he shuffles round a triangle of 1.5 yd sides, one corner a second
        (never 3 yd in 3 s: no new sign; never 3 s within 1 yd: never stood). The yield ends by yield_s 5 after
        the last sign (T0 + 9), no end line."""
        w, live, lp = self.moved({"y3_end_still": True, "yield_s": 5})
        corners = [(11.5, 0, 0), (10.75, 1.3, 0), (10, 0, 0)]
        for i in range(5):
            hand(w, "Owenlight", corners[i % 3])
            step(w, lp)
            self.assertEqual(lp.state()["yield"], {"kind": "Y3", "who": "Owenlight"}, i)
        hand(w, "Owenlight", corners[2])
        step(w, lp)
        self.assertEqual((w.t - T0, lp.state()["yield"], yields(lp)), (14.0, None, [("Y3", "Owenlight", False)]))

    def test_unread_and_back(self):
        """On: he stands 2 s, his entry cannot be read for 7 s (no records of him), then he is back where he stood:
        not ended while unread nor at his first record back; it ends 3 s later (records of him 3 s back)."""
        w, live, lp = self.moved({"y3_end_still": True})
        step(w, lp, 2)
        w.unread.add("Owenlight")
        step(w, lp, 7)
        self.assertEqual(lp.state()["status"], "yielded")
        w.unread.discard("Owenlight")
        step(w, lp, 3)
        self.assertEqual(lp.state()["status"], "yielded", "his records reach back 2 s")
        step(w, lp)
        self.assertEqual((lp.state()["yield"], yields(lp)[-1]), (None, ("Y3", "Owenlight", True)))

    def test_switched_mid_yield(self):
        """Switched off before he stood 3 s: the yield lasts yield_s after its last sign; switched on while one lasts
        and he already stood 3 s: it ends at the next record."""
        w, live, lp = self.moved({"y3_end_still": True})
        step(w, lp)
        set_cfg(w, lp, y3_end_still=False)
        step(w, lp, 29)
        self.assertEqual(lp.state()["yield"], {"kind": "Y3", "who": "Owenlight"})
        step(w, lp)
        self.assertEqual((lp.state()["yield"], yields(lp)), (None, [("Y3", "Owenlight", False)]))
        w, live, lp = self.moved({})
        step(w, lp, 5)
        self.assertEqual(lp.state()["status"], "yielded")
        set_cfg(w, lp, y3_end_still=True)
        step(w, lp)
        self.assertEqual((lp.state()["yield"], yields(lp)[-1]), (None, ("Y3", "Owenlight", True)))


# ---------------------------------------------------------------------------------------------- b: y3_regroup
POS_R = {"Owentank": (0, 0, 0), "Owenlight": (20, 0, 0), "Owenheal": (-3, 0, 0), "Owenfrost": (-3, 2, 0),
         "Owenblade": (1, 2, 0)}
# the executor after the fight, every 2 s, s after the calm: Owenlight from 20 yd in to 5.0 yd, Owenfrost (a follower)
# out to 9.0 yd (>= 8 yd: a sign today), Owenlight across to 5.7 yd, Owenfrost to 7.8 yd, Owenlight to 5.8 yd; none
# within 4 yd of the corpse (0, -6)
REGROUP_MOVES = {0: ("Owenlight", (4, 3, 0)), 2: ("Owenfrost", (-9, 0, 0)), 4: ("Owenlight", (-4, 4, 0)),
                 6: ("Owenfrost", (-6, -5, 0)), 8: ("Owenlight", (3, 5, 0))}


class Regroup(unittest.TestCase):
    def after_fight(self, cfg, positions=None, free_blade=20, corpse=(0, -6, 0)):
        w, live, lp = make(cfg, positions=positions or POS_R)
        w.bags["Owenblade"]["free"] = free_blade             # the looter: Owenblade (near_free)
        if corpse:
            w.corpse("c1", corpse)
        step(w, lp, 6)
        return w, live, lp, fight(w, lp)

    def regroup_run(self, cfg):
        w, live, lp, c = self.after_fight(cfg)
        for k in range(15):
            if k in REGROUP_MOVES:
                hand(w, *REGROUP_MOVES[k])
            step(w, lp)
        return w, live, lp, c

    def test_on_regrouping_every_2s_is_no_sign_and_loot_loots(self):
        w, live, lp, c = self.regroup_run({"y3_regroup": True})
        self.assertEqual(lines(lp, "yield"), [])
        self.assertEqual([(x["who"], x["ok"]) for x in lines(lp, "corpse")], [("Owenblade", True)])
        self.assertEqual(lp.run_done(1)["how"], "done")
        self.assertEqual([c[1:3] for c in live.calls], [("Owenblade", "move_to"), ("Owenblade", "loot")])
        self.assertEqual(w.pos["Owenlight"], [3.0, 5.0, 0.0])

    def test_off_the_same_moves_yield_and_loot_waits(self):
        """Off (no key, or false): his first record on the way in is a Y3 sign, yield_s 30: no run, no call."""
        a = self.regroup_run({})
        b = self.regroup_run(OFF)
        for w, live, lp, c in (a, b):
            self.assertEqual(yields(lp)[0], ("Y3", "Owenlight", False))
            self.assertEqual(runner.parse_utc(lines(lp, "yield")[0]["t"]), c + 1)
            self.assertEqual((live.calls, lines(lp, "start")), ([], []))
        self.assertEqual((kinds(a[2]), a[1].calls), (kinds(b[2]), b[1].calls))

    def test_a_move_away_from_the_main_yields(self):
        """On: 2 -> 12 yd: 9 yd at his first record (no sign yet), 12 yd and walking away at the next: Y3. And one
        that keeps walking away yields at once, not when he stops."""
        for to in ((12, 0, 0), (40, 0, 0)):
            w, live, lp, c = self.after_fight({"y3_regroup": True}, positions=at(Owenlight=(2, 0, 0)), corpse=None)
            hand(w, "Owenlight", to)
            step(w, lp)
            self.assertIsNone(lp.state()["yield"], to)
            step(w, lp)
            self.assertEqual(lp.state()["yield"], {"kind": "Y3", "who": "Owenlight"}, to)
            self.assertEqual(runner.parse_utc(lines(lp, "yield")[0]["t"]), c + 2)

    def test_walking_in_waits_for_the_end(self):
        """On: from 25 yd in to 15 yd: no sign while he still walks in (18 yd, then 15 yd still 3 yd from the record
        before); once he stands at 15 yd (> 10 yd): Y3."""
        w, live, lp, c = self.after_fight({"y3_regroup": True}, positions=at(Owenlight=(25, 0, 0)), corpse=None)
        hand(w, "Owenlight", (15, 0, 0))
        step(w, lp, 2)
        self.assertIsNone(lp.state()["yield"])
        step(w, lp)
        self.assertEqual(lp.state()["yield"], {"kind": "Y3", "who": "Owenlight"})

    def test_a_move_to_a_corpse_loot_would_plan_yields(self):
        """On, no run (auto off): the executor walks Owenlight onto the corpse (0, -6), 5.5 yd from the main: it is
        one the next run would plan (plan.filter_corpses): Y3."""
        w, live, lp, c = self.after_fight({"y3_regroup": True, "auto": False}, positions=at(Owenlight=(2, 0, 0)))
        hand(w, "Owenlight", (0.5, -5.5, 0))
        step(w, lp)
        self.assertEqual(lp.state()["yield"], {"kind": "Y3", "who": "Owenlight"})
        self.assertIsNone(lp.run)

    def test_a_move_to_the_run_s_corpse_yields_when_the_record_lacks_it(self):
        """On, a run (by request) walks Owenblade slowly to the corpse; the records stop showing corpses (nobody's
        corpse_view: the collector's alternate rounds); the executor walks Owenlight onto it: the run's planned
        corpse: Y3, the run ends."""
        w, live, lp, c = self.after_fight({"y3_regroup": True, "auto": False}, positions=at(Owenlight=(2, 0, 0)))
        w.speed["Owenblade"] = 1.0
        step(w, lp, 5)                                        # calm_s 5: a request's start
        n = lp.start_run("api", by="舵手")["run"]
        self.assertEqual([t["who"] for t in lines(lp, "start")[0]["tasks"]], ["Owenblade"])
        step(w, lp)
        for m in w.corpse_view:
            w.corpse_view[m] = False
        hand(w, "Owenlight", (0.5, -5.5, 0))
        step(w, lp)
        self.assertEqual(w.record()["corpses"], [])
        self.assertEqual(yields(lp), [("Y3", "Owenlight", False)])
        self.assertEqual(lp.run_done(n)["how"], "yield")

    def test_after_the_window_a_move_is_a_sign_again(self):
        """On: a move inside the 10 s after the calm (8 -> 10 s) is not judged again once the window is over (11-13 s:
        only what he moved since 10 s counts); a 5 yd move between 10 s and 11 s is a sign, and so is one at 11 s."""
        w, live, lp, c = self.after_fight({"y3_regroup": True}, positions=at(Owenlight=(2, 0, 0)), corpse=None)
        step(w, lp, 8)
        hand(w, "Owenlight", (-5, 0.5, 0))                    # 7.02 yd: 1 s and a bit
        step(w, lp, 5)
        self.assertEqual((w.t - c, lines(lp, "yield")), (13.0, []))
        w, live, lp, c = self.after_fight({"y3_regroup": True}, positions=at(Owenlight=(2, 0, 0)), corpse=None)
        step(w, lp, 10)
        hand(w, "Owenlight", (2, 5, 0))
        step(w, lp)
        self.assertEqual(lp.state()["yield"], {"kind": "Y3", "who": "Owenlight"}, "10 -> 11 s")
        w, live, lp, c = self.after_fight({"y3_regroup": True}, positions=at(Owenlight=(2, 0, 0)), corpse=None)
        step(w, lp, 11)
        hand(w, "Owenlight", (2, 5, 0))
        step(w, lp)
        self.assertEqual(lp.state()["yield"], {"kind": "Y3", "who": "Owenlight"}, "11 -> 12 s")

    def test_no_fight_no_regrouping(self):
        """On, but this service has seen no fight yet (its start's calm is none): a move within 10 yd yields as today."""
        w, live, lp = make({"y3_regroup": True})
        step(w, lp, 5)
        self.assertEqual(lp.fight_seq, 0)
        hand(w, "Owenlight", (6, 0, 0))
        step(w, lp)
        self.assertEqual(lp.state()["yield"], {"kind": "Y3", "who": "Owenlight"})

    def test_switched_off_mid_run(self):
        """On: the automatic run walks Owenblade (1 yd/s); the executor's move of Owenlight ending 5 yd from the main is
        no sign; switched off while that move is still in the 3 s window: the next record yields as today, the run
        ends. Switched on again later: a regroup move inside the window is no sign again."""
        w, live, lp, c = self.after_fight({"y3_regroup": True}, positions=at(Owenlight=(2, 0, 0)))
        w.speed["Owenblade"] = 1.0
        step(w, lp, 5)
        self.assertIsNotNone(lp.run)
        hand(w, "Owenlight", (-3, 4, 0))
        step(w, lp)
        self.assertEqual((lp.state()["status"], lines(lp, "yield")), ("running", []))
        set_cfg(w, lp, y3_regroup=False)
        step(w, lp)
        self.assertEqual(yields(lp), [("Y3", "Owenlight", False)])
        self.assertEqual(lp.run_done(1)["how"], "yield")
        w, live, lp, c = self.after_fight({}, positions=at(Owenlight=(2, 0, 0)), corpse=None)
        step(w, lp, 2)
        set_cfg(w, lp, y3_regroup=True)
        hand(w, "Owenlight", (-3, 4, 0))
        step(w, lp, 3)
        self.assertEqual(lines(lp, "yield"), [])

    def test_loot_s_own_walker_only_by_his_deviation(self):
        """On or off: Owenblade walks loot+'s order (1.2 yd/s: 3.6 yd in 3 s, the main standing; resend_s 10: no
        call of loot+ for him from 5 s after its move_to on, only the order out for him keeps Y3 (a) off): never Y3
        (a); he loots."""
        for cfg in ({}, {"y3_regroup": True}, {"y3_regroup": True, "y3_end_still": True}):
            cfg = dict(cfg, resend_s=10)
            w, live, lp, c = self.after_fight(cfg, positions=at(Owenlight=(2, 0, 0)), corpse=(0, -12, 0))
            w.speed["Owenblade"] = 1.2
            step(w, lp, 20)
            self.assertEqual(lines(lp, "yield"), [], cfg)
            self.assertEqual([(x["who"], x["ok"]) for x in lines(lp, "corpse")], [("Owenblade", True)], cfg)
            self.assertEqual([c[1:3] for c in live.calls], [("Owenblade", "move_to"), ("Owenblade", "loot")], cfg)


# ---------------------------------------------------------------------------------------------- config
class Config(unittest.TestCase):
    def test_defaults_bad_values_and_the_config_line(self):
        c, bad = config.parse({})
        self.assertEqual((c["y3_end_still"], c["y3_regroup"], c["yield_s"], bad), (False, False, 30.0, []))
        c, bad = config.parse({"y3_end_still": "yes", "y3_regroup": 1, "yield_s": 5})
        self.assertEqual((c["y3_end_still"], c["y3_regroup"], c["yield_s"]), (False, False, 5.0))
        self.assertEqual(bad, ["bad value for y3_end_still: 'yes'", "bad value for y3_regroup: 1"])
        w, live, lp = make({"yield_s": 5, "y3_end_still": True})
        x = lines(lp, "config")[0]
        self.assertEqual((x["y3_end_still"], x["y3_regroup"], x["limits"]["yield_s"]), (True, False, 5.0))
        set_cfg(w, lp, y3_regroup=True, yield_s=7)
        step(w, lp)
        x = lines(lp, "config")[-1]
        self.assertEqual((x["y3_end_still"], x["y3_regroup"], x["limits"]["yield_s"]), (True, True, 7.0))

    def test_the_package_file_leaves_them_off(self):
        c, bad = config.load(config.CONFIG)
        self.assertEqual((c["y3_end_still"], c["y3_regroup"], bad), (False, False, []))
        self.assertNotIn("y3_end_still", json.loads(config.CONFIG.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
