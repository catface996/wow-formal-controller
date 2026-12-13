"""small-10 (Supervisor msg_c784e1577409 / msg_05e9d91e37fd): two switches on 3.4 Y3, both off by default (then Y3 is
exactly as before). y3_end_still: Y3 ends once its member stood Y3_STILL_S (3 s) from the yield's start on, readable
records covering it (Supervisor msg_0a2247774d4f, review-small10-20261211 medium 1 / low 3), yield_s stays the upper
bound. y3_regroup: within REGROUP_S (10 s) of the calm after a fight a move of Y3 (a) that ends within REGROUP_YD
(10 yd) of the main is regrouping, no sign, unless it ends at a corpse loot+ plans; Y3 (b) (loot+'s own walker off its
target) is untouched. Item c (Supervisor msg_0cf42666e8ec, option A), off by default (then one automatic run a fight,
as before): auto_retry_after_yield starts a fight's automatic run again once the Y2 / Y3 yield that stopped it ended,
within corpse_s of that end, while a corpse it left open is still one to loot, at most AUTO_RETRY_MAX (2) retries a
fight, never after Y4 or a loot by hand; a hold drops a pending one (review low 4). The executor's (大副's) move_to is
the fake world's target set by hand: not through Live, so loot+ does not count it as its own (Live.sent_t).
python -m unittest discover -s lootplus/tests -t ."""
import json
import unittest
from unittest import mock

from lootplus import config, runner
from lootplus.tests.world import T0, lines, make, set_cfg, step

OFF = {"y3_end_still": False, "y3_regroup": False, "auto_retry_after_yield": False}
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


def make_2242(cfg):
    """The party as at 22:42 (positions, free slots): Owenblade is the corpse's first looter (near_free)."""
    w, live, lp = make(cfg, positions=POS_2242)
    for n, f in FREE_2242.items():
        w.bags[n]["free"] = f
    return w, live, lp


