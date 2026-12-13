"""loot+ phase 0: data/party_items.json and GET /api/party_items (docs/design-loot-plus-20261209.md section 4;
Supervisor msg_2dcfee364331; review-lootplus-design-20261209 item 9). The bag read keeps its items and bags (no extra
call); quest_log / equipment / skills (read_one's keys qlog / equip / skills) every quests_s / equip_s / skills_s
seconds a member, 0 = never (the default), one read a round at most, by the bag read's rules; one extra read a member a
round at most (one skip set with the wide look, the NPC-only looks and the bag read); held and started by the backoff
like the other extra reads; the file when a new reading or a failed one came (one try, again 30 s later when held).
Run from the project root:
python -m unittest discover -s collector/tests -t ."""
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from collector import party_items, runner, sightings_http, snapshot
from collector.sightings import Sightings
from collector.tests import loot_world as W

FIVE = {"Owentank": {"server": "wow_owenzb", "id": "2136"}, "Owenlight": {"server": "wow_owenza", "id": "2135"},
        "Owenheal": {"server": "wow_owenzc", "id": "2137"}, "Owenfrost": {"server": "wow_owenzd", "id": "2138"},
        "Owenblade": {"server": "wow_owenze", "id": "2139"}}
NAMES = list(FIVE)
OPEN_FILES = "quest_log: sidecar transport error (127.0.0.1:8889): Too many open files (os error 24)"
TOOLS = ("quest_log", "equipment", "skills")
EXTRA = {"inventory", "quest_log", "equipment", "skills"}

INV = {"slots_free": 3, "slots_total": 54, "slots_used": 51, "money": 1234, "items": [
    {"container": "backpack", "count": 1, "id": 6948, "name": "Hearthstone", "quality": 1, "slot": 0},
    {"container": "bag1", "count": 1, "id": 15210, "name": "Raider Shortsword of the Tiger", "quality": 2, "slot": 3,
     "suffix": {"id": 1, "name": "of the Tiger", "stats": [{"stat": "strength", "value": 2}]}},
    "junk"],
    "containers": [{"container": "backpack", "free": 0, "size": 16, "items": [{"id": 6948}]},
                   {"container": "bag1", "free": 1, "id": 5573, "name": "Green Leather Bag", "size": 8, "items": []},
                   {"container": "keyring", "free": 16, "size": 16, "items": []}]}
QLOG = {"quests": [
    {"id": 559, "title": "Murloc Heads", "level": 12, "status": "incomplete", "objectives_progress": [
        {"type": "collect", "item": 3716, "name": "Murloc Head", "have": 4, "need": 10, "done": False},
        {"type": "kill", "entry": 126, "name": "Murloc Coastrunner", "have": 2, "need": 5, "done": False}]},
    {"id": 92, "title": "Redridge Goulash", "level": 18, "status": "complete", "objectives_progress": [
        {"type": "collect", "item": 1080, "name": "Tough Condor Meat", "have": 10, "need": 10, "done": True}]},
    {"id": 7, "title": "Kobold Camp Cleanup", "status": "incomplete", "objectives": "Kill 10 Kobold Vermin."}]}
EQUIP = {"ok": True, "slots": {
    "main_hand": {"id": 2489, "name": "Two-Handed Sword", "quality": 1, "durability": {"cur": 30, "max": 35}},
    "chest": {"id": 6125, "name": "Brawler's Harness of the Bear", "quality": 2,
              "suffix": {"id": 5, "name": "of the Bear", "stats": [{"stat": "stamina", "value": 3}]}}}}
SKILLS = {"ok": True, "count": 5, "skills": [
    {"category": 6, "id": 43, "name": "Swords", "value": 95, "max": 115},
    {"category": 6, "id": 44, "name": "Axes", "value": 0, "max": 115},
    {"category": 6, "id": 173, "name": "Daggers", "value": 1, "max": 115},
    {"category": 11, "id": 186, "name": "Mining", "value": 42, "max": 75},
    {"category": 6, "id": 95, "name": "Defense", "value": 110, "max": 115}]}


