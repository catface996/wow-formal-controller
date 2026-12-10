"""The water hand-off in the trees (2026-12-08, docs/design-water-handoff-20261208.md, approved by the Supervisor for
the user in msg_91887208d47a): Owenfrost's start conditions (mage.GIVE_START, one test each), its cancels
(mage.GIVE_CANCEL, one test each), back-off, one hand-off at a time, keeping 4, no gift again before the receiver's
next bag read; the receivers' side (handoff.RECEIVE: only Owenfrost's fresh offer, the check, their own file); the
switch (off by default). Four real guards (decide/tests/party.py) on one trade directory and a fake trade server
(decide/tests/tradeworld.py). Run from the project root: python -m unittest discover -s decide/tests -t ."""
import copy
import json
import unittest
from pathlib import Path
from unittest import mock

from collector import snapshot
from decide import trade as T
from decide.tests.party import IDS, Party, act, node
from decide.tests.tradeworld import TradeWorld
from decide.trees import handoff as H
from decide.trees import healer, mage, paladin

WATER, FRESH = 2136, 2288
NAME, FRESH_NAME = "Conjured Purified Water", "Conjured Fresh Water"
ID_OF = {NAME: WATER, FRESH_NAME: FRESH, "Melon Juice": 1205, "Morning Glory Dew": 8766}
WHO = ("Owentank", "Owenfrost", "Owenheal", "Owenlight")
POS = {"Owentank": (0.0, 0.0, 0.0), "Owenfrost": (3.0, 0.0, 0.0), "Owenheal": (4.0, 3.0, 0.0),
       "Owenlight": (1.0, 4.0, 0.0)}


class Hand:
    """The party standing in town; Owenfrost with 12 waters (one stack), Owenheal with none, Owenlight with 5."""

    def __init__(self, on=True, both=False, mage_water=None, mage_free=5, heal_water=None, light_water=None):
        self.p = Party(who=WHO)
        for n, pos in POS.items():
            self.p.set(n, pos=pos)
        self.p.settings = {"Owenfrost": {"water_handoff": True}} if on else {}
        self.drinks = {"Owenfrost": dict(mage_water or {NAME: 12}), "Owenheal": dict(heal_water or {}),
                       "Owenlight": dict(light_water if light_water is not None else {NAME: 5})}
        self.stacks = {n: {k: {"id": ID_OF[k], "stacks": [v]} for k, v in d.items()} for n, d in self.drinks.items()}
        self.free = {"Owenfrost": mage_free, "Owenheal": 5, "Owenlight": 5}
        self.read_t = {n: self.p.now[0] - 10 for n in self.drinks}
        bags = {n: {ID_OF[k]: [k, v] for k, v in d.items()} for n, d in self.drinks.items()}
        self.w = TradeWorld(IDS, bags=bags, free=self.free, both_interact=both)
        self.info = {}
        # the guards started before the bag reads above (mage.GIVE_START after_reset: a memory newer than a bag read
        # waits for the next one)
        self.p.guards["Owenfrost"].memory["give_since"] = self.p.now[0] - 20
        for n in WHO:
            g = self.p.guards[n]
            g.executor.client = self.w.client(n, inner=g.executor.client)
            g.step = self._keep(n, g.step)
        self.log = []   # (round, member, action) of the trade actions sent

    def _keep(self, name, step):
        def wrapped(info):
            self.info[name] = copy.deepcopy(info)
            return step(info)
        return wrapped

    def read_bags(self, name, drinks=None):
        """A new bag read of `name` now (the collector's every 300 s)."""
        if drinks is not None:
            self.drinks[name] = dict(drinks)
            self.stacks[name] = {k: {"id": ID_OF[k], "stacks": [v]} for k, v in drinks.items()}
        self.read_t[name] = self.p.now[0]

    def round(self, order=("Owentank", "Owenfrost", "Owenheal", "Owenlight"), dt=1.0, together=False):
        """together: every guard reads the trade files as they were when the round began, as the real guards do (they
        all run the moment module 2 writes; the Party sim runs them one after another, so a later one would see an
        earlier one's file of this round: review-water-handoff-20261208 item 11)."""
        for n in self.drinks:
            self.p.party[n]["bags"] = {"free": self.free[n], "total": 52, "level": "ok",
                                       "age_s": round(self.p.now[0] - self.read_t[n], 1), "drinks": self.drinks[n],
                                       "drink_stacks": self.stacks[n]}
        if together:
            snap = T.read_all(self.p.tmp / "trade")
            with mock.patch("decide.runner.trade_mod.read_all", lambda base, problems=None: copy.deepcopy(snap)):
                res = self.p.round(order=order, dt=dt)
        else:
            res = self.p.round(order=order, dt=dt)
        for n, d in res.items():
            if act(d).get("do", "").startswith("trade_"):
                self.log.append((self.p.seq, n, act(d)))
        return res

    def rounds(self, k, **kw):
        out = []
        for _ in range(k):
            out.append(self.round(**kw))
        return out

    def g(self, name):
        return self.p.guards[name]

    def lines(self, name, kind=None):
        f = self.g(name).log_path
        rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []
        return [r for r in rows if r.get("trade") and (kind is None or r["trade"] == kind)]

    def sent(self, name, do=None):
        return [a for _s, n, a in self.log if n == name and (do is None or a["do"] == do)]

    def state(self, name="Owenfrost"):
        return (self.g(name).memory.get("trade") or {}).get("state")

    def until_state(self, state, name="Owenfrost", k=12, **kw):
        for _ in range(k):
            self.round(**kw)
            if self.state(name) == state:
                return True
        return False

    def file(self, name):
        return snapshot.read(self.p.tmp / "trade" / f"{name}.json")