def replay_2242(cfg, steps=15, every=2, until=None, loot=None):
    """-> (w, live, lp, timeline [(s after T0, status, yield kind)]). The executor's move_to every `every` s from loot+'s
    order on, the last one at `until` s after T0 (None: all along); loot: the corpse's loot replies (item c)."""
    w, live, lp = make_2242(dict({"yield_s": 5}, **cfg))
    w.corpse("c1", (0, -6.5, 0), name="Decrepit Darkhound", entry=1547, owner="Owenlight", loot=loot)
    step(w, lp, 6)
    fight(w, lp)
    timeline, executor = [], False
    for i in range(steps):
        step(w, lp)
        if not executor and (lp.run or {}).get("cur", {}).get("Owenblade", {}).get("order"):
            executor = i                                  # loot+ sent him: the executor's move_to from now on
        if executor is not False and (i - executor) % every == 0 and (until is None or w.t - T0 <= until):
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
        """y3_end_still on: he stands at (3, 3) from 15 s on; the yield (17 s) ends at 20 s, once he stood 3 s from its
        start on (review-small10-20261211 medium 1: as Y2's 8 s, what he stood before the yield does not count; at
        e4f8ede it ended at 18 s, one record after its start), with an end line; yield_s (5 s, until 22 s) is not
        waited for."""
        w, live, lp, timeline = replay_2242({"y3_end_still": True})
        self.assertEqual(yields(lp), [("Y3", "Owenblade", False), ("Y3", "Owenblade", True)])
        self.assertEqual(lines(lp, "yield")[1]["still_s"], 3.0)
        self.assertEqual(runner.parse_utc(lines(lp, "yield")[1]["t"]) - T0, 20.0)
        self.assertEqual([x[1:] for x in timeline if x[0] in range(17, 21)],
                         [("yielded", "Y3"), ("yielded", "Y3"), ("yielded", "Y3"), ("idle", None)])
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

    def test_unread_records_are_no_standing(self):
        """On (review-small10-20261211 low 3): he stands 2 s (T0 + 8 to + 10), his entry cannot be read for 1, 3 or 5
        records, then he is back where he stood: the records before the unreadable ones do not count (at e4f8ede the
        first record back ended it): it ends 3 s after his first record back, from readable records alone."""
        for k in (1, 3, 5):
            w, live, lp = self.moved({"y3_end_still": True})
            step(w, lp, 2)
            w.unread.add("Owenlight")
            step(w, lp, k)
            w.unread.discard("Owenlight")
            back = w.t + 1
            step(w, lp, 3)
            self.assertEqual((w.t - back, lp.state()["status"]), (2.0, "yielded"), k)
            step(w, lp)
            self.assertEqual((lp.state()["yield"], yields(lp)),
                             (None, [("Y3", "Owenlight", False), ("Y3", "Owenlight", True)]), k)
            self.assertEqual(runner.parse_utc(lines(lp, "yield")[1]["t"]), back + 3, k)

    def test_records_not_seen(self):
        """On: no record of anyone between two records of him: one missed (2 s apart: loot+'s tick and the collector's
        round both every second) still counts, it ends at T0 + 11 as always; the collector stalled 4 s (T0 + 8 to + 12,
        more than Y3_GAP_S): nothing read him meanwhile, it ends 3 s after the record after the gap."""
        w, live, lp = self.moved({"y3_end_still": True})
        step(w, lp)
        step(w, lp, dt=2.0)
        self.assertEqual((w.t - T0, lp.state()["yield"], yields(lp)[-1]), (11.0, None, ("Y3", "Owenlight", True)))
        w, live, lp = self.moved({"y3_end_still": True})
        step(w, lp, dt=4.0)
        step(w, lp, 2)
        self.assertEqual((w.t - T0, lp.state()["status"]), (14.0, "yielded"))
        step(w, lp)
        self.assertEqual((lp.state()["yield"], yields(lp)[-1]), (None, ("Y3", "Owenlight", True)))

    def test_counted_in_record_time_from_the_yield_s_record(self):
        """On, every record 1.5 s old (its ts behind loot+'s clock): the 3 s count in the records' ts from the record
        the yield started on, so it ends at the same tick as with fresh records (T0 + 11)."""
        w, live, lp = make({"y3_end_still": True})
        fresh = live.record
        live.record = lambda: dict(fresh(), ts=w.t - 1.5)
        step(w, lp, 6)
        hand(w, "Owenlight", (10, 0, 0))
        step(w, lp, 2)
        self.assertEqual(lp.state()["yield"], {"kind": "Y3", "who": "Owenlight"})
        step(w, lp, 2)
        self.assertEqual(lp.state()["status"], "yielded")
        step(w, lp)
        self.assertEqual((lp.state()["yield"], yields(lp)),
                         (None, [("Y3", "Owenlight", False), ("Y3", "Owenlight", True)]))
        self.assertEqual(runner.parse_utc(lines(lp, "yield")[1]["t"]) - T0, 11.0)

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


# ---------------------------------------------------------------------------------------------- c: auto_retry_after_yield
RETRY = {"auto_retry_after_yield": True}
LOOT_C1 = {"Owenblade": {"gold": 37, "items": [{"id": 2589, "name": "Linen Cloth", "count": 1}], "remaining": []}}
TEXT_1 = "拾取 #1（自动，1 具，4.0 秒）：没捡到东西（让位 Y3（Owenblade））"


def starts(lp):
    return [(x["run"], x["why"], x.get("retry")) for x in lines(lp, "start")]


def retry_of(n, run, kind="Y3"):
    """A start / summary line's retry: the n-th retry of 2, after run's yield."""
    return {"n": n, "max": 2, "after_run": run, "after_yield": kind}


def at_s(lp, kind, i):
    """When the i-th line of that kind was written, in s after T0."""
    return runner.parse_utc(lines(lp, kind)[i]["t"]) - T0


def pull(w, lp, s):
    """The executor takes Owenblade back to (3, 3) every second for s seconds."""
    for _ in range(s):
        step(w, lp)
        hand(w, "Owenblade", (3, 3, 0))