class Parse(unittest.TestCase):
    """collector/party_items.py: one reply -> one section, None when it cannot be used."""

    def test_inventory(self):
        self.assertEqual(party_items.inventory(INV, 1000.0), {
            "t": 1000.0, "free": 3, "total": 54,
            "items": [{"id": 6948, "name": "Hearthstone", "count": 1, "quality": 1, "container": "backpack", "slot": 0},
                      {"id": 15210, "name": "Raider Shortsword of the Tiger", "count": 1, "quality": 2,
                       "container": "bag1", "slot": 3, "suffix": INV["items"][1]["suffix"]}],
            "containers": [{"container": "backpack", "id": None, "name": None, "size": 16, "free": 0},
                           {"container": "bag1", "id": 5573, "name": "Green Leather Bag", "size": 8, "free": 1},
                           {"container": "keyring", "id": None, "name": None, "size": 16, "free": 16}]},
            "each item where it is (and its suffix); the bags without their item lists")
        self.assertEqual(party_items.inventory({"slots_free": 3, "slots_total": 54}, 1.0),
                         {"t": 1.0, "free": 3, "total": 54, "items": None, "containers": None}, "no lists: not known")
        for bad in (None, {"_error": "x"}, {"items": []}, {"slots_free": True, "slots_total": 54}):
            self.assertIsNone(party_items.inventory(bad, 1.0), bad)

    def test_quests(self):
        self.assertEqual(party_items.quests(QLOG, 1000.0), {"t": 1000.0, "collect": [
            {"quest": 559, "title": "Murloc Heads", "item": 3716, "name": "Murloc Head", "have": 4, "need": 10,
             "done": False, "status": "incomplete"},
            {"quest": 92, "title": "Redridge Goulash", "item": 1080, "name": "Tough Condor Meat", "have": 10,
             "need": 10, "done": True, "status": "complete"}], "log": [
            {"quest": 559, "title": "Murloc Heads", "status": "incomplete"},
            {"quest": 92, "title": "Redridge Goulash", "status": "complete"},
            {"quest": 7, "title": "Kobold Camp Cleanup", "status": "incomplete"}]},
            "the collect objectives only, done ones too (a full objective not handed in: its item is the quest's); "
            "log: every quest (questrate)")
        self.assertEqual(party_items.quests({"quests": []}, 2.0), {"t": 2.0, "collect": [], "log": []})
        for bad in (None, {"_error": "quest_log: busy"}, {"ok": False}, {"quests": "none"}):
            self.assertIsNone(party_items.quests(bad, 1.0), bad)

    def test_equipment(self):
        self.assertEqual(party_items.equipment(EQUIP, 1000.0), {"t": 1000.0, "slots": {
            "main_hand": {"id": 2489, "name": "Two-Handed Sword", "quality": 1, "suffix": None},
            "chest": {"id": 6125, "name": "Brawler's Harness of the Bear", "quality": 2,
                      "suffix": EQUIP["slots"]["chest"]["suffix"]}}})
        for bad in (None, {"_error": "x"}, {"ok": False, "slots": {}}, {"ok": True}):
            self.assertIsNone(party_items.equipment(bad, 1.0), bad)

    def test_skills(self):
        self.assertEqual(party_items.skills(SKILLS, 1000.0), {"t": 1000.0, "weapons": {"Swords": 95, "Daggers": 1}},
                         "the weapon skills trained (value > 0); not Defense, not the professions")
        for bad in (None, {"_error": "x"}, {"ok": False, "skills": []}, {"ok": True}):
            self.assertIsNone(party_items.skills(bad, 1.0), bad)

    def test_document_and_view(self):
        items = {"Owentank": {"quests": {"t": 990.0, "collect": []}}}
        doc = party_items.document(["Owentank", "Owenheal"], items, 1000.0, "now", {"quests_s": 600})
        self.assertEqual(doc, {"schema": 1, "ts": 1000.0, "time": "now", "every_s": {"quests_s": 600},
                               "members": {"Owentank": {"quests": {"t": 990.0, "collect": []}}, "Owenheal": {}}})
        v = party_items.view(["Owentank", "Owenheal"], items, 1012.34, {"quests_s": 600}, 1000.0)
        self.assertEqual(v["members"], {"Owentank": {"quests": {"t": 990.0, "collect": [], "age_s": 22.3}},
                                        "Owenheal": {}})
        self.assertEqual((v["ok"], v["schema"], v["written_ts"]), (True, 1, 1000.0))


class Base(unittest.TestCase):
    members = FIVE

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.world, self.clock = W.World(self.members), W.Clock()
        for n in self.members:
            self.world.replies.update({(n, "quest_log"): QLOG, (n, "equipment"): EQUIP, (n, "skills"): SKILLS,
                                       (n, "inventory"): INV})
        self.c = None

    def tearDown(self):
        if self.c is not None:
            self.c.close()

    def make(self, **tun):
        if self.c is not None:
            self.c.close()
        self.c = W.collector(self.tmp, self.world, self.clock, **tun)
        return self.c

    def set_cfg(self, **tun):
        cfg = json.loads((self.tmp / "config.json").read_text(encoding="utf-8"))
        (self.tmp / "config.json").write_text(json.dumps({**cfg, **tun}), encoding="utf-8")

    def step(self, dt=1.0):
        """One round, the next one dt later -> {member: [its calls this round]} (look args kept apart: "look",
        "wide_look", "npc_look")."""
        self.world.calls = []
        rec = self.c.round()
        self.clock.t += dt
        out = {n: [] for n in self.members}
        for n, tool, args in self.world.calls:
            if tool == "look":
                tool = {repr(runner.WIDE_LOOK_ARGS): "wide_look", repr(runner.QUEST_LOOK_ARGS): "npc_look"}.get(
                    repr(args), "look")
            out[n].append(tool)
        self.rec = rec
        return out

    def reads(self, n, dt=1.0):
        """n rounds -> per round the (member, tool) of its quest_log / equipment / skills reads."""
        got = []
        for _ in range(n):
            calls = self.step(dt)
            got.append([(m, t) for m, ts in calls.items() for t in ts if t in TOOLS])
        return got

    def lines(self):
        p = self.tmp / "logs" / "collector.jsonl"
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []

    def file(self):
        return snapshot.read(self.tmp / "data" / "party_items.json")