class Flow(unittest.TestCase):
    def test_four_waters_to_owenheal_end_to_end(self):
        h = Hand()
        self.assertTrue(h.until_state("done", k=15))
        self.assertEqual(h.w.done, [{"from": "Owenfrost", "to": "Owenheal", "items": [[WATER, NAME, 4]]}])
        self.assertEqual([a["do"] for a in h.sent("Owenfrost")],
                         ["trade_open", "trade_offer", "trade_accept_if", "trade_accept_if"])
        self.assertEqual([a.get("step") for a in h.sent("Owenfrost", "trade_accept_if")], ["accept", "confirm"])
        self.assertEqual(h.sent("Owenfrost", "trade_offer")[0]["count"], 4, "split off the stack of 12")
        self.assertEqual([a["do"] for a in h.sent("Owenheal")], ["trade_open", "trade_accept_if"])
        self.assertEqual(h.sent("Owenlight"), [], "one hand-off at a time; Owenlight has 5")
        self.assertEqual([x["trade"] for x in h.lines("Owenfrost") if x["trade"] != "skip"],
                         ["start", "opened", "offered", "done"])
        h.round()
        self.assertEqual([x["trade"] for x in h.lines("Owenheal")], ["seen", "opened", "accepted", "done"])
        self.assertEqual(h.state("Owenheal"), "done")
        start = h.lines("Owenfrost", "start")[0]
        self.assertEqual((start["to"], start["count"], start["his_water"], start["my_water"], start["split"]),
                         ("Owenheal", 4, 0, 12, True))
        self.assertLessEqual(h.lines("Owenfrost", "done")[0]["after_s"], H.TOTAL_S)
        self.assertEqual(mage.stock(_ctx(h, "Owenfrost")), 8, "12 - 4: its own count dropped")
        # each file has one writer: its own name, its own part
        self.assertEqual((h.file("Owenfrost")["self"], h.file("Owenfrost")["trade"]["to"]), ("Owenfrost", "Owenheal"))
        self.assertEqual((h.file("Owenheal")["self"], h.file("Owenheal")["trade"]["from"]), ("Owenheal", "Owenfrost"))

    def test_all_guards_reading_at_once(self):
        """The real timing: every step is seen one round later; still well inside TOTAL_S at one round a second."""
        h = Hand()
        k = 0
        while h.state() != "done" and k < 20:
            h.round(together=True)
            k += 1
        self.assertEqual(h.state(), "done")
        self.assertEqual(len(h.w.done), 1)
        done = h.lines("Owenfrost", "done")[0]
        self.assertLessEqual(done["after_s"], H.TOTAL_S / 2, f"{done['after_s']} s, {k} rounds")
        h.rounds(2, together=True)
        self.assertEqual(h.state("Owenheal"), "done")

    def test_a_split_that_gives_fewer_counts_what_was_given(self):
        h = Hand()
        h.w.bags["Owenfrost"][WATER][1] = 3   # the server's stack has 3 left (the bag read said 12)
        self.assertTrue(h.until_state("done", k=15))
        self.assertEqual(h.w.done[0]["items"], [[WATER, NAME, 3]], "3 <= 4: both checks let it through")
        self.assertEqual(h.lines("Owenfrost", "done")[0]["count"], 3)
        self.assertEqual(mage.stock(_ctx(h, "Owenfrost")), 9, "12 - 3, not 12 - 4")

    def test_no_offer_before_he_opened(self):
        h = Hand()
        self.assertTrue(h.until_state("opening"))
        h.rounds(4, order=("Owentank", "Owenfrost"))   # the window is open (one interact), his guard is silent
        self.assertEqual(h.sent("Owenfrost", "trade_offer"), [], "his file never said opened")
        self.assertEqual(h.state(), "opening")

    def test_no_accept_before_he_accepted(self):
        h = Hand()
        self.assertTrue(h.until_state("offered", order=("Owentank", "Owenheal", "Owenfrost")))
        h.rounds(4, order=("Owentank", "Owenfrost"))
        self.assertEqual(h.sent("Owenfrost", "trade_accept_if"), [], "he has not accepted")
        self.assertEqual(h.state(), "offered")

    def test_when_both_have_to_interact(self):
        h = Hand(both=True)
        self.assertTrue(h.until_state("done", k=15))
        self.assertEqual(len(h.w.done), 1)
        self.assertEqual([t for n, t in h.w.tools("Owenheal") if t == "interact"], ["interact"],
                         "the window opened only after the receiver interacted back")

    def test_both_short_each_logs_its_done(self):
        """review item 6: the mage starts Owenlight's in the round Owenheal's ended; Owenheal still learns it was done
        (the file keeps the previous one's end in "last")."""
        h = Hand(light_water={NAME: 1})
        for _ in range(30):
            h.round()
            if len(h.w.done) == 2:
                break
        h.rounds(3)
        self.assertEqual([d["to"] for d in h.w.done], ["Owenheal", "Owenlight"])
        for n in ("Owenheal", "Owenlight"):
            self.assertEqual([x["trade"] for x in h.lines(n)], ["seen", "opened", "accepted", "done"], n)

    def test_no_gift_again_before_his_next_bag_read(self):
        h = Hand()
        h.until_state("done", k=15)
        h.rounds(3)
        self.assertEqual(len(h.sent("Owenfrost", "trade_open")), 1)
        self.assertIn("after_gift", [x["rule"] for x in h.lines("Owenfrost", "skip") if x["to"] == "Owenheal"])
        h.read_bags("Owenheal", {NAME: 4})       # the read shows the 4
        h.rounds(3)
        self.assertEqual(len(h.sent("Owenfrost", "trade_open")), 1, "he has 4 now")
        h.read_bags("Owenheal", {NAME: 1})       # he drank 3
        h.rounds(3)
        self.assertEqual(len(h.sent("Owenfrost", "trade_open")), 2, "a newer read short again: another hand-off")

    def test_after_a_wiped_memory_both_bag_reads_first(self):
        """review item 2: a death / 6 s unreadable / restart forgets the gift; no new one before his and its own next
        bag read."""
        for first, second in (("Owenheal", "Owenfrost"), ("Owenfrost", "Owenheal")):
            h = Hand()
            h.until_state("done", k=15)
            h.g("Owenfrost").forget(h.p.now[0])
            h.rounds(3)
            self.assertEqual(len(h.sent("Owenfrost", "trade_open")), 1)
            self.assertIn("after_reset", [x["rule"] for x in h.lines("Owenfrost", "skip")])
            h.read_bags(first, {} if first == "Owenheal" else {NAME: 8})   # (his read: say it still shows none)
            h.rounds(3)
            self.assertEqual(len(h.sent("Owenfrost", "trade_open")), 1, f"{second}'s read is still from before")
            h.read_bags(second, {} if second == "Owenheal" else {NAME: 8})
            h.rounds(3)
            self.assertEqual(len(h.sent("Owenfrost", "trade_open")), 2, "both read again: it may give")

    def test_another_hands_window_is_not_taken_over(self):
        """review item 4: a window between them that the guard did not open: no offer, no accept, no cancel."""
        h = Hand()
        h.w.open("Owenheal", "Owenfrost")
        h.rounds(4)
        self.assertEqual([a["do"] for a in h.sent("Owenfrost")], ["trade_open"])
        self.assertEqual(h.lines("Owenfrost", "cancel")[-1]["why"], "open_failed")
        self.assertNotIn("trade_cancel", [t for _n, t in h.w.tools()])
        self.assertNotIn("trade_offer_item", [t for _n, t in h.w.tools()])
        self.assertIsNotNone(h.w.win)

    def test_a_guard_stopping_mid_hand_off_cancels_it(self):
        """review item 7: the window is closed and the file says null, for the giver and for a receiver."""
        h = Hand()
        h.until_state("opening")
        h.round()
        self.assertIsNotNone(h.w.win)
        res = h.g("Owenfrost").end_trade()
        self.assertEqual((res["ok"], res["cancelled"]), (True, "now"))
        self.assertIsNone(h.w.win)
        self.assertIsNone(h.file("Owenfrost")["trade"])
        self.assertEqual(h.lines("Owenfrost", "stopped")[-1]["step"], "opening")
        h = Hand()
        h.until_state("opened", name="Owenheal")
        res = h.g("Owenheal").end_trade()
        self.assertEqual(res["cancelled"], "now")
        self.assertEqual(h.w.calls[-1][:2], ("Owenheal", "trade_cancel"))
        self.assertIsNone(h.file("Owenheal")["trade"])
        self.assertIsNone(h.g("Owentank").end_trade(), "nothing running: nothing sent")
        h = Hand()
        h.until_state("opening")
        h.round()
        with mock.patch("decide.runner.stopping", lambda g: True):
            h.g("Owenfrost").run()            # the guard's exit path calls it
        self.assertIsNone(h.w.win)
        self.assertIsNone(h.file("Owenfrost")["trade"])

    def test_off_by_default(self):
        h = Hand(on=False)
        h.rounds(6)
        self.assertEqual((h.log, h.lines("Owenfrost")), ([], []), "no hand-off, no skip lines")
        self.assertIsNone(h.file("Owenfrost")["trade"])
        live = json.loads((Path(mage.__file__).parents[1] / "config.json").read_text(encoding="utf-8"))
        self.assertIs(live["Owenfrost"].get("water_handoff"), False, "the shipped decide/config.json: off")


