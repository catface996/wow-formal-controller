"""The water hand-off's infrastructure (2026-12-08, docs/design-water-handoff-20261208.md): the executor's four trade
actions (decide/execute.py TRADE), the trade window check (decide/trade.py view / check), the hand-off files (one
writer each, dry runs apart) and that a trade action never pairs with another in one round (decide/pairing.py).
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from collector import mcp, snapshot
from decide import execute, pairing, runner
from decide import trade as T
from decide.execute import Executor
from decide.tests.test_decide import FakeGame, guard_info
from decide.tests.tradeworld import TradeWorld
from decide.tree import HOLD, Group, Rule
from common.tests.test_common import member

IDS = {"Owentank": "2136", "Owenlight": "2135", "Owenheal": "2137", "Owenfrost": "2138", "Owenblade": "2139"}
WATER, FRESH = 2136, 2288
NAME = "Conjured Purified Water"


def world(**kw):
    bags = {"Owenfrost": {WATER: [NAME, 12], 6948: ["Hearthstone", 1]}, "Owenheal": {6948: ["Hearthstone", 1]}}
    return TradeWorld(IDS, bags=bags, **kw)


def ex_for(w, name, dry_run=False, party=True):
    return Executor("x", client_factory=lambda s: w.client(name), dry_run=dry_run,
                    party_ids=IDS.values() if party else ())


def expect_get(count=4, item=WATER, name=NAME, partner="2138", partner_name="Owenfrost"):
    """The receiver's check: the mage, the named water, at most count; nothing of its own."""
    return {"do": "trade_accept_if", "expect": {"partner": partner, "partner_name": partner_name, "give": [],
                                                "get": [{"item": item, "name": name, "count": count}]}}


def expect_give(count=4, partner="2137"):
    return {"do": "trade_accept_if", "expect": {"partner": partner, "partner_name": "Owenheal", "get": [],
                                                "give": [{"item": WATER, "name": NAME, "count": count}]}}


class Actions(unittest.TestCase):
    def test_only_the_four_trade_actions_are_new(self):
        self.assertEqual(set(execute.ACTIONS) - {"cast", "use_item", "attack", "stop_attack", "move", "follow",
                                                 "stop_follow", "unstuck",    # unstuck: breath.py, 2026-12-12
                                                 "leave_transport"},          # breath.py aboard_leave, 2026-12-13
                         {"trade_open", "trade_offer", "trade_accept_if", "trade_cancel"})
        r = ex_for(world(), "Owenfrost").execute({"do": "trade_accept"})
        self.assertFalse(r["ok"])
        self.assertIn("unknown action", r["error"], "trade_accept on its own is no action: only after the check")

    def test_a_trade_with_anyone_but_a_party_member_is_refused_without_a_call(self):
        w = world()
        for a in ({"do": "trade_open", "target": "9999"}, {"do": "trade_offer", "partner": "9999", "item": WATER},
                  {"do": "trade_cancel", "partner": "9999"}, expect_get(partner="9999")):
            r = ex_for(w, "Owenfrost").execute(a)
            self.assertFalse(r["ok"], a)
            self.assertIn("not a party member", r["error"])
        r = ex_for(w, "Owenfrost", party=False).execute({"do": "trade_open", "target": "2137"})
        self.assertIn("no party ids", r["error"], "no party ids given: every trade action refused")
        self.assertEqual(w.calls, [])

    def test_bad_arguments(self):
        e = ex_for(world(), "Owenfrost")
        for a in ({"do": "trade_offer", "partner": "2137", "item": "2136"},
                  {"do": "trade_offer", "partner": "2137", "item": WATER, "count": 0},
                  {"do": "trade_offer", "partner": "2137", "item": WATER, "count": 21},
                  {"do": "trade_accept_if"},
                  {"do": "trade_accept_if", "expect": {"partner": "2137", "give": [{"item": WATER, "count": 4}] * 2}},
                  {"do": "trade_accept_if", "expect": {"partner": "2137", "get": [{"item": WATER, "count": 99}]}}):
            r = e.execute(a)
            self.assertFalse(r["ok"], a)
            self.assertIn("bad trade_", r["error"])