class Retry(unittest.TestCase):
    """The 22:42 replay (Replay2242): run #1 at 13 s, the executor's move_to at 14 s and 16 s (until 16), Y3 (b) at
    17 s, its end by yield_s 5 at 22 s; Owenblade stands at (3, 3) from 15 s on."""

    def test_off_one_run_as_today(self):
        """Off (no key, or false): one run, its yield, no second run after it (40 s on), line for line the same."""
        a = replay_2242({}, steps=40, until=16, loot=LOOT_C1)
        b = replay_2242({"auto_retry_after_yield": False}, steps=40, until=16, loot=LOOT_C1)
        for w, live, lp, timeline in (a, b):
            Replay2242.check_today(self, w, live, lp, timeline)
            self.assertEqual((starts(lp), yields(lp)), ([(1, "auto", None)], [("Y3", "Owenblade", False)]))
            self.assertEqual({x[1] for x in timeline if x[0] >= 22}, {"idle"})
        self.assertEqual((kinds(a[2]), a[1].calls, a[3]), (kinds(b[2]), b[1].calls, b[3]))

    def test_on_the_run_starts_again_once_the_yield_ended_and_loots(self):
        """On: the yield ends at 22 s (yield_s 5): the run starts again there (start why auto_retry, retry 1 of 2 after
        #1's Y3), Owenblade walks and loots; the summary says so. With y3_end_still the yield ends at 20 s (he stood
        3 s at (3, 3) from its start on): the retry starts at 20 s."""
        for cfg, t_end in ((RETRY, 22.0), (dict(RETRY, y3_end_still=True), 20.0)):
            w, live, lp, timeline = replay_2242(cfg, steps=30, until=16, loot=LOOT_C1)
            self.assertEqual(starts(lp), [(1, "auto", None), (2, "auto_retry", retry_of(1, 1))], cfg)
            self.assertEqual(at_s(lp, "start", 1), t_end, cfg)
            self.assertEqual([(x["run"], x["who"], x["ok"], x.get("gold")) for x in lines(lp, "corpse")],
                             [(2, "Owenblade", True, 37)], cfg)
            s = lines(lp, "summary")
            self.assertEqual(s[0]["text"], TEXT_1, cfg)
            self.assertEqual((s[1]["how"], s[1]["why"], s[1]["retry"]), ("done", "auto_retry", retry_of(1, 1)), cfg)
            self.assertEqual(s[1]["text"], "拾取 #2（自动重试 1/2，#1 让位 Y3 之后，1 具，3.0 秒）：Owenblade 拾 Decrepit Darkhound "
                             "(L20)：37 铜、Linen Cloth（选 Owenblade：空格 14 最多（15 码内）；Owentank 空格 12，可用 8）", cfg)
            self.assertEqual([c[1:3] for c in live.calls],
                             [("Owenblade", "move_to"), ("Owenblade", "move_to"), ("Owenblade", "loot")], cfg)
            self.assertEqual((len(lines(lp, "start")), lp.run), (2, None), cfg)

    def test_at_most_two_retries_a_fight(self):
        """On, the executor takes Owenblade off his way every second all along: #1 yields, its retries #2 (1/2) and #3
        (2/2) yield too; no fourth run (the corpse still there, 20 s more). The next fight's own automatic run (why
        auto, as today) yields as well: its retry is 1/2 again and loots (the executor done)."""
        w, live, lp, timeline = replay_2242(RETRY, steps=45, every=1)
        self.assertEqual(starts(lp), [(1, "auto", None), (2, "auto_retry", retry_of(1, 1)),
                                      (3, "auto_retry", retry_of(2, 2))])
        self.assertEqual([x["how"] for x in lines(lp, "stop")], ["yield"] * 3)
        self.assertEqual([x["text"] for x in lines(lp, "summary")], [
            TEXT_1, "拾取 #2（自动重试 1/2，#1 让位 Y3 之后，1 具，4.0 秒）：没捡到东西（让位 Y3（Owenblade））",
            "拾取 #3（自动重试 2/2，#2 让位 Y3 之后，1 具，4.0 秒）：没捡到东西（让位 Y3（Owenblade））"])
        pull(w, lp, 20)
        self.assertEqual((len(lines(lp, "start")), lp.state()["status"]), (3, "idle"))
        self.assertEqual(lp.run_done(3)["how"], "yield")
        fight(w, lp)
        step(w, lp, 4)
        self.assertEqual(starts(lp)[3:], [])
        pull(w, lp, 6)
        self.assertEqual(starts(lp)[3:], [(4, "auto", None)])
        self.assertEqual(lp.run_done(4)["how"], "yield")
        step(w, lp, 10)
        self.assertEqual(starts(lp)[4:], [(5, "auto_retry", retry_of(1, 4))])
        self.assertEqual([(x["run"], x["who"], x["ok"]) for x in lines(lp, "corpse")], [(5, "Owenblade", True)])

    def test_with_end_still_each_yield_lasts_3s(self):
        """On with y3_end_still (review-small10-20261211 medium 1, its probe E2), the executor taking Owenblade back to
        (3, 3) every second: each Y3 (b) ("停在目标外", 4 s after its run's start, he stood at (3, 3) long before)
        lasts 3 s from its start, not one record: the runs start at 13 / 20 / 27 s (at e4f8ede 13 / 18 / 23 s, the same
        member sent again 1 s after each yield began); still three runs, three move_to, then none."""
        w, live, lp, timeline = replay_2242(dict(RETRY, y3_end_still=True), steps=45, every=1)
        self.assertEqual(starts(lp), [(1, "auto", None), (2, "auto_retry", retry_of(1, 1)),
                                      (3, "auto_retry", retry_of(2, 2))])
        self.assertEqual([at_s(lp, "start", i) for i in range(3)], [13.0, 20.0, 27.0])
        self.assertEqual([(at_s(lp, "yield", i), x["kind"], x["who"], bool(x.get("end")))
                          for i, x in enumerate(lines(lp, "yield"))],
                         [(17.0, "Y3", "Owenblade", False), (20.0, "Y3", "Owenblade", True),
                          (24.0, "Y3", "Owenblade", False), (27.0, "Y3", "Owenblade", True),
                          (31.0, "Y3", "Owenblade", False), (34.0, "Y3", "Owenblade", True)])
        self.assertEqual([c[1:3] for c in live.calls], [("Owenblade", "move_to")] * 3)
        self.assertEqual(lp.state()["status"], "idle")

    def test_no_retry_once_corpse_s_after_the_yield_s_end_passed(self):
        """On: travel travelling (module 2) from 21 s keeps the retry off like any start gate: idle again at 34 s
        (corpse_s 12 after the yield's end at 22 s) the retry starts then; at 35 s (13 s after) it never does (30 s
        more); corpse_s 20: it starts at 35 s. (At e4f8ede this test held the retry off by a hold; a hold now drops
        it: test_a_hold_drops_the_pending_retry.)"""
        for cfg, idle, start in ((RETRY, 34, 34.0), (RETRY, 35, None), (dict(RETRY, corpse_s=20), 35, 35.0)):
            w, live, lp, timeline = replay_2242(cfg, steps=12, until=16, loot=LOOT_C1)
            self.assertEqual((w.t - T0, lp.state()["status"]), (20.0, "yielded"))
            w.travel = "travelling"
            step(w, lp, idle - 21)
            self.assertEqual(len(lines(lp, "start")), 1, (cfg, idle))
            w.travel = "idle"
            step(w, lp, 30)
            if start is None:
                self.assertEqual((starts(lp), len(live.calls)), ([(1, "auto", None)], 1), (cfg, idle))
            else:
                self.assertEqual((starts(lp)[1], at_s(lp, "start", 1)), ((2, "auto_retry", retry_of(1, 1)), start))
                self.assertEqual(lp.run_done(2)["how"], "done")

    def test_a_hold_drops_the_pending_retry(self):
        """On (review-small10-20261211 low 4): a hold, the helmsman's "I loot or move them myself", drops the pending
        retry, not only its start: one at 20 s during #1's yield, expiring at 34 s (corpse_s 12 after the yield's end
        at 22 s): no retry then or later (at e4f8ede it started at 34 s); its hold line says which retry it dropped.
        One at 24 s, after the yield's end, while a hostile 13.5 yd from the corpse keeps the retry off (20 s to 30 s),
        expiring at 26 s: none at 30 s either."""
        w, live, lp, timeline = replay_2242(RETRY, steps=12, until=16, loot=LOOT_C1)
        lp.hold("舵手", 14)
        self.assertIsNone(lp.retry)
        self.assertEqual(lines(lp, "hold")[0]["retry_dropped"], {"n": 1, "after_run": 1, "after_yield": "Y3"})
        step(w, lp, 43)
        self.assertEqual((starts(lp), len(live.calls), lp.state()["status"]), ([(1, "auto", None)], 1, "idle"))
        w, live, lp, timeline = replay_2242(RETRY, steps=12, until=16, loot=LOOT_C1)
        w.mobs = [{"id": "m1", "name": "Decrepit Darkhound", "pos": [0, -20, 0], "reaction": "hostile", "alive": True}]
        step(w, lp, 4)
        self.assertEqual((w.t - T0, lp.state()["status"], len(lines(lp, "start"))), (24.0, "idle", 1))
        lp.hold("舵手", 2)
        self.assertEqual(lines(lp, "hold")[0]["retry_dropped"], {"n": 1, "after_run": 1, "after_yield": "Y3"})
        step(w, lp, 5)
        w.mobs = []
        step(w, lp, 20)
        self.assertEqual((starts(lp), len(live.calls)), ([(1, "auto", None)], 1))

    def test_a_hold_s_line_without_a_retry_that_may_start(self):
        """The hold line has retry_dropped only for a retry that might still start with the switch on: off (no key, or
        false) the line is as before, and switching it on within corpse_s of the yield's end brings no retry (the hold
        dropped it all the same); on, but its window over (travelling until 40 s, 18 s after the end) or no retry at
        all: no key either."""
        for cfg in ({}, {"auto_retry_after_yield": False}):
            w, live, lp, timeline = replay_2242(cfg, steps=12, until=16, loot=LOOT_C1)
            lp.hold("舵手", 1)
            self.assertEqual(sorted(lines(lp, "hold")[0]), ["by", "loot", "s", "t", "until"], cfg)
            self.assertIsNone(lp.retry, cfg)
            step(w, lp, 2)
            set_cfg(w, lp, auto_retry_after_yield=True)
            step(w, lp, 20)
            self.assertEqual(starts(lp), [(1, "auto", None)], cfg)
        w, live, lp, timeline = replay_2242(RETRY, steps=12, until=16, loot=LOOT_C1)
        w.travel = "travelling"
        step(w, lp, 20)
        self.assertIsNotNone(lp.retry)
        lp.hold("舵手", 1)
        self.assertNotIn("retry_dropped", lines(lp, "hold")[0])
        w, live, lp = make(RETRY)
        lp.hold("舵手", 1)
        self.assertNotIn("retry_dropped", lines(lp, "hold")[0])

    def test_an_enemy_near_the_corpse_keeps_it_off_until_it_leaves(self):
        """On: a living hostile 13.5 yd from the corpse (enemy_yd 20) from 20 s to 30 s: no retry at the yield's end
        (22 s); it starts once the hostile is gone (30 s, 8 s after the end)."""
        w, live, lp, timeline = replay_2242(RETRY, steps=12, until=16, loot=LOOT_C1)
        w.mobs = [{"id": "m1", "name": "Decrepit Darkhound", "pos": [0, -20, 0], "reaction": "hostile", "alive": True}]
        step(w, lp, 9)
        self.assertEqual(len(lines(lp, "start")), 1)
        w.mobs = []
        step(w, lp)
        self.assertEqual((starts(lp)[1], at_s(lp, "start", 1)), ((2, "auto_retry", retry_of(1, 1)), 30.0))

    def test_only_for_the_stopped_run_s_own_corpses(self):
        """On: a second corpse 25 yd off has a living hostile 20 yd from it at #1's plan (skipped: not #1's); during the
        yield the hostile leaves and Decrepit Darkhound despawns: no retry (20 s more): the corpse #1 left open is
        gone, the other one waits for the next fight's run or a request."""
        w, live, lp = make_2242(dict(RETRY, yield_s=5))
        w.corpse("c1", (0, -6.5, 0), name="Decrepit Darkhound", owner="Owenlight")
        w.corpse("c2", (25, 0, 0), name="Decrepit Darkhound")
        w.mobs = [{"id": "m1", "name": "Decrepit Darkhound", "pos": [45, 0, 0], "reaction": "hostile", "alive": True}]
        step(w, lp, 6)
        fight(w, lp)
        step(w, lp, 6)
        self.assertEqual([t["corpse"] for t in lines(lp, "start")[0]["tasks"]], ["c1"])
        self.assertEqual([c["id"] for c in lines(lp, "start")[0]["corpses"]], ["c1"])
        hand(w, "Owenblade", (3, 3, 0))
        pull(w, lp, 3)
        self.assertEqual(lp.state()["yield"], {"kind": "Y3", "who": "Owenblade"})
        w.mobs = []
        del w.corpses["c1"]
        step(w, lp, 20)
        self.assertEqual(starts(lp), [(1, "auto", None)])

    def test_no_retry_once_a_corpse_was_looted_by_hand(self):
        """On: at 20 s the helmsman loots Decrepit Darkhound by hand as Owenblade (Owenblade sees it looted, no can;
        Owenlight still sees can, so it is still one to loot): no retry (plan.hand_looted, as Y4)."""
        w, live, lp, timeline = replay_2242(RETRY, steps=12, until=16, loot=LOOT_C1)
        c = w.corpses["c1"]
        c["can"], c["looted"] = {"Owenlight"}, {"Owenblade"}
        step(w, lp, 25)
        self.assertEqual((starts(lp), len(live.calls)), ([(1, "auto", None)], 1))
        self.assertEqual(w.record()["corpses"][0]["can"], ["Owenlight"])

    def test_y4_no_retry_after_hand_yield_s_either(self):
        """On: Owenblade walks slowly (1 yd/s), the helmsman loots the corpse by hand as Owenblade at 16 s (Owenlight
        still sees can): Y4, the run ends; hand_yield_s 10: no retry after it either (30 s more): the helmsman loots
        this fight's corpses by hand. Owenblade's corpse_view is off from the Y4 on (no record shows him the corpse
        again, so the Y4 alone keeps the retry off). The next fight's own automatic run, as today, sends Owenlight."""
        w, live, lp = make_2242(dict(RETRY, yield_s=5, hand_yield_s=10))
        w.speed["Owenblade"] = 1.0
        c = w.corpse("c1", (0, -6.5, 0), name="Decrepit Darkhound", owner="Owenlight")
        step(w, lp, 6)
        fight(w, lp)
        step(w, lp, 8)
        self.assertEqual([t["who"] for t in lines(lp, "start")[0]["tasks"]], ["Owenblade"])
        c["can"], c["looted"] = {"Owenlight"}, {"Owenblade"}
        step(w, lp)
        self.assertEqual((yields(lp), lp.run_done(1)["how"]), ([("Y4", "Owenblade", False)], "yield"))
        w.corpse_view["Owenblade"] = False
        step(w, lp, 30)
        self.assertEqual(starts(lp), [(1, "auto", None)])
        self.assertEqual(w.record()["corpses"][0]["can"], ["Owenlight"])
        fight(w, lp)
        step(w, lp, 6)
        self.assertEqual(starts(lp), [(1, "auto", None), (2, "auto", None)])
        self.assertEqual([t["who"] for t in lines(lp, "start")[1]["tasks"]], ["Owenlight"])

    def test_a_new_fight_while_the_retry_waits(self):
        """On: a fight starts during #1's yield (its record at 20 s, the calm at 21 s): no run while it lasts nor at the
        yield's end (22 s, calm_s not over); the run at 26 s is that fight's own automatic run (why auto, no retry), as
        today."""
        w, live, lp, timeline = replay_2242(RETRY, steps=11, until=16, loot=LOOT_C1)
        w.combat.add("Owenheal")
        step(w, lp)
        w.combat.discard("Owenheal")
        step(w, lp, 4)
        self.assertEqual((w.t - T0, len(lines(lp, "start"))), (24.0, 1))
        step(w, lp, 10)
        self.assertEqual(starts(lp), [(1, "auto", None), (2, "auto", None)])
        self.assertEqual(at_s(lp, "start", 1), 26.0)
        self.assertEqual(lines(lp, "summary")[1]["text"][:13], "拾取 #2（自动，1 具，")

    def test_a_request_s_run_takes_the_retry_and_gets_none(self):
        """On: at 20 s, during #1's yield, the helmsman's request (POST /api/loot/run) starts #2 (it clears the yield);
        the executor takes Owenblade off his way again: #2 yields too. A request's run gets no retry, and #1's went
        with the request (20 s more: no third run)."""
        w, live, lp, timeline = replay_2242(RETRY, steps=12, until=16, loot=LOOT_C1)
        self.assertEqual(lp.start_run("api", by="舵手")["run"], 2)
        pull(w, lp, 6)
        self.assertEqual(lp.run_done(2)["how"], "yield")
        step(w, lp, 20)
        self.assertEqual(starts(lp), [(1, "auto", None), (2, "api", None)])

    def test_y2_retry_once_the_main_stood(self):
        """On: someone walks the main 6 yd while #1 runs (travel travelling): Y2, the run ends; once he stood Y2_STILL_S
        (8 s) the yield ends (its end line) and the retry starts there, after #1's Y2; Owenblade loots."""
        w, live, lp = make_2242(RETRY)
        w.corpse("c1", (0, -6.5, 0), name="Decrepit Darkhound", owner="Owenlight", loot=LOOT_C1)
        step(w, lp, 6)
        fight(w, lp)
        step(w, lp, 5)
        self.assertIsNotNone(lp.run)
        w.travel, w.target["Owentank"] = "travelling", [6, 0, 0]
        step(w, lp)
        self.assertEqual((yields(lp), lp.run_done(1)["how"]), ([("Y2", "Owentank", False)], "yield"))
        w.travel = "idle"
        step(w, lp, 30)
        self.assertEqual(yields(lp), [("Y2", "Owentank", False), ("Y2", "Owentank", True)])
        self.assertEqual(starts(lp), [(1, "auto", None), (2, "auto_retry", retry_of(1, 1, "Y2"))])
        self.assertEqual(at_s(lp, "start", 1), at_s(lp, "yield", 1))
        self.assertEqual((at_s(lp, "yield", 0), at_s(lp, "yield", 1)), (14.0, 23.0))
        self.assertEqual([(x["run"], x["who"], x["ok"]) for x in lines(lp, "corpse")], [(2, "Owenblade", True)])
        self.assertEqual([c[1:3] for c in live.calls], [("Owenblade", "move_to"), ("Owenblade", "loot")])

    def test_switched_mid_way(self):
        """On at the yield, off at 20 s: no retry at its end (22 s); on again at 40 s (18 s after the end, past
        corpse_s): none either (the end is watched with the switch off too). Off at the yield, on at 20 s: the retry
        starts at 22 s. mode off during the yield (19-25 s), live again: no retry (an off drops it)."""
        w, live, lp, timeline = replay_2242(RETRY, steps=12, until=16, loot=LOOT_C1)
        set_cfg(w, lp, auto_retry_after_yield=False)
        step(w, lp, 20)
        set_cfg(w, lp, auto_retry_after_yield=True)
        step(w, lp, 10)
        self.assertEqual(starts(lp), [(1, "auto", None)])
        w, live, lp, timeline = replay_2242({}, steps=12, until=16, loot=LOOT_C1)
        set_cfg(w, lp, auto_retry_after_yield=True)
        step(w, lp, 2)
        self.assertEqual((starts(lp)[1:], at_s(lp, "start", 1)), ([(2, "auto_retry", retry_of(1, 1))], 22.0))
        w, live, lp, timeline = replay_2242(RETRY, steps=11, until=16, loot=LOOT_C1)
        set_cfg(w, lp, mode="off")
        step(w, lp, 6)
        set_cfg(w, lp, mode="live")
        step(w, lp, 10)
        self.assertEqual(starts(lp), [(1, "auto", None)])