def _ctx(h, name):
    """A context of `name`'s last round (for the helpers that need one)."""
    from decide.context import Context
    return Context(copy.deepcopy(h.info[name]), h.g(name).memory, h.g(name).executor, now=h.p.now[0])


class Start(unittest.TestCase):
    """One test per GIVE_START row: with that condition off, no trade_open and the row's skip line."""

    def blocked(self, rule, setup, rounds=3, who="Owenheal"):
        h = Hand()
        setup(h)
        h.rounds(rounds)
        self.assertEqual(h.sent("Owenfrost", "trade_open"), [], rule)
        self.assertIn(rule, [x["rule"] for x in h.lines("Owenfrost", "skip") if x["to"] == who], rule)
        return h

    def test_needs_water(self):
        h = Hand(heal_water={NAME: 2})
        h.rounds(4)
        self.assertEqual((h.log, [x for x in h.lines("Owenfrost") if x["to"] == "Owenheal"]), ([], []),
                         "2 drinks: no need, no skip line either")
        h = Hand(heal_water={"Melon Juice": 1, "Morning Glory Dew": 5})
        h.rounds(4)
        self.assertEqual(len(h.sent("Owenfrost", "trade_open")), 1, "Morning Glory Dew needs level 45: not his")

    def test_bags_never_read_is_no_need(self):
        h = Hand()
        h.drinks["Owenheal"] = None
        h.rounds(4)
        self.assertEqual(h.log, [])

    def test_after_gift(self):
        self.blocked("after_gift", lambda h: h.g("Owenfrost").memory.setdefault("give_done", {}).update(
            Owenheal=h.p.now[0] - 5))

    def test_backoff(self):
        self.blocked("backoff", lambda h: h.g("Owenfrost").memory.setdefault("give_fail", {}).update(
            Owenheal={"n": 1, "until": h.p.now[0] + 30}))

    def test_main_walking(self):
        h = Hand()
        for k in range(4):
            h.p.set("Owentank", pos=(k * 4.0, 0.0, 0.0))
            h.round()
        self.assertEqual(h.sent("Owenfrost", "trade_open"), [])
        self.assertIn("main_walking", [x["rule"] for x in h.lines("Owenfrost", "skip")])

    def test_main_walking_slowly(self):
        h = Hand()
        for k in range(5):
            h.p.set("Owentank", pos=(k * 2.0, 0.0, 0.0))   # 2 yd/s: module 2 still says idle (travelling from 3)
            h.round()
        self.assertEqual(h.sent("Owenfrost", "trade_open"), [])
        self.assertIn("main_walking", [x["rule"] for x in h.lines("Owenfrost", "skip")])

    def test_travel_not_idle(self):
        with mock.patch("decide.trees.shared.travel", lambda c: {"hold": False, "state": "error", "main_speed_yd_s": None}):
            self.blocked("main_walking", lambda h: None)

    def test_receiver_here(self):
        self.blocked("receiver_here", lambda h: h.p.set("Owenheal", alive=False))

    def test_receiver_drinking(self):
        self.blocked("receiver_drinking", lambda h: h.p.set("Owenheal", auras=["Drink"]))

    def test_moving(self):
        h = Hand()
        for k in range(4):
            h.p.set("Owenheal", pos=(4.0 + (k % 2) * 1.5, 3.0, 0.0))
            h.round()
        self.assertEqual(h.sent("Owenfrost", "trade_open"), [])
        self.assertIn("moving", [x["rule"] for x in h.lines("Owenfrost", "skip")])

    def test_moving_the_mage_itself(self):
        h = Hand()
        for k in range(4):
            h.p.set("Owenfrost", pos=(3.0, (k % 2) * 1.5, 0.0))
            h.round()
        self.assertEqual(h.sent("Owenfrost", "trade_open"), [])

    def test_distance(self):
        h = self.blocked("distance", lambda h: h.p.set("Owenheal", pos=(3.0, 8.5, 0.0)))
        self.assertIn("8.5 yd", [x["detail"] for x in h.lines("Owenfrost", "skip") if x["rule"] == "distance"][0])

    def test_party_hp(self):
        self.blocked("party_hp", lambda h: h.p.set("Owentank", hp=65), rounds=2)

    def test_receiver_bags(self):
        self.blocked("receiver_bags", lambda h: h.free.update(Owenheal=0))

    def test_item(self):
        self.blocked("item", lambda h: h.stacks["Owenfrost"][NAME].update(id=None))

    def test_spare_keeps_four(self):
        self.blocked("spare", lambda h: h.drinks["Owenfrost"].update({NAME: 4}))
        h = Hand(mage_water={NAME: 6})
        h.rounds(3)
        self.assertEqual([a["count"] for a in h.sent("Owenfrost", "trade_offer")] or
                         [x["count"] for x in h.lines("Owenfrost", "start")], [2], "6: gives 2, keeps 4")

    def test_split_needs_a_free_slot(self):
        self.blocked("split", lambda h: h.free.update(Owenfrost=0))

    def test_no_free_slot_and_two_stacks_gives_nothing(self):
        """Which of two stacks goes whole cannot be chosen (trade_offer_item takes the template id)."""
        def setup(h):
            h.free.update(Owenfrost=0)
            h.stacks["Owenfrost"][NAME]["stacks"] = [8, 4]
        self.blocked("split", setup)

    def test_receiver_live(self):
        """review item 8: a receiver whose guard is not running, or runs as a dry run, gets no trade window."""
        h = Hand()
        h.rounds(4, order=("Owentank", "Owenfrost", "Owenlight"))   # Owenheal's guard does not run
        self.assertEqual(h.sent("Owenfrost", "trade_open"), [])
        self.assertIn("receiver_live", [x["rule"] for x in h.lines("Owenfrost", "skip")])
        h = Hand()
        h.g("Owenheal").dry_run = True     # its decision file says dry_run
        h.rounds(4)
        self.assertEqual(h.sent("Owenfrost", "trade_open"), [])
        self.assertIn("receiver_live", [x["rule"] for x in h.lines("Owenfrost", "skip")])
        h = Hand(heal_water={NAME: 3})
        h.rounds(2)                          # his guard ran (its file exists) ...
        h.rounds(6, order=("Owentank", "Owenfrost", "Owenlight"))   # ... and stopped 6 s ago
        h.read_bags("Owenheal", {})
        h.rounds(3, order=("Owentank", "Owenfrost", "Owenlight"))
        self.assertEqual(h.sent("Owenfrost", "trade_open"), [], "a stale decision file: not running")
        self.assertIn("receiver_live", [x["rule"] for x in h.lines("Owenfrost", "skip")])

    def test_a_single_stack_of_exactly_the_count_goes_whole(self):
        h = Hand(mage_water={NAME: 4, FRESH_NAME: 6}, mage_free=0)
        self.assertTrue(h.until_state("done", k=15))
        offer = h.sent("Owenfrost", "trade_offer")[0]
        self.assertNotIn("count", offer, "the whole stack of 4, no split")
        self.assertEqual(h.w.done[0]["items"], [[WATER, NAME, 4]])

    def test_order_owenheal_first_then_owenlight(self):
        h = Hand(light_water={NAME: 1})
        for _ in range(15):
            h.round()
            if h.w.done:
                break
        self.assertEqual([d["to"] for d in h.w.done], ["Owenheal"], "Owenheal first")
        self.assertEqual(h.sent("Owenfrost", "trade_open")[0]["target"], "2137")
        h.rounds(12)
        self.assertEqual([d["to"] for d in h.w.done], ["Owenheal", "Owenlight"], "then Owenlight")
        self.assertEqual(mage.stock(_ctx(h, "Owenfrost")), 4, "12 - 4 - 4: it keeps its 4")

    def test_owenlight_when_owenheal_cannot(self):
        h = Hand(light_water={NAME: 1})
        h.p.set("Owenheal", pos=(3.0, 9.0, 0.0))
        h.until_state("done", k=15)
        self.assertEqual([d["to"] for d in h.w.done], ["Owenlight"])

    def test_not_in_a_fight(self):
        h = Hand()
        h.p.set("Owentank", combat=True)
        h.rounds(4)
        self.assertEqual(h.log, [])

    def test_the_table(self):
        self.assertEqual([r for r, _ in mage.GIVE_START],
                         ["after_gift", "after_reset", "backoff", "main_walking", "receiver_here", "receiver_drinking",
                          "moving", "distance", "party_hp", "receiver_bags", "item", "spare", "split", "receiver_live"])
        b = next(n for n in mage.TREE.children if n.name == "B_out_of_combat")
        names = [n.name for n in b.children]
        self.assertEqual(names[names.index("restock") + 1:], ["handoff", "follow_stalled", "follow_main"])