class Open(unittest.TestCase):
    def test_not_trading_interacts(self):
        w = world()
        r = ex_for(w, "Owenfrost").execute({"do": "trade_open", "target": "2137"})
        self.assertTrue(r["ok"])
        self.assertEqual((r["open"], w.tools("Owenfrost")), ("interact", [("Owenfrost", "trade_status"),
                                                                         ("Owenfrost", "interact")]))
        self.assertTrue(w.window("Owenheal"), "the window opened (the fake opens on one interact)")

    def test_open_with_him_already_sends_nothing_more(self):
        w = world()
        w.open("Owenfrost", "Owenheal")
        r = ex_for(w, "Owenheal").execute({"do": "trade_open", "target": "2138", "join": True})
        self.assertTrue(r["ok"])
        self.assertEqual((r["open"], w.tools()), ("already", [("Owenheal", "trade_status")]))

    def test_the_giver_does_not_take_over_an_open_window(self):
        """review-water-handoff-20261208 item 4: a window with him that this guard did not open is another hand's."""
        w = world()
        w.open("Owenfrost", "Owenheal")
        r = ex_for(w, "Owenfrost").execute({"do": "trade_open", "target": "2137"})
        self.assertEqual((r["ok"], r["why"], w.tools()), (False, "busy", [("Owenfrost", "trade_status")]))
        self.assertIsNotNone(w.win, "left as it was")

    def test_someone_elses_trade_is_not_touched(self):
        w = world()
        w.open("Owenheal", "Owenblade")
        r = ex_for(w, "Owenheal").execute({"do": "trade_open", "target": "2138"})
        self.assertEqual((r["ok"], r["why"], w.tools()), (False, "busy", [("Owenheal", "trade_status")]))
        self.assertEqual(w.win["b"], "Owenblade")

    def test_an_unreadable_window_sends_nothing(self):
        w = world()
        w.status = lambda name: {"trading": True, "partner": "?"}
        r = ex_for(w, "Owenheal").execute({"do": "trade_open", "target": "2138"})
        self.assertEqual((r["ok"], r["why"], len(w.calls)), (False, "status", 1))

    def test_a_transport_error_ends_the_action(self):
        w = world()
        w.raise_on[("Owenfrost", "trade_status")] = TimeoutError("read timed out")
        r = ex_for(w, "Owenfrost").execute({"do": "trade_open", "target": "2137"})
        self.assertEqual((r["ok"], r["why"], w.tools()), (False, "transport", [("Owenfrost", "trade_status")]))

    def test_a_dry_run_calls_nothing(self):
        w = world()
        for a in ({"do": "trade_open", "target": "2137"}, {"do": "trade_offer", "partner": "2137", "item": WATER},
                  expect_get(), {"do": "trade_cancel", "partner": "2137"}):
            r = ex_for(w, "Owenfrost", dry_run=True).execute(a)
            self.assertEqual((r["ok"], r["dry_run"]), (None, True))
        self.assertEqual(w.calls, [], "not even trade_status")