# ---------------------------------------------------------------------------------------------- config
class Config(unittest.TestCase):
    def test_auto_retry_after_yield(self):
        """Off by default, not in the package file, a bad value reported; the config line has it."""
        c, bad = config.parse({})
        self.assertEqual((c["auto_retry_after_yield"], bad), (False, []))
        c, bad = config.parse({"auto_retry_after_yield": 1})
        self.assertEqual((c["auto_retry_after_yield"], bad), (False, ["bad value for auto_retry_after_yield: 1"]))
        self.assertTrue(config.parse({"auto_retry_after_yield": True})[0]["auto_retry_after_yield"])
        c, bad = config.load(config.CONFIG)
        self.assertEqual((c["auto_retry_after_yield"], bad), (False, []))
        self.assertNotIn("auto_retry_after_yield", json.loads(config.CONFIG.read_text(encoding="utf-8")))
        w, live, lp = make({})
        self.assertIs(lines(lp, "config")[0]["auto_retry_after_yield"], False)
        set_cfg(w, lp, auto_retry_after_yield=True)
        step(w, lp)
        self.assertIs(lines(lp, "config")[-1]["auto_retry_after_yield"], True)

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
        # the package file alone: this machine's git-ignored config.local.json may turn them on (2026-12-13, wow
        # commander msg_7fd0c11ec4a3: y3_end_still true here), which is not the package's default
        with mock.patch.object(config, "LOCAL_CONFIG", config.CONFIG.with_name("config.local.absent.json")):
            c, bad = config.load(config.CONFIG)
        self.assertEqual((c["y3_end_still"], c["y3_regroup"], bad), (False, False, []))
        self.assertNotIn("y3_end_still", json.loads(config.CONFIG.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