class Cancel(unittest.TestCase):
    """One test per GIVE_CANCEL row: a running hand-off is cancelled at once (trade_cancel), the row named."""

    def running(self, state="opening", **kw):
        """A hand-off in `state`; Owenheal's guard steps before the mage's, so it has not answered that state yet."""
        h = Hand(**kw)
        self.assertTrue(h.until_state(state, k=12, order=("Owentank", "Owenheal", "Owenfrost", "Owenlight")), state)
        return h

    def cancelled(self, h, rule, kind="cancel", order=None):
        res = h.round(**({"order": order} if order else {}))
        a = act(res["Owenfrost"])
        self.assertEqual((a.get("do"), node(res["Owenfrost"])), ("trade_cancel", "cancel"), rule)
        self.assertIn(rule, a["why"])
        line = h.lines("Owenfrost", kind)[-1]
        self.assertEqual(line["why"], rule)
        self.assertEqual(h.state(), kind)
        self.assertGreaterEqual(h.g("Owenfrost").memory["give_fail"]["Owenheal"]["until"], h.p.now[0] + 50,
                                "failed: 60 s off")
        return h

    def test_switch_off(self):
        h = self.running()
        h.p.settings = {}
        self.cancelled(h, "switch_off")

    def test_fight(self):
        h = self.running()
        h.p.set("Owentank", combat=True)
        self.cancelled(h, "fight")

    def test_retreat(self):
        h = self.running()
        with mock.patch("decide.trees.shared.retreat_on", lambda c: True):
            self.cancelled(h, "retreat")

    def test_travel_hold(self):
        h = self.running()
        with mock.patch("decide.trees.shared.travel_hold", lambda c: True):
            self.cancelled(h, "travel_hold")

    def test_main_walking(self):
        h = self.running()
        h.p.set("Owentank", pos=(2.0, 0.0, 0.0))
        h.round(order=("Owentank", "Owenheal", "Owenlight"))
        h.p.set("Owentank", pos=(6.0, 0.0, 0.0))
        self.cancelled(h, "main_walking")

    def test_receiver_gone(self):
        h = self.running()
        h.p.set("Owenheal", alive=False)
        self.cancelled(h, "receiver_gone")

    def test_declined(self):
        h = self.running("offered")
        h.w.win["gold"]["Owenfrost"] = 1    # someone put gold in: the receiver's check fails
        h.rounds(2, order=("Owentank", "Owenheal", "Owenlight"))   # it checks, then learns the answer
        self.assertEqual(h.state("Owenheal"), "declined")
        dec = h.lines("Owenheal", "declined")[-1]
        self.assertEqual((dec["why"], dec["cancelled"]), ("declined", True))
        self.assertIn("theirs_gold 1", dec["reasons"])
        self.assertIsNone(h.w.win, "the receiver cancelled it")
        self.cancelled(h, "declined")
        self.assertEqual(h.w.done, [])

    def test_moved(self):
        h = self.running()
        h.p.set("Owenheal", pos=(4.0, 6.5, 0.0))
        self.cancelled(h, "moved")

    def test_drinking(self):
        h = self.running()
        h.p.set("Owenheal", auras=["Drink"])
        self.cancelled(h, "drinking")

    def test_the_mage_drinks(self):
        h = self.running()
        h.p.set("Owenfrost", auras=["Drink"], mana_pct=100)   # full: no rest, only the aura
        self.cancelled(h, "drinking")

    def test_the_mage_rests(self):
        h = self.running()
        h.p.set("Owenfrost", mana_pct=30)    # below 40 %: its rest starts
        self.cancelled(h, "drinking")

    def test_the_mage_moved(self):
        h = self.running()
        h.p.set("Owenfrost", pos=(3.0, 3.5, 0.0))
        self.cancelled(h, "moved")

    def test_open_timeout(self):
        h = Hand()
        h.until_state("opening")
        for _ in range(int(H.OPEN_S) - 1):
            h.round(order=("Owentank", "Owenfrost"))   # Owenheal's guard does not answer
        self.cancelled(h, "open_timeout", "timeout", order=("Owentank", "Owenfrost"))

    def test_accept_timeout(self):
        h = self.running("offered")
        for _ in range(int(H.ACCEPT_S) - 1):
            h.round(order=("Owentank", "Owenfrost"))
        self.cancelled(h, "accept_timeout", "timeout", order=("Owentank", "Owenfrost"))

    def test_timeout(self):
        h = Hand()
        h.w.ignore.add(("Owenheal", "trade_accept"))   # his accept never lands: the window stays open
        self.assertTrue(h.until_state("accepted", k=12))
        k = 0
        while h.state() == "accepted" and k < 30:
            res = h.round()
            k += 1
        self.assertEqual(h.state(), "timeout")
        self.assertEqual(act(res["Owenfrost"])["do"], "trade_cancel")
        self.assertEqual(h.lines("Owenfrost", "timeout")[-1]["why"], "timeout")
        self.assertIsNone(h.w.win)
        self.assertEqual(h.w.done, [])

    def test_a_cancel_after_its_accept_counts_as_given(self):
        """review item 1: the trade completed when it accepted; a cancel row the round after (the main walks off) must
        not book it as nothing given: no gift again before his next bag read, its own count down by 4."""
        h = self.running("offered")
        h.rounds(2, order=("Owentank", "Owenheal", "Owenlight"))   # he accepts and learns it
        res = h.round()
        self.assertEqual(act(res["Owenfrost"]).get("step"), "accept")
        self.assertEqual(len(h.w.done), 1, "both accepted: traded")
        h.p.set("Owentank", combat=True)   # the round it learns its accept: a cancel row holds
        res = h.round()
        self.assertEqual(act(res["Owenfrost"])["do"], "trade_cancel")
        line = h.lines("Owenfrost", "cancel")[-1]
        self.assertEqual((line["why"], line["given"], line["count"]), ("fight", "unsure", 4))
        self.assertNotIn("retry_in_s", line)
        m = h.g("Owenfrost").memory
        self.assertIn("Owenheal", m["give_done"])
        self.assertNotIn("Owenheal", m.get("give_fail") or {})
        self.assertEqual(mage.stock(_ctx(h, "Owenfrost")), 8)
        self.assertTrue(h.file("Owenfrost")["trade"]["unsure"])
        h.p.set("Owentank", combat=False)
        h.p.now[0] += 70
        h.rounds(6)
        self.assertEqual(len(h.w.done), 1, "not given again on the old bag read")

    def test_an_accept_lost_in_transport_counts_as_given(self):
        h = self.running("offered")
        h.rounds(2, order=("Owentank", "Owenheal", "Owenlight"))   # he accepts
        h.w.raise_on[("Owenfrost", "trade_accept")] = TimeoutError("read timed out")
        h.rounds(2)
        line = h.lines("Owenfrost", "cancel")[-1]
        self.assertEqual((line["why"], line["given"]), ("accept_transport", "unsure"))
        self.assertIn("Owenheal", h.g("Owenfrost").memory["give_done"])

    def test_backoff_doubles(self):
        h = self.running()
        h.p.set("Owentank", combat=True)
        h.round()
        f = h.g("Owenfrost").memory["give_fail"]["Owenheal"]
        self.assertEqual(f["n"], 1)
        h.p.set("Owentank", combat=False)
        h.rounds(5)
        h.p.now[0] = f["until"] + 1
        self.assertTrue(h.until_state("opening", k=4))
        h.p.set("Owentank", combat=True)
        h.round()
        f = h.g("Owenfrost").memory["give_fail"]["Owenheal"]
        self.assertEqual((f["n"], round(f["until"] - h.p.now[0] + 1)), (2, 120), "twice as long")
        self.assertEqual(h.lines("Owenfrost", "cancel")[-1]["retry_in_s"], 120)
        h.g("Owenfrost").memory["give_fail"]["Owenheal"]["n"] = 9
        h.p.set("Owentank", combat=False)
        h.rounds(5)
        h.p.now[0] = h.g("Owenfrost").memory["give_fail"]["Owenheal"]["until"] + 1
        h.until_state("opening", k=4)
        h.p.set("Owentank", combat=True)
        h.round()
        self.assertEqual(h.lines("Owenfrost", "cancel")[-1]["retry_in_s"], H.BACKOFF_MAX_S, "10 min at most")

    def test_the_tables(self):
        self.assertEqual([r for r, _ in mage.GIVE_CANCEL],
                         ["switch_off", "fight", "retreat", "travel_hold", "main_walking", "receiver_gone", "declined",
                          "moved", "drinking", "open_timeout", "accept_timeout", "timeout"])
        w = mage.TREE.children[1]
        self.assertEqual((w.name, [n.name for n in w.children]), ("W_handoff", [r for r, *_ in mage.GIVE]))
        self.assertEqual([r for r, *_ in mage.GIVE], ["cancel", "offer", "accept", "confirm", "wait"])
        self.assertEqual(mage.TREE.children[0].name, "A_breath", "only surfacing comes before it")