class Offer(unittest.TestCase):
    def test_into_the_open_window_with_count(self):
        w = world()
        w.open("Owenfrost", "Owenheal")
        r = ex_for(w, "Owenfrost").execute({"do": "trade_offer", "partner": "2137", "item": WATER, "count": 4})
        self.assertTrue(r["ok"])
        self.assertEqual(w.calls[-1], ("Owenfrost", "trade_offer_item", {"item": WATER, "count": 4}))
        self.assertEqual(w.win["offer"]["Owenfrost"], [[WATER, NAME, 4]])

    def test_whole_stack_has_no_count(self):
        w = world()
        w.open("Owenfrost", "Owenheal")
        ex_for(w, "Owenfrost").execute({"do": "trade_offer", "partner": "2137", "item": WATER})
        self.assertEqual(w.calls[-1], ("Owenfrost", "trade_offer_item", {"item": WATER}))

    def test_no_window_other_partner_or_his_side_filled_offers_nothing(self):
        w = world()
        r = ex_for(w, "Owenfrost").execute({"do": "trade_offer", "partner": "2137", "item": WATER, "count": 4})
        self.assertEqual(r["why"], "not_open")
        w.open("Owenfrost", "Owenblade")
        r = ex_for(w, "Owenfrost").execute({"do": "trade_offer", "partner": "2137", "item": WATER, "count": 4})
        self.assertEqual(r["why"], "busy")
        w.open("Owenfrost", "Owenheal")
        w.win["offer"]["Owenheal"].append([6948, "Hearthstone", 1])
        r = ex_for(w, "Owenfrost").execute({"do": "trade_offer", "partner": "2137", "item": WATER, "count": 4})
        self.assertEqual(r["why"], "their_side")
        self.assertNotIn("trade_offer_item", [t for _n, t in w.tools()])

    def test_gold_on_his_side_offers_nothing(self):
        w = world()
        w.open("Owenfrost", "Owenheal")
        w.win["gold"]["Owenheal"] = 10
        r = ex_for(w, "Owenfrost").execute({"do": "trade_offer", "partner": "2137", "item": WATER, "count": 4})
        self.assertEqual(r["why"], "their_side")

    def test_already_offered_is_not_offered_twice(self):
        w = world()
        w.open("Owenfrost", "Owenheal")
        w.win["offer"]["Owenfrost"].append([WATER, NAME, 4])
        r = ex_for(w, "Owenfrost").execute({"do": "trade_offer", "partner": "2137", "item": WATER, "count": 4})
        self.assertEqual((r["ok"], r.get("offered")), (True, "already"))
        w.win["offer"]["Owenfrost"] = [[6948, "Hearthstone", 1]]
        r = ex_for(w, "Owenfrost").execute({"do": "trade_offer", "partner": "2137", "item": WATER, "count": 4})
        self.assertEqual(r["why"], "my_side")
        w.win["offer"]["Owenfrost"] = [[WATER, NAME, 2]]
        r = ex_for(w, "Owenfrost").execute({"do": "trade_offer", "partner": "2137", "item": WATER, "count": 4})
        self.assertEqual(r["why"], "my_side", "2 of the 4 in already: not what was meant")
        self.assertNotIn("trade_offer_item", [t for _n, t in w.tools()])

    def test_a_refused_split_is_a_failure(self):
        w = world(free={"Owenfrost": 0})
        w.open("Owenfrost", "Owenheal")
        r = ex_for(w, "Owenfrost").execute({"do": "trade_offer", "partner": "2137", "item": WATER, "count": 4})
        self.assertEqual((r["ok"], r["why"]), (False, "offer"))
        self.assertIn("free bag slot", r["error"])


