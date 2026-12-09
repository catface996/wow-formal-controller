"""loot+ phase 0: data/party_items.json and GET /api/party_items (docs/design-loot-plus-20261209.md section 4;
Supervisor msg_2dcfee364331; review-lootplus-design-20261209 item 9). The bag read keeps its items and bags (no extra
call); quest_log / equipment / skills (read_one's keys qlog / equip / skills) every quests_s / equip_s / skills_s
seconds a member, 0 = never (the default), one read a round at most, by the bag read's rules; one extra read a member a
round at most (one skip set with the wide look, the NPC-only looks and the bag read); held and started by the backoff
like the other extra reads; the file only when a new reading came. Run from the project root:
python -m unittest discover -s collector/tests -t ."""
import json
import os
import tempfile
import threading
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
             "need": 10, "done": True, "status": "complete"}]},
            "the collect objectives only, done ones too (a full objective not handed in: its item is the quest's)")
        self.assertEqual(party_items.quests({"quests": []}, 2.0), {"t": 2.0, "collect": []})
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
        self.assertEqual(self.c.items_tried["skills"]["Owenlight"], t0, "tried again skills_s later")
        self.assertNotIn("Owenlight", self.c.items)
        self.assertIn("timeout", [x for x in self.lines() if x.get("items_error")][-1]["items_error"])
        self.c.inflight["Owenlight"][0].result(timeout=5)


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
        self.step()                                              # Owenlight's fails: nothing new
        self.assertEqual(self.file()["ts"], 1001.0, "a failed read writes nothing")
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

    def test_the_inventory_comes_with_the_bag_read(self):
        self.make(bags_s=60)
        calls = [self.step() for _ in range(3)]
        self.assertEqual(sum(ts.count("inventory") for c in calls for ts in c.values()), 2, "one a round, no more")
        doc = self.file()
        self.assertEqual(doc["members"]["Owentank"]["inventory"], party_items.inventory(INV, 1001.0))
        self.assertEqual(doc["members"]["Owenlight"]["inventory"]["t"], 1002.0)
        self.assertEqual(self.rec["members"]["Owentank"]["bags"]["free"], 3, "the record's bags as before")
        self.assertNotIn("items", json.dumps(self.rec), "the record carries no item list")

    def test_a_write_that_fails_is_tried_again(self):
        self.make(quests_s=600)
        self.step()
        real = snapshot.write
        with mock.patch.object(runner.snapshot, "write",
                               side_effect=lambda rec, path, **kw: False if path.name == "party_items.json"
                               else real(rec, path, **kw)):
            self.step()
        self.assertIsNone(self.file())
        self.assertEqual(self.c.stats["items_write_failed"], 1)
        self.c.items_due = lambda *a, **k: None                  # no new reading in the next round ...
        self.step()
        self.assertEqual(list(self.file()["members"]["Owentank"]), ["quests"], "... the reading still lands")

    def test_temp_file_and_rename_retried_while_the_file_is_held(self):
        """Windows: replacing a file a reader holds open fails (PermissionError): retried (snapshot.write), no temp
        file left."""
        self.make(quests_s=600)
        self.step()
        real, n = os.replace, {"held": 0}

        def held(src, dst):
            if str(dst).endswith("party_items.json") and n["held"] < 2:
                n["held"] += 1
                raise PermissionError("in use")
            return real(src, dst)
        with mock.patch.object(snapshot.os, "replace", side_effect=held), mock.patch.object(snapshot.time, "sleep"):
            self.step()
        self.assertEqual(n["held"], 2)
        self.assertEqual(list(self.file()["members"]["Owentank"]), ["quests"])
        self.assertEqual([p.name for p in (self.tmp / "data").iterdir() if p.name.endswith(".tmp")], [])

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