def put_offer(h, **over):
    """Owenfrost's file as the mage would write it (its guard left out of the rounds)."""
    part = {"id": "Owenfrost-1", "to": "Owenheal", "to_id": "2137", "item": WATER, "name": NAME, "count": 4,
            "state": "opening", "t0": h.p.now[0], "t": h.p.now[0], **over}
    T.write("Owenfrost", part, h.p.now[0], h.p.tmp / "trade")
    return part


class Receiver(unittest.TestCase):
    ORDER = ("Owentank", "Owenheal", "Owenlight")

    def test_answers_a_fresh_offer_from_the_mage(self):
        h = Hand()
        put_offer(h)
        h.rounds(2, order=self.ORDER)
        self.assertEqual([a["do"] for a in h.sent("Owenheal")], ["trade_open"])
        self.assertEqual(h.sent("Owenheal")[0]["target"], "2138")
        self.assertEqual(h.file("Owenheal")["trade"]["state"], "opened")

    def test_only_owenfrosts_file(self):
        h = Hand()
        part = {"id": "Owenblade-1", "to": "Owenheal", "to_id": "2137", "item": WATER, "name": NAME, "count": 4,
                "state": "opening", "t0": h.p.now[0], "t": h.p.now[0]}
        T.write("Owenblade", part, h.p.now[0], h.p.tmp / "trade")
        h.rounds(3, order=self.ORDER)
        self.assertEqual(h.log, [])

    def test_a_stale_or_bad_offer_is_ignored(self):
        for over in ({"t0": -H.OFFER_TTL_S - 1}, {"name": "Hearthstone"}, {"count": 5}, {"count": 0}, {"item": "2136"},
                     {"to": "Owenblade"}, {"state": "done"}, {"id": ""}):
            h = Hand()
            if "t0" in over:
                over = {"t0": h.p.now[0] + over["t0"]}
            put_offer(h, **over)
            h.rounds(2, order=self.ORDER)
            self.assertEqual(h.log, [], over)

    def test_what_counts_as_an_offer(self):
        from types import SimpleNamespace
        now = 5000.0
        good = {"id": "Owenfrost-1", "to": "Owenheal", "item": WATER, "name": NAME, "count": 4, "state": "offered",
                "t0": now - 3}
        ctx = lambda name, part: SimpleNamespace(name=name, now=now, trades={"Owenfrost": {"ts": now, "trade": part}})  # noqa: E731
        self.assertEqual(H.offer(ctx("Owenheal", good)), good)
        self.assertIsNone(H.offer(ctx("Owenblade", dict(good, to="Owenblade"))), "only Owenheal and Owenlight take")
        for over in ({"t0": now + 50}, {"item": 0}, {"item": True}, {"count": True}, {"state": "seen"}):
            self.assertIsNone(H.offer(ctx("Owenheal", dict(good, **over))), over)
        self.assertIsNone(H.offer(SimpleNamespace(name="Owenheal", now=now, trades={"Owenblade": {"trade": good}})))

    def test_owenlight_answers_too_and_only_its_own(self):
        h = Hand()
        put_offer(h, to="Owenlight", to_id="2135")
        h.rounds(2, order=self.ORDER)
        self.assertEqual(([a["do"] for a in h.sent("Owenlight")], h.sent("Owenheal")), (["trade_open"], []))

    def test_someone_elses_window_is_declined_untouched(self):
        h = Hand()
        h.w.open("Owenheal", "Owenblade")
        put_offer(h, state="offered")
        h.rounds(2, order=self.ORDER)
        self.assertEqual([a["do"] for a in h.sent("Owenheal")], ["trade_accept_if"])
        dec = h.lines("Owenheal", "declined")[-1]
        self.assertEqual((dec["why"], dec.get("cancelled")), ("busy", None))
        self.assertEqual(h.w.win["b"], "Owenblade", "not cancelled")
        self.assertNotIn("trade_cancel", [t for _n, t in h.w.tools()])

    def test_the_heal_comes_first(self):
        h = Hand()
        put_offer(h)
        h.p.set("Owentank", hp=50)
        res = h.round(order=self.ORDER)
        self.assertEqual((act(res["Owenheal"]).get("do"), node(res["Owenheal"])), ("cast", "heal_below_70"))

    def test_waits_without_buffs_or_follow(self):
        h = Hand()
        put_offer(h)
        h.rounds(2, order=self.ORDER)
        res = h.round(order=self.ORDER)
        self.assertEqual((res["Owenheal"]["action"], res["Owenheal"]["by"]),
                         (None, "Owenheal/B_out_of_combat/W_handoff/wait"), "no buff, no follow while it waits")

    def test_the_paladin_not_in_a_fight(self):
        h = Hand()
        put_offer(h, to="Owenlight", to_id="2135")
        h.p.set("Owentank", combat=True)
        h.rounds(2, order=self.ORDER)
        self.assertEqual(h.sent("Owenlight"), [])
        w = next(n for n in paladin.TREE.children if n.name == "W_handoff")
        self.assertEqual([n.name for n in w.children], [r for r, *_ in H.RECEIVE])

    def test_the_offer_ends(self):
        h = Hand()
        put_offer(h)
        h.rounds(2, order=self.ORDER)
        put_offer(h, state="cancel", why="fight")
        h.round(order=self.ORDER)
        end = h.lines("Owenheal", "end")[-1]
        self.assertEqual((end["why"], end["was"]), ("fight", "opened"))
        self.assertEqual(h.state("Owenheal"), "end")

    def test_done_only_after_it_accepted(self):
        h = Hand()
        put_offer(h)
        h.rounds(2, order=self.ORDER)
        put_offer(h, state="done")      # the mage says done, but this receiver never accepted
        h.round(order=self.ORDER)
        self.assertEqual((h.state("Owenheal"), h.lines("Owenheal", "done")), ("end", []))
        self.assertEqual(h.lines("Owenheal", "end")[-1]["why"], "done")

    def test_the_tables(self):
        self.assertEqual([r for r, *_ in H.RECEIVE], ["open", "accept", "wait"])
        b = next(n for n in healer.TREE.children if n.name == "B_out_of_combat")
        names = [n.name for n in b.children]
        self.assertEqual(names[names.index("heal_below_70"):],
                         ["heal_below_70", "W_handoff", "buffs", "follow_stalled", "follow_main"])


if __name__ == "__main__":
    unittest.main()