class AcceptIf(unittest.TestCase):
    """The receiver's check before it accepts (design: partner Owenfrost by id, only the named water, count not above,
    nothing of its own, no gold; otherwise trade_cancel)."""

    def setUp(self):
        self.w = world()
        self.w.open("Owenfrost", "Owenheal")
        self.w.win["offer"]["Owenfrost"].append([WATER, NAME, 4])

    def run_check(self, a=None):
        return ex_for(self.w, "Owenheal").execute(a or expect_get())

    def test_agreed_accepts(self):
        r = self.run_check()
        self.assertEqual((r["ok"], r["check"], r["accepted"]), (True, "ok", "now"))
        self.assertEqual(self.w.tools(), [("Owenheal", "trade_status"), ("Owenheal", "trade_accept")])
        self.assertTrue(self.w.win["acc"]["Owenheal"])

    def test_fewer_than_the_count_is_fine(self):
        self.w.win["offer"]["Owenfrost"] = [[WATER, NAME, 3]]
        self.assertTrue(self.run_check()["ok"])

    def test_already_accepted_is_not_accepted_again(self):
        self.w.win["acc"]["Owenheal"] = True
        r = self.run_check()
        self.assertEqual((r["ok"], r["accepted"], self.w.tools()), (True, "already", [("Owenheal", "trade_status")]))

    def mismatch(self, why_part):
        r = self.run_check()
        self.assertEqual((r["ok"], r["why"], r["check"]), (False, "declined", "mismatch"), r)
        self.assertTrue(any(why_part in x for x in r["reasons"]), r["reasons"])
        self.assertEqual(self.w.tools(), [("Owenheal", "trade_status"), ("Owenheal", "trade_cancel")],
                         "cancelled, never accepted")
        self.assertIsNone(self.w.win)
        return r

    def test_more_than_the_count_is_cancelled(self):
        self.w.win["offer"]["Owenfrost"] = [[WATER, NAME, 5]]
        self.mismatch("theirs_count")

    def test_another_item_is_cancelled(self):
        self.w.win["offer"]["Owenfrost"].append([FRESH, "Conjured Fresh Water", 1])
        self.mismatch("theirs_item")

    def test_the_same_name_with_another_id_is_cancelled(self):
        self.w.win["offer"]["Owenfrost"] = [[FRESH, NAME, 4]]
        self.mismatch("theirs_item")

    def test_the_right_id_with_another_name_is_cancelled(self):
        self.w.win["offer"]["Owenfrost"] = [[WATER, "Conjured Fresh Water", 4]]
        self.mismatch("theirs_item")

    def test_an_item_with_neither_id_nor_name_is_no_water(self):
        v = T.view({"trading": True, "partner": {"id": "2138", "name": "Owenfrost"}, "you": {"items": [], "gold": 0},
                    "them": {"items": [{"count": 4}], "gold": 0}})
        verdict, reasons = T.check(v, expect_get()["expect"])
        self.assertEqual(verdict, "mismatch")
        self.assertTrue(any(r.startswith("theirs_item") for r in reasons), reasons)

    def test_nothing_offered_is_cancelled(self):
        self.w.win["offer"]["Owenfrost"] = []
        self.mismatch("theirs_empty")

    def test_something_of_its_own_in_the_window_is_cancelled(self):
        self.w.win["offer"]["Owenheal"].append([6948, "Hearthstone", 1])
        self.mismatch("mine_items")

    def test_gold_on_its_side_is_cancelled(self):
        self.w.win["gold"]["Owenheal"] = 100
        self.mismatch("mine_gold")

    def test_gold_on_his_side_is_cancelled(self):
        self.w.win["gold"]["Owenfrost"] = 5
        self.mismatch("theirs_gold")

    def test_someone_else_is_not_touched(self):
        self.w.open("Owenheal", "Owenblade")
        self.w.win["offer"]["Owenblade"].append([WATER, NAME, 4])
        r = self.run_check()
        self.assertEqual((r["ok"], r["why"], r["check"]), (False, "busy", "other"))
        self.assertEqual(self.w.tools(), [("Owenheal", "trade_status")], "neither accepted nor cancelled")
        self.assertIsNotNone(self.w.win)

    def test_the_mages_name_with_another_id_is_not_touched(self):
        st = self.w.status
        self.w.status = lambda n: {**st(n), "partner": {"id": "9999", "name": "Owenfrost"}}
        r = self.run_check()
        self.assertEqual((r["why"], r["check"], self.w.tools()), ("busy", "other", [("Owenheal", "trade_status")]),
                         "by id: a name alone is not the mage")

    def test_a_name_that_is_not_the_mages_is_not_touched(self):
        st = self.w.status
        self.w.status = lambda n: {**st(n), "partner": {"id": "2138", "name": "Somebody"}}
        r = self.run_check()
        self.assertEqual((r["why"], self.w.tools()), ("busy", [("Owenheal", "trade_status")]))

    def test_not_trading_is_closed_and_touches_nothing(self):
        self.w.win = None
        r = self.run_check()
        self.assertEqual((r["ok"], r["why"], self.w.tools()), (False, "closed", [("Owenheal", "trade_status")]))

    def test_unreadable_touches_nothing(self):
        empty = {"items": [], "gold": 0}
        water = {"items": [{"id": WATER, "name": NAME, "count": 4}], "gold": 0}
        for reply in ({"trading": True, "partner": {"id": "2138"}, "you": {"items": "x", "gold": 0}, "them": water},
                      {"trading": True, "you": empty, "them": water}, {"trading": "yes"}, "garbage",
                      {"trading": "yes", "partner": {"id": "2138", "name": "Owenfrost"}, "you": empty, "them": water},
                      {"partner": {"id": "2138", "name": "Owenfrost"}, "you": empty, "them": water},
                      {"trading": True, "partner": {"name": "Owenfrost"}, "you": empty, "them": water}):
            self.w.calls = []
            self.w.status = lambda n, reply=reply: reply
            r = self.run_check()
            self.assertEqual((r["ok"], r["why"], self.w.tools()), (False, "status", [("Owenheal", "trade_status")]),
                             reply)

    def test_the_giver_checks_its_own_side(self):
        r = ex_for(self.w, "Owenfrost").execute(expect_give(4))
        self.assertEqual((r["ok"], r["accepted"]), (True, "now"))
        self.w.win["offer"]["Owenfrost"].append([WATER, NAME, 1])
        self.w.win["acc"]["Owenfrost"] = False
        r = ex_for(self.w, "Owenfrost").execute(expect_give(4))
        self.assertEqual((r["why"], r["reasons"]), ("declined", ["mine_count 5 > 4"]))

    def test_a_transport_error_on_the_accept_stops(self):
        self.w.raise_on[("Owenheal", "trade_accept")] = ConnectionResetError("reset")
        r = self.run_check()
        self.assertEqual((r["ok"], r["why"]), (False, "transport"))