class Reads(Base):
    def test_off_by_default(self):
        self.make()
        self.assertEqual(self.reads(6), [[]] * 6, "quests_s / equip_s / skills_s 0: never")
        self.assertIsNone(self.file(), "bags_s 0 too: nothing to write")
        self.assertEqual(self.c.tun["quests_s"], 0)

    def test_one_a_round_in_turn_then_every_quests_s(self):
        self.make(quests_s=600)
        got = self.reads(7)
        self.assertEqual(got, [[]] + [[(n, "quest_log")] for n in NAMES] + [[]],
                         "none before the first record (who fights is not known yet), then one member a round")
        self.clock.t = 1001.0 + 600 - 0.5
        self.assertEqual(self.reads(2), [[("Owentank", "quest_log")], [("Owenlight", "quest_log")]],
                         "600 s later (half a round early counts), in turn again")

    def test_the_three_take_turns(self):
        self.make(quests_s=600, equip_s=1800, skills_s=21600)
        got = self.reads(16)
        self.assertEqual(got[0], [])
        self.assertTrue(all(len(r) == 1 for r in got[1:]), got)
        flat = [r[0] for r in got[1:]]
        self.assertEqual(flat[:4], [("Owentank", "quest_log"), ("Owentank", "equipment"), ("Owentank", "skills"),
                                    ("Owenlight", "quest_log")])
        self.assertEqual(sorted(flat), sorted((n, t) for n in NAMES for t in TOOLS), "each once")
        self.assertEqual(self.reads(3), [[]] * 3)

    def test_not_while_a_member_fights_or_is_unread(self):
        self.make(quests_s=600)
        self.world.selfs["Owentank"]["combat"] = True
        self.world.status["Owenheal"] = {"life": {"state": "alive"},
                                         "attacker_details": [{"id": "W", "name": "Wall Mob", "distance": 5.0}]}
        self.world.fail[("Owenfrost", "look")] = runner.mcp.ToolError("look: server busy")
        got = [m for r in self.reads(8) for m, _ in r]
        self.assertEqual(got, ["Owenlight", "Owenblade"], "in combat, attacked, unread: their reads wait")
        self.world.selfs["Owentank"]["combat"] = False
        self.world.status.clear()
        self.world.fail.clear()
        got = [m for r in self.reads(5) for m, _ in r]
        self.assertEqual(sorted(got), ["Owenfrost", "Owenheal", "Owentank"], "the fight over: read")

    def test_busy_skip_and_slow_rounds(self):
        self.make(quests_s=600)
        self.reads(1)
        t = self.clock.t
        self.assertEqual(self.c.items_due(t, busy={"Owentank"}), ("Owenlight", "qlog"), "a read still running")
        self.c.items_turn["qlog"] = 0
        self.assertEqual(self.c.items_due(t, skip=("Owentank", None)), ("Owenlight", "qlog"), "another extra read")
        self.c.items_turn["qlog"] = 0
        self.c.last_round_ms = self.c.deadline_s * 1000 / 2 + 1
        self.assertIsNone(self.c.items_due(t), "after a round slower than half the deadline: none")
        self.c.last_round_ms = 10_000
        self.assertEqual(self.reads(1), [[]], "a slow round: none in the next")
        self.assertEqual(self.reads(1), [[("Owentank", "quest_log")]], "the round was fast again")

    def test_one_extra_read_a_member_a_round(self):
        """Review item 9: the wide look, the NPC-only looks, the bag read and these share one skip set: a member
        never gets two of them in a round (look + status + one: three calls at most)."""
        self.make(sightings_port=8999, quest_look_s=2, bags_s=60, quests_s=600, equip_s=600, skills_s=600)
        seen = set()
        for k in range(20):
            calls = self.step()
            for n, ts in calls.items():
                extra = [t for t in ts if t in EXTRA or t in ("wide_look", "npc_look")]
                self.assertLessEqual(len(extra), 1, f"round {k}: {n} {ts}")
                self.assertLessEqual(len(ts), 3, f"round {k}: {n} {ts}")
                seen.update((n, t) for t in ts if t in TOOLS)
        self.assertEqual(len(seen), 15, "and all fifteen reads still came")
        self.assertEqual((self.c.stats["bags"], self.c.stats["items"]), (5, 15))

    def test_bags_and_quest_log_due_for_the_same_member_one_of_them(self):
        """Review item 9: only Owentank can read (the others fight), his bags and quest log both due: the bag read
        this round, the quest log the next."""
        self.make(bags_s=60, quests_s=600)
        for n in NAMES[1:]:
            self.world.selfs[n]["combat"] = True
        self.step()
        calls = self.step()
        self.assertEqual(calls["Owentank"], ["look", "status", "inventory"])
        calls = self.step()
        self.assertEqual(calls["Owentank"], ["look", "status", "quest_log"], "after the look and the status")

    def test_a_party_of_two_still_reads_them(self):
        """Two members: the wide look and the NPC-only look take both every round; a due read takes the place of an
        NPC-only look, as a due bag read does."""
        two = {n: FIVE[n] for n in ("Owentank", "Owenheal")}
        self.world = W.World(two)
        for n in two:
            self.world.replies.update({(n, "quest_log"): QLOG, (n, "inventory"): INV})
        self.members = two
        self.make(sightings_port=8999, quest_look_s=2, bags_s=60, quests_s=600)
        got = []
        for _ in range(7):
            calls = self.step()
            self.assertTrue(all(len(ts) <= 3 for ts in calls.values()), calls)
            got.append(sorted((n, t) for n, ts in calls.items() for t in ts if t in EXTRA))
        self.assertEqual(got, [[], [("Owentank", "inventory")], [("Owenheal", "inventory")],
                               [("Owentank", "quest_log")], [("Owenheal", "quest_log")], [], []],
                         "the bag reads first, then the quest logs, then the NPC-only looks go on")

    def test_the_backoff_holds_them_and_their_errors_start_it(self):
        """Review item 9: a quest_log that answers "Too many open files" starts the backoff; held rounds read no
        quest_log / equipment / skills; "slowed" lists them only while they are on."""
        self.make(quests_s=600, equip_s=600)
        self.step()
        self.world.fail[("Owentank", "quest_log")] = runner.mcp.ToolError(OPEN_FILES)
        self.step()
        self.assertIsNotNone(self.c.backoff)
        (start,) = [x for x in self.lines() if x.get("backoff") == "start"]
        self.assertEqual((start["member"], start["call"], start["slowed"]),
                         ("Owentank", "qlog", ["status", "wide", "quest", "bags", "qlog", "equip"]))
        self.world.fail.clear()
        got = [len(r) for r in self.reads(9)]
        self.assertEqual(got, [0, 0, 1] * 3, "one round of three reads the extras: 3 s apart")
        self.assertEqual(self.rec["backoff"]["slowed"], ["status", "wide", "quest", "bags", "qlog", "equip"])
        self.set_cfg(quests_s=0, equip_s=0)
        self.step()
        self.assertEqual(self.rec["backoff"]["slowed"], ["status", "wide", "quest", "bags"],
                         "with them off the backoff reads as before loot+")

    def test_a_failed_read_is_logged_once_and_tried_again_quests_s_later(self):
        self.make(quests_s=60)
        self.reads(6)
        self.world.fail[("Owenheal", "quest_log")] = runner.mcp.ToolError("quest_log: not in world")
        self.clock.t = 1003.0 + 60
        self.assertEqual(self.reads(5)[0], [("Owentank", "quest_log")])
        self.assertEqual(self.rec["ok"], NAMES, "a failed read is no failed member: the looks are as always")
        self.clock.t = 1003.0 + 120
        self.reads(5)
        errs = [x for x in self.lines() if x.get("items_error")]
        self.assertEqual([(x["member"], x["items_error"], x["read"], x["again_s"]) for x in errs],
                         [("Owenheal", "quest_log: not in world", "quest_log", 60)], "the first of a run")
        self.assertEqual(self.c.stats["items_failed"], 2, "tried again 60 s later, failed again")
        self.assertEqual(self.c.items["Owenheal"]["quests"]["t"], 1003.0, "the last reading stays")
        self.world.fail.clear()
        self.clock.t = 1003.0 + 180
        self.reads(5)
        back = [x for x in self.lines() if x.get("recovered") and x.get("items")]
        self.assertEqual([(x["member"], x["items"]) for x in back], [("Owenheal", "quest_log")])
        self.assertGreaterEqual(self.c.items["Owenheal"]["quests"]["t"], 1183.0, "a new reading")

    def test_an_unusable_reply_and_a_late_one(self):
        self.make(skills_s=60)
        self.world.replies[("Owentank", "skills")] = {"ok": False}
        self.reads(2)
        self.assertIn("no usable skills reply", [x for x in self.lines() if x.get("items_error")][0]["items_error"])
        gate = threading.Event()
        self.world.replies[("Owenlight", "skills")] = SKILLS

        orig = self.world.client

        def slow_client(server):
            cl = orig(server)
            call = cl.call

            def blocked(tool, **args):
                if tool == "skills" and server == "wow_owenza":
                    gate.wait(5)
                return call(tool, **args)
            cl.call = blocked
            return cl
        self.c.client_factory = slow_client
        self.c.clients.clear()
        self.c.deadline_min_s, self.c.deadline_rounds = 0.3, 0.0
        t0 = self.clock.t
        self.step()
        gate.set()
        self.assertEqual(self.rec["members"]["Owenlight"]["ok"], False, "late as with any slow call")
        self.assertEqual(self.c.items_tried["skills"]["Owenlight"], t0)
        self.assertEqual(self.c.items["Owenlight"], {"skills": {"t": None, "err_t": t0,
                                                                "error": runner.timeout_text(0.3)}})
        self.assertIn(("Owenlight", "skills"), self.c.items_lost, "no reply in time: again min(skills_s, 60 s) later")
        self.assertIn("timeout", [x for x in self.lines() if x.get("items_error")][-1]["items_error"])
        self.c.inflight["Owenlight"][0].result(timeout=5)

    def test_a_read_not_sent_or_late_is_tried_again_within_a_minute(self):
        """Review-lootplus-p0-20261209 item 5: a read that was never sent (the member's session dropped at its look)
        or got no reply in time is tried again min(period, ITEMS_LOST_S) later, not a whole period (skills_s 6 h); one
        that answered an error waits its period."""
        self.make(skills_s=21600)
        self.reads(1)                                            # t 1000: no record yet
        self.world.fail[("Owentank", "look")] = ConnectionError("connection reset")   # a dropped session
        self.assertEqual(self.reads(1), [[]], "t 1001: Owentank's skills were due, never sent")
        err = [x for x in self.lines() if x.get("items_error")][-1]
        self.assertEqual((err["member"], err["read"], err["again_s"]), ("Owentank", "skills", 60))
        self.assertIn("ConnectionError", err["items_error"])
        self.world.fail.clear()
        self.world.fail[("Owenlight", "skills")] = runner.mcp.ToolError("skills: not in world")   # an answer
        self.assertEqual([m for r in self.reads(4) for m, _ in r], NAMES[1:], "t 1002-1005: the others")
        err = [x for x in self.lines() if x.get("items_error")][-1]
        self.assertEqual((err["member"], err["again_s"]), ("Owenlight", 21600))
        self.clock.t = 1060.0
        self.assertEqual(self.reads(2), [[], [("Owentank", "skills")]], "1001 + 60 (half a round early counts)")
        self.assertEqual(self.c.items["Owentank"]["skills"]["weapons"], {"Swords": 95, "Daggers": 1})
        self.assertNotIn(("Owentank", "skills"), self.c.items_lost)
        self.assertEqual(self.reads(70), [[]] * 70, "Owenlight's answered error: not before 21600 s; Owentank read")
        # min(period, ITEMS_LOST_S): a period under a minute stays as it is
        self.c.tun["skills_s"] = 30
        now = self.clock.t
        self.c.items_tried["skills"] = {n: now + 1000.0 for n in NAMES}   # nobody else due
        self.c.items_tried["skills"]["Owentank"] = now
        self.c.items_lost = {("Owentank", "skills")}
        self.assertIsNone(self.c.items_due(now + 29.0))
        self.assertEqual(self.c.items_due(now + 29.5), ("Owentank", "skills"), "min(30, 60): 30 s")

    def test_an_answered_error_after_a_lost_read_waits_its_period(self):
        self.make(skills_s=21600)
        self.c.learn_items("Owentank", "skills", None, 1000.0, why="timeout: no reply within 2 s")
        self.assertIn(("Owentank", "skills"), self.c.items_lost)
        self.c.learn_items("Owentank", "skills", {"_error": "skills: not in world"}, 1060.0)
        self.assertNotIn(("Owentank", "skills"), self.c.items_lost, "it answered: its period again")
        self.assertEqual(self.c.items["Owentank"]["skills"], {"t": None, "err_t": 1060.0,
                                                              "error": "skills: not in world"})
        self.assertEqual([x["again_s"] for x in self.lines() if x.get("items_error")], [60],
                         "the first of the run is logged (60 s then), not the second")

    def test_an_overload_error_is_tried_again_within_a_minute(self):
        """Supervisor msg_5289e755c625 (review-lootplus-p0-followup-20261209 low 2): an answered error that says the
        backend is out of breath (BACKOFF_ERRORS: Too many open files, 502) is not the read's fault: like a lost read
        it is tried again min(period, 60 s) later, not a whole period (skills_s: 6 hours); another answered error
        still waits its period."""
        for text, lost, again in ((OPEN_FILES.replace("quest_log", "skills"), True, 60),
                                  ("skills: HTTP Error 502: Bad Gateway", True, 60),
                                  ("skills: not in world", False, 21600)):
            self.make(skills_s=21600)
            self.c.learn_items("Owentank", "skills", {"_error": text}, 1000.0)
            self.assertEqual(("Owentank", "skills") in self.c.items_lost, lost, text)
            self.assertEqual([x["again_s"] for x in self.lines() if x.get("items_error")][-1], again, text)
            self.c.items_tried["skills"]["Owentank"] = 1000.0
            self.c.fighting, self.c.last_round_ms = set(), 0       # (no round ran in this test: nobody read yet)
            due = self.c.items_due(1000.0 + 61, busy=(), skip=())
            self.assertEqual(due == ("Owentank", "skills"), lost, (text, due))


class QuestRate(Base):
    """wow commander 2026-12-13 msg_b21dfa4eeced: a quest complete in the last quest_log reading and gone from this
    one was handed in -> data/questrate/turnins.jsonl (beside the snapshot); an incomplete one gone: "gone"."""

    def turnins(self):
        p = self.tmp / "data" / "questrate" / "turnins.jsonl"
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []

    def test_a_complete_quest_gone_is_a_turnin(self):
        self.make()
        self.c.learn_items("Owentank", "qlog", QLOG, 1000.0)
        self.assertEqual(self.turnins(), [])
        rest = {"quests": [q for q in QLOG["quests"] if q["id"] != 92]}
        self.c.learn_items("Owentank", "qlog", rest, 1060.0)
        got = self.turnins()
        self.assertEqual([(x["event"], x["member"], x["quest"], x["title"], x["gap_s"]) for x in got],
                         [("turnin", "Owentank", 92, "Redridge Goulash", 60.0)])
        self.assertTrue(any(x.get("questrate") == "turnin" and x.get("quest") == 92 for x in self.lines()))

    def test_an_incomplete_quest_gone_is_not_counted(self):
        self.make()
        self.c.learn_items("Owentank", "qlog", QLOG, 1000.0)
        self.c.learn_items("Owentank", "qlog", {"quests": [q for q in QLOG["quests"] if q["id"] != 559]}, 1060.0)
        self.assertEqual([(x["event"], x["quest"]) for x in self.turnins()], [("gone", 559)])

    def test_a_failed_read_compares_nothing(self):
        self.make()
        self.c.learn_items("Owentank", "qlog", QLOG, 1000.0)
        self.c.learn_items("Owentank", "qlog", {"_error": "quest_log: busy"}, 1060.0)
        self.assertEqual(self.turnins(), [])
        self.c.learn_items("Owentank", "qlog", QLOG, 1120.0)
        self.assertEqual(self.turnins(), [])

    def test_a_restart_compares_with_the_reading_before_it(self):
        self.make()
        self.c.learn_items("Owentank", "qlog", QLOG, 1000.0)
        self.make()                                              # a new collector: state.json has the last reading
        self.c.learn_items("Owentank", "qlog", {"quests": []}, 1300.0)
        self.assertEqual(sorted((x["event"], x["quest"], x["gap_s"]) for x in self.turnins()),
                         [("gone", 7, 300.0), ("gone", 559, 300.0), ("turnin", 92, 300.0)])