class Cancel(unittest.TestCase):
    def test_only_its_partners_trade(self):
        w = world()
        e = ex_for(w, "Owenfrost")
        r = e.execute({"do": "trade_cancel", "partner": "2137"})
        self.assertEqual((r["ok"], r["cancelled"], w.tools()), (True, "not_trading", [("Owenfrost", "trade_status")]))
        w.open("Owenfrost", "Owenblade")
        r = e.execute({"do": "trade_cancel", "partner": "2137"})
        self.assertEqual((r["ok"], r["why"]), (False, "busy"))
        self.assertIsNotNone(w.win, "another hand's trade stays")
        w.open("Owenfrost", "Owenheal")
        r = e.execute({"do": "trade_cancel", "partner": "2137"})
        self.assertEqual((r["ok"], r["cancelled"]), (True, "now"))
        self.assertIsNone(w.win)


class View(unittest.TestCase):
    def test_the_assumed_shape_and_its_aliases(self):
        v = T.view({"trading": True, "with": {"guid": 2137, "name": "Owenheal"},
                    "mine": {"items": [{"item": 2136, "name": NAME, "count": 4}], "money": 0, "accepted": True},
                    "theirs": {"items": [], "copper": 0}})
        self.assertEqual(v, {"trading": True, "partner": {"id": "2137", "name": "Owenheal"},
                             "mine": {"items": [{"id": "2136", "name": NAME, "count": 4}], "gold": 0, "accepted": True},
                             "theirs": {"items": [], "gold": 0, "accepted": None}})
        self.assertEqual(T.view(json.dumps({"trading": False})), {"trading": False})
        empty = {"items": [], "gold": 0}
        self.assertEqual(T.view({"trading": True, "partner": "2137", "you": empty, "them": empty})["partner"],
                         {"id": "2137", "name": None})

    def test_a_missing_key_is_unreadable_not_a_default(self):
        """review-water-handoff-20261208 item 3: a count named "quantity" was read as 1 bottle, a gold key named
        "coins" as no gold."""
        empty = {"items": [], "gold": 0}
        water = {"items": [{"id": WATER, "name": NAME, "count": 4}], "gold": 0}
        base = {"trading": True, "partner": {"id": "2138", "name": "Owenfrost"}, "you": empty, "them": water}
        self.assertIsNotNone(T.view(base))
        for bad in ({"them": {"items": [{"id": WATER, "name": NAME, "quantity": 20}], "gold": 0}},
                    {"them": {"items": [{"id": WATER, "name": NAME, "count": 4}]}},
                    {"you": {"items": [], "coins": 5000}},
                    {"you": {"gold": 0}},
                    {"them": {"items": None, "gold": 0}},
                    {"not_traded": {"id": 1, "name": "Gloves", "count": 1}}):
            self.assertIsNone(T.view({**base, **bad}), bad)

    def test_the_not_traded_slot_counts_as_an_item(self):
        v = T.view({"trading": True, "partner": {"id": 2138}, "you": {"items": [], "gold": 0},
                    "them": {"items": [{"id": 2136, "count": 4}], "gold": 0,
                             "not_traded": {"id": 1, "name": "Gloves", "count": 1}}})
        self.assertEqual([i["name"] for i in v["theirs"]["items"]], [None, "Gloves"])
        verdict, reasons = T.check(v, expect_get()["expect"])
        self.assertEqual(verdict, "mismatch")
        self.assertIn("theirs_item Gloves", reasons)

    def test_gid(self):
        self.assertEqual([T.gid(x) for x in (2137, "2137", " 0x859 ", None, "", True, "Owenheal")],
                         ["2137", "2137", "2137", None, None, None, "Owenheal"])


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_write_and_read(self):
        d = self.tmp / "trade"
        self.assertTrue(T.write("Owenfrost", {"id": "x", "state": "opening"}, 1000.0, d))
        T.write("Owenheal", None, 1001.0, d)
        self.assertEqual(T.read_all(d), {"Owenfrost": {"ts": 1000.0, "trade": {"id": "x", "state": "opening"}},
                                         "Owenheal": {"ts": 1001.0, "trade": None}})

    def test_bad_files_are_skipped_one_by_one(self):
        d = self.tmp / "trade"
        d.mkdir()
        (d / "A.json").write_text("{not json", encoding="utf-8")
        (d / "B.json").write_text(json.dumps([1]), encoding="utf-8")
        (d / "C.json").write_text(json.dumps({"self": "Owenfrost", "ts": 1, "trade": {}}), encoding="utf-8")
        (d / "D.json").write_text(json.dumps({"self": "D", "ts": "1", "trade": {}}), encoding="utf-8")
        (d / "E.json").write_text(json.dumps({"self": "E", "ts": 1, "trade": [1]}), encoding="utf-8")
        T.write("Owenheal", {"id": "y"}, 5.0, d)
        problems = {}
        self.assertEqual(T.read_all(d, problems), {"Owenheal": {"ts": 5.0, "trade": {"id": "y"}}})
        self.assertEqual(sorted(Path(p).name for p in problems), ["A.json", "B.json", "C.json", "D.json", "E.json"],
                         "C: another member's name in it (one writer per file)")

    def test_the_newer_of_two_dirs(self):
        live, dry = self.tmp / "trade", self.tmp / "trade-dry"
        T.write("Owenfrost", {"id": "live"}, 10.0, live)
        T.write("Owenfrost", {"id": "dry"}, 11.0, dry)
        self.assertEqual(T.read_all([live, dry])["Owenfrost"]["trade"], {"id": "dry"})
        self.assertEqual(T.read_all([live])["Owenfrost"]["trade"], {"id": "live"})
        T.write("Owenfrost", {"id": "live2"}, 12.0, live)
        self.assertEqual(T.read_all([live, dry])["Owenfrost"]["trade"], {"id": "live2"}, "the newer, not the last read")

    def test_default_dirs(self):
        self.assertEqual((T.dry_dir_for(None), T.dry_dir_for(T.TRADE_DIR)), (T.DRY_DIR, T.DRY_DIR))
        self.assertEqual(T.dry_dir_for(self.tmp / "trade"), self.tmp / "trade-dry")