class File(Base):
    def test_written_only_when_a_new_reading_came(self):
        self.make(quests_s=600)
        self.step()
        self.assertIsNone(self.file(), "round 0: no reading yet, no file")
        self.step()                                              # Owentank's quest log
        first = self.file()
        self.assertEqual((first["ts"], list(first["members"]["Owentank"])), (1001.0, ["quests"]))
        self.assertEqual(first["members"]["Owentank"]["quests"]["collect"][0]["name"], "Murloc Head")
        self.world.fail[("Owenlight", "quest_log")] = runner.mcp.ToolError("quest_log: busy")
        self.step()                                              # Owenlight's fails: written with its error
        doc = self.file()
        self.assertEqual((doc["ts"], doc["members"]["Owenlight"]),
                         (1002.0, {"quests": {"t": None, "err_t": 1002.0, "error": "quest_log: busy"}}),
                         "review-lootplus-p0 item 4: a failed read is in the file (err_t / error; t None: never read)")
        self.world.fail.clear()
        self.step()                                              # Owenheal's
        self.assertEqual(self.file()["ts"], 1003.0)
        self.clock.t += 2
        self.reads(4)                                            # Owenfrost, Owenblade, then nobody is due
        ts = self.file()["ts"]
        with mock.patch.object(runner.snapshot, "write", wraps=snapshot.write) as w:
            self.reads(5)
            self.assertEqual([c.args[1].name for c in w.call_args_list], ["snapshot.json"] * 5,
                             "rounds without a reading leave the file alone")
        self.assertEqual(self.file()["ts"], ts)
        self.assertEqual(self.file()["every_s"], {"bags_s": 0, "quests_s": 600, "equip_s": 0, "skills_s": 0})

    def test_a_failed_bag_read_is_in_the_file_too(self):
        """Design section 4 (review-lootplus-p0-20261209 item 4): a failed read keeps the section's last reading and
        its t, with err_t / error; a section never read yet is {t: None, err_t, error}; the next good read replaces
        it. The record's bags are as before."""
        self.make(bags_s=60)
        self.world.fail[("Owenlight", "inventory")] = runner.mcp.ToolError("inventory: not in world")
        for _ in range(6):                                       # t 1000-1005: Owentank's at 1001, Owenlight's fails
            self.step()
        self.assertEqual(self.file()["members"]["Owenlight"],
                         {"inventory": {"t": None, "err_t": 1002.0, "error": "inventory: not in world"}})
        self.world.fail = {("Owentank", "inventory"): runner.mcp.ToolError("inventory: busy")}
        self.clock.t = 1061.0
        self.step()                                              # Owentank's next one fails
        inv = self.file()["members"]["Owentank"]["inventory"]
        self.assertEqual((inv["t"], inv["err_t"], inv["error"], inv["free"], inv["items"][0]["name"]),
                         (1001.0, 1061.0, "inventory: busy", 3, "Hearthstone"), "the last reading stays")
        self.assertEqual(self.rec["members"]["Owentank"]["bags"]["free"], 3, "the record's bags as before")
        self.assertEqual(self.c.items_state()["members"]["Owentank"]["inventory"]["age_s"], 61.0)
        self.assertIsNone(self.c.items_state()["members"]["Owenlight"]["inventory"]["age_s"], "never read: no age")
        self.world.fail.clear()
        self.clock.t = 1121.0
        for _ in range(5):                                       # Owenlight, Owenheal, Owenfrost, Owenblade, Owentank
            self.step()
        inv = self.file()["members"]["Owentank"]["inventory"]
        self.assertEqual((inv["t"], "err_t" in inv, "error" in inv), (1125.0, False, False), "a good read: replaced")
        self.assertEqual(self.file()["members"]["Owenlight"]["inventory"]["t"], 1121.0)

    def test_the_inventory_comes_with_the_bag_read(self):
        self.make(bags_s=60)
        calls = [self.step() for _ in range(3)]
        self.assertEqual(sum(ts.count("inventory") for c in calls for ts in c.values()), 2, "one a round, no more")
        doc = self.file()
        self.assertEqual(doc["members"]["Owentank"]["inventory"], party_items.inventory(INV, 1001.0))
        self.assertEqual(doc["members"]["Owenlight"]["inventory"]["t"], 1002.0)
        self.assertEqual(self.rec["members"]["Owentank"]["bags"]["free"], 3, "the record's bags as before")
        self.assertNotIn("items", json.dumps(self.rec), "the record carries no item list")

    def test_a_write_that_fails_is_tried_again_30_s_later(self):
        self.make(quests_s=600)
        self.step()
        real = snapshot.write
        kws = []

        def write(rec, path, **kw):
            if path.name != "party_items.json":
                return real(rec, path, **kw)
            kws.append(kw)
            return False
        with mock.patch.object(runner.snapshot, "write", side_effect=write):
            self.step()                                          # t 1001: Owentank's quest log, the write fails
            self.assertEqual(kws, [{"tries": 1}], "one try, no sleeping retries (review-lootplus-p0 item 3)")
            self.c.items_due = lambda *a, **k: None              # no new reading from now on ...
            for _ in range(29):                                  # t 1002 .. 1030
                self.step()
            self.assertEqual(len(kws), 1, "not tried again before ITEMS_HOLD_S")
        self.assertIsNone(self.file())
        self.assertEqual(self.c.stats["items_write_failed"], 1)
        self.assertEqual(self.c.items_state()["members"]["Owentank"]["quests"]["t"], 1001.0,
                         "the reading kept in memory meanwhile (GET /api/party_items)")
        self.step()                                              # t 1031 = 1001 + 30
        self.assertEqual(list(self.file()["members"]["Owentank"]), ["quests"], "... the reading lands 30 s later")
        self.assertIsNone(self.c.items_hold_t)

    def test_a_held_file_costs_one_try_and_no_sleep(self):
        """Review-lootplus-p0-20261209 item 3 (each round 0.635 s longer while a reader held the file): held open by
        another process (Windows refuses the replace: PermissionError), the file gets one try, no sleep, the next
        ITEMS_HOLD_S later; snapshot.json is written every round; the readings stay in memory; no temp file is left.
        All four loot+ switches off (the defaults): the bag reads write the file, the same holds."""
        self.make(bags_s=60)
        self.assertEqual([self.c.tun[k] for k in ("loot_window_s", "quests_s", "equip_s", "skills_s")], [0] * 4)
        real, tries, sleeps, hold = os.replace, [], [], [True]

        def replace(src, dst):
            if str(dst).endswith("party_items.json") and hold[0]:
                tries.append(self.clock.t)
                raise PermissionError(13, "The process cannot access the file")
            return real(src, dst)
        with mock.patch.object(snapshot.os, "replace", side_effect=replace), \
                mock.patch.object(snapshot.time, "sleep", side_effect=sleeps.append):
            for _ in range(40):                                  # t 1000 .. 1039
                self.step()
            self.assertEqual((tries, sleeps), ([1001.0, 1031.0], []), "one try every 30 s, never a sleep")
            self.assertEqual(snapshot.read(self.tmp / "data" / "snapshot.json")["seq"], 40, "the record every round")
            self.assertEqual(sorted(self.c.items_state()["members"]),
                             sorted(NAMES))
            self.assertTrue(all("inventory" in m for m in self.c.items_state()["members"].values()),
                            "the five bag reads in memory")
            self.assertIsNone(self.file())
            hold[0] = False
            while self.clock.t < 1061.0:
                self.step()
            self.assertIsNone(self.file(), "still held back until 1031 + 30")
            self.step()                                          # t 1061
        self.assertEqual(sorted(n for n, m in self.file()["members"].items() if "inventory" in m), sorted(NAMES))
        self.assertEqual(self.c.stats["items_write_failed"], 2)
        self.assertEqual([p.name for p in (self.tmp / "data").iterdir() if p.name.endswith(".tmp")], [])

    def test_snapshot_write_sleeps_between_tries_only(self):
        """snapshot.write: tries=1 is one try and no sleep; tries=3 sleeps between the tries, not after the last."""
        path = self.tmp / "data" / "x.json"
        for tries, want in ((1, []), (3, [0.03, 0.06])):
            sleeps = []
            with mock.patch.object(snapshot.os, "replace", side_effect=PermissionError("in use")) as rep, \
                    mock.patch.object(snapshot.time, "sleep", side_effect=sleeps.append):
                self.assertFalse(snapshot.write({"a": 1}, path, tries=tries))
            self.assertEqual((rep.call_count, sleeps), (tries, want))
        self.assertTrue(snapshot.write({"a": 1}, path, tries=1))
        self.assertEqual(snapshot.read(path), {"a": 1})

    def test_snapshot_write_default_retries(self):
        """review-lootplus-p0-followup-20261209 low 1 (small batch item 6): the default every other writer uses
        (snapshot.json, module 2's guard files, the guards' output, marks, trades) is 6 tries, a sleep of 0.03 s more
        after each one but the last; a file held for two tries still lands, with two sleeps."""
        path = self.tmp / "data" / "y.json"
        sleeps = []
        with mock.patch.object(snapshot.os, "replace", side_effect=PermissionError("in use")) as rep, \
                mock.patch.object(snapshot.time, "sleep", side_effect=sleeps.append):
            self.assertFalse(snapshot.write({"a": 1}, path))
        self.assertEqual(rep.call_count, 6)
        self.assertEqual([round(s, 3) for s in sleeps], [0.03, 0.06, 0.09, 0.12, 0.15])
        self.assertEqual([p.name for p in path.parent.iterdir() if p.name.endswith(".tmp")], [], "the temp file goes")
        real, calls, sleeps = snapshot.os.replace, [], []

        def held_twice(src, dst):
            calls.append(dst)
            if len(calls) <= 2:
                raise PermissionError("a reader has it open")
            return real(src, dst)
        with mock.patch.object(snapshot.os, "replace", side_effect=held_twice), \
                mock.patch.object(snapshot.time, "sleep", side_effect=sleeps.append):
            self.assertTrue(snapshot.write({"b": 2}, path))
        self.assertEqual((len(calls), [round(s, 3) for s in sleeps]), (3, [0.03, 0.06]))
        self.assertEqual(snapshot.read(path), {"b": 2})

    @unittest.skipUnless(os.name == "nt", "Windows: an open file cannot be replaced")
    def test_snapshot_write_default_retries_a_really_held_file(self):
        """A reader holding the file open (Python's open(), as the guards and module 2 read it) for the whole call:
        all 6 tries fail, about 0.45 s of sleeps, the old content stays, no temp file is left."""
        path = self.tmp / "data" / "z.json"
        self.assertTrue(snapshot.write({"old": 1}, path))
        with open(path, encoding="utf-8"):
            t0 = time.monotonic()
            self.assertFalse(snapshot.write({"new": 2}, path))
            took = time.monotonic() - t0
        self.assertGreaterEqual(took, 0.4, "the default's five sleeps: 0.45 s")
        self.assertEqual(snapshot.read(path), {"old": 1})
        self.assertEqual([p.name for p in path.parent.iterdir() if p.name.endswith(".tmp")], [])

    def test_the_record_is_unchanged_with_every_read_on(self):
        """All the new reads on (window off): the scenario's records are byte for byte the window-off ones."""
        tmp = Path(tempfile.mkdtemp())
        gold = W.GOLDEN.read_text(encoding="utf-8").splitlines()
        recs, world, c, _ = W.run_scenario(tmp, quests_s=600, equip_s=600, skills_s=600)
        self.assertEqual([W.line(r) for r in recs], gold)
        self.assertTrue([t for _, t, _ in world.calls if t in TOOLS], "the reads did happen")
        self.assertTrue((tmp / "data" / "party_items.json").exists())


class Http(Base):
    def test_get_api_party_items(self):
        self.make(quests_s=600)
        self.step()
        self.step()
        srv = sightings_http.start(Sightings(), 0, party_items=self.c.items_state)
        try:
            self.assertEqual(srv.server_address[0], "127.0.0.1", "this machine only, as the other endpoints")
            with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/api/party_items", timeout=5) as r:
                got = json.loads(r.read().decode("utf-8"))
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual((got["ok"], got["schema"], got["written_ts"], got["every_s"]["quests_s"]),
                         (True, 1, 1001.0, 600))
        q = got["members"]["Owentank"]["quests"]
        self.assertEqual((q["t"], q["age_s"], len(q["collect"])), (1001.0, 1.0, 2))
        self.assertEqual(got["members"]["Owenlight"], {})

    def test_without_a_source_and_the_collectors_wiring(self):
        srv = sightings_http.start(Sightings(), 0)
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/api/party_items", timeout=5) as r:
                self.assertEqual(json.loads(r.read().decode("utf-8"))["ok"], False)
        finally:
            srv.shutdown()
            srv.server_close()
        self.make(sightings_port=8999)
        with mock.patch.object(runner.sightings_http, "start") as start:
            self.c.start_sightings_http()
        self.assertEqual(start.call_args.kwargs["party_items"], self.c.items_state, "no port opened in this test")


if __name__ == "__main__":
    unittest.main()