def publishing_tree(part):
    def then(c):
        c.memory["trade"] = dict(part, seen=sorted(c.trades))
        return HOLD
    return Group("T", Rule("r", lambda c: True, then))


class GuardFiles(unittest.TestCase):
    """One writer per file; a dry run writes data/trade-dry, which live guards never read."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.now = [1000.5]
        patch = mock.patch("decide.runner.settings.of", lambda name: {})
        patch.start()
        self.addCleanup(patch.stop)

    def guard(self, name, tree, dry=False):
        ex = Executor("x", client_factory=FakeGame().client, clock=lambda: self.now[0], dry_run=dry)
        return runner.Guard(name, tree, ex, in_path=self.tmp / f"{name}.json", out_path=self.tmp / "out" / f"{name}.json",
                            log_dir=self.tmp / "logs", clock=lambda: self.now[0], sleep=lambda s: None,
                            out=lambda s: None)

    def info(self, name):
        info = guard_info(name, **{name: member(name)})
        info["ts"] = self.now[0]
        info["source"] = {**info["source"], "ts": self.now[0] - 0.2}
        return info

    def test_each_guard_writes_only_its_own_file_and_reads_all(self):
        g1 = self.guard("Owenfrost", publishing_tree({"id": "a", "state": "opening"}))
        g2 = self.guard("Owenheal", publishing_tree({"id": "a", "state": "seen"}))
        g1.step(self.info("Owenfrost"))
        g2.step(self.info("Owenheal"))
        files = sorted(p.name for p in (self.tmp / "trade").glob("*.json"))
        self.assertEqual(files, ["Owenfrost.json", "Owenheal.json"])
        for f in files:
            self.assertEqual(snapshot.read(self.tmp / "trade" / f)["self"], f[:-5])
        self.assertEqual(snapshot.read(self.tmp / "trade" / "Owenheal.json")["trade"]["seen"], ["Owenfrost"],
                         "the receiver read the mage's file")

    def test_a_dry_run_writes_apart_and_reads_both(self):
        dry = self.guard("Owenfrost", publishing_tree({"id": "d", "state": "opening"}), dry=True)
        live = self.guard("Owenheal", publishing_tree({"id": "l", "state": "seen"}))
        dry.step(self.info("Owenfrost"))
        live.step(self.info("Owenheal"))
        self.assertFalse((self.tmp / "trade" / "Owenfrost.json").exists(), "never the live file")
        self.assertEqual(snapshot.read(self.tmp / "trade-dry" / "Owenfrost.json")["trade"]["id"], "d")
        self.assertEqual(snapshot.read(self.tmp / "trade" / "Owenheal.json")["trade"]["seen"], [],
                         "the live guard does not read the dry run's offer")
        dry.step(self.info("Owenfrost"))
        self.assertEqual(snapshot.read(self.tmp / "trade-dry" / "Owenfrost.json")["trade"]["seen"],
                         ["Owenfrost", "Owenheal"], "a dry run reads both")

    def test_forget_clears_its_file(self):
        g = self.guard("Owenfrost", publishing_tree({"id": "a", "state": "opening"}))
        g.step(self.info("Owenfrost"))
        g.forget(self.now[0])
        self.assertIsNone(snapshot.read(self.tmp / "trade" / "Owenfrost.json")["trade"])

    def test_a_bad_file_is_logged_once(self):
        g = self.guard("Owenheal", publishing_tree({"id": "a", "state": "seen"}))
        (self.tmp / "trade").mkdir()
        (self.tmp / "trade" / "Owenfrost.json").write_text("{bad", encoding="utf-8")
        g.step(self.info("Owenheal"))
        self.now[0] += 1
        g.step(self.info("Owenheal"))
        lines = [json.loads(x) for x in g.log_path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([x.get("trade") for x in lines if x.get("trade")], ["file_error"])


class Pairing(unittest.TestCase):
    def test_a_trade_action_never_pairs(self):
        ok = {"ok": True}
        for t in ({"do": "trade_open", "target": "2137"}, {"do": "trade_offer", "partner": "2137", "item": 1},
                  {"do": "trade_accept_if", "expect": {}}, {"do": "trade_cancel", "partner": "2137"}):
            for other in ({"do": "move", "pos": [1, 2, 3]}, {"do": "follow", "target": "2136"},
                          {"do": "cast", "spell": "Fire Blast", "target": "A"}, {"do": "stop_follow"}):
                self.assertEqual(pairing.allowed(t, ok, other, None), (False, "other"), (t, other))
                self.assertEqual(pairing.allowed(other, ok, t, None, book=lambda s: {"name": "Fire Blast"}),
                                 (False, "other"), (other, t))


if __name__ == "__main__":
    unittest.main()
