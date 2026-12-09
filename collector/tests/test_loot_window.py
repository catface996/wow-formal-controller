"""loot+ phase 0: the corpse window (docs/design-loot-plus-20261209.md 3.6, 11.1 item 2; Supervisor msg_2dcfee364331;
review-lootplus-design-20261209 items 3 and 12 and the corpse request). While the whole party is out of the fight and
loot_window_s seconds after the last fight sign (or while loot+ asks for it), the every-round look goes without
alive: true; the record gets "corpses" (each viewing member's can / looted), "loot_window" and each member's
"corpse_view"; the guards see the same. Two guards: a fight sign (or an unread member) brings alive: true back the
next round; a member's corpse look of 40 makes his alternate until one comes back short. Run from the project root:
python -m unittest discover -s collector/tests -t ."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from collector import record, runner
from collector.sightings import entry_of
from collector.tests import loot_world as W

ALIVE, CORPSES = runner.LOOK_ARGS, runner.CORPSE_LOOK_ARGS
NAMES = list(W.MEMBERS)


def corpse_unit(n, x, **kw):
    return {"id": W.uid(500, n), "kind": "creature", "name": f"Corpse {n}", "reaction": "hostile", "alive": False,
            "level": 10, "rank": "normal", "hp": {"pct": 0}, "pos": [x, 1.0, 0.0], "can": ["loot"], "looted": False,
            "loot_owner": "", **kw}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.world, self.clock = W.World(), W.Clock()
        self.c = W.collector(self.tmp, self.world, self.clock, loot_window_s=90)

    def tearDown(self):
        self.c.close()

    def step(self):
        """One round, the next one 1 s later -> (its record, {member: "corpses" / "alive"}: how its every-round look
        went)."""
        rec = self.c.round()
        self.clock.t += 1.0
        looks = self.world.looks()
        return rec, {n: "corpses" if a == CORPSES else "alive" if a == ALIVE else repr(a) for n, a in looks.items()}

    def kind(self, looks):
        """"corpses" / "alive" when every member's look went the same way."""
        self.assertEqual(set(looks), set(NAMES), "every member's look")
        self.assertEqual(len(set(looks.values())), 1, looks)
        return next(iter(looks.values()))

    def kinds(self, n):
        return [self.kind(self.step()[1]) for _ in range(n)]

    def open_window(self, *units):
        """A fight in round 0 (Owentank in combat), out of it from round 1: round 2's looks are the first corpse
        looks."""
        self.world.units = list(units) or [corpse_unit(1, 6.0)]
        self.world.selfs["Owentank"]["combat"] = True
        r0, l0 = self.step()
        self.world.selfs["Owentank"]["combat"] = False
        r1, l1 = self.step()
        self.assertEqual((self.kind(l0), self.kind(l1)), ("alive", "alive"),
                         "round 0: no record yet; round 1: planned on round 0's record, which had the fight")
        self.assertFalse({"corpses", "loot_window"} & (set(r0) | set(r1)))

    def write_request(self, until, why="loot+ run #1"):
        p = self.tmp / "data" / "lootplus" / "corpse_request.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"until": until, "why": why}), encoding="utf-8")
        return p


class WindowOff(unittest.TestCase):
    """With the window off (loot_window_s 0, the default) the record is as it was before loot+: byte for byte but the
    times, against the records the collector of commit 1345a3a wrote for the same scenario (window_off_records.jsonl)."""

    def test_the_record_is_byte_for_byte_as_before(self):
        gold = W.GOLDEN.read_text(encoding="utf-8").splitlines()
        recs, world, c, _ = W.run_scenario(tempfile.mkdtemp(), loot_window_s=0)
        self.assertEqual(len(gold), W.STEPS)
        for k, (rec, want) in enumerate(zip(recs, gold)):
            self.assertEqual(W.line(rec), want, f"record {k}")
            self.assertFalse({"corpses", "loot_window"} & set(rec))
            self.assertFalse(any("corpse_view" in m or "look_full" in m for m in rec["members"].values()))
        looks = [a for _, t, a in world.calls if t == "look"]
        self.assertEqual(len(looks), 3 * W.STEPS)
        self.assertTrue(all(a == ALIVE for a in looks), "every look with alive: true, after the fight too")
        self.assertEqual(c.fight_t, 1004.0, "the fight was seen (round 4: still in combat)")

    def test_the_default_is_off_and_a_request_needs_it_on(self):
        tmp = Path(tempfile.mkdtemp())
        p = tmp / "data" / "lootplus" / "corpse_request.json"
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps({"until": 5000.0, "why": "test"}), encoding="utf-8")
        recs, world, _, _ = W.run_scenario(tmp)
        self.assertTrue(all("corpses" not in r for r in recs))
        self.assertTrue(all(a == ALIVE for _, t, a in world.calls if t == "look"),
                        "loot_window_s 0: a corpse request does not open the window either")

    def test_the_look_args(self):
        self.assertEqual(ALIVE, {"kinds": ["creature", "player", "npc"], "reaction": ["hostile", "neutral", "friendly"],
                                 "alive": True, "limit": 40}, "the every-round look outside the window: unchanged")
        self.assertEqual(CORPSES, {"kinds": ["creature", "player", "npc"],
                                   "reaction": ["hostile", "neutral", "friendly"], "limit": 40},
                         "the same look without alive: no other change, no extra call")


class WindowOn(Base):
    def test_the_guards_see_the_same(self):
        """The scenario with loot_window_s 90: rounds 6-8 look without alive (record 5 is the first without anyone
        fighting); every record without what the window adds is the window-off record, byte for byte: the corpses
        never reach the mobs, the party's seen_by / target / cast, the attackers, the bags."""
        gold = W.GOLDEN.read_text(encoding="utf-8").splitlines()
        recs, world, c, _ = W.run_scenario(tempfile.mkdtemp(), loot_window_s=90)
        for k, (rec, want) in enumerate(zip(recs, gold)):
            self.assertEqual(W.line(rec, window=True), want, f"record {k}")
        self.assertEqual([("corpses" in r, "loot_window" in r) for r in recs],
                         [(False, False)] * 6 + [(True, True)] * 3)
        self.assertEqual([[m.get("corpse_view") for m in r["members"].values()] for r in recs],
                         [[False] * 3] * 6 + [[True] * 3] * 3,
                         "review-lootplus-p0 item 2: corpse_view in every record while loot_window_s > 0, false "
                         "while the window is closed (no key: a collector before loot+, or loot_window_s 0)")
        self.assertEqual([[m.get("look_full") for m in r["members"].values()] for r in recs], [[False] * 3] * 9,
                         "item 7: look_full in every record too; no look of the scenario came back with 40")
        looks = [a for _, t, a in world.calls if t == "look"]
        self.assertEqual(looks, [ALIVE] * 18 + [CORPSES] * 9, "three members a round; still one look each")
        self.assertEqual(recs[6]["loot_window"], {"until": 1094.0, "by": ["fight"], "why": None, "alternating": []},
                         "90 s after round 4 (t0 1004), the last record with a fight sign")
        self.assertEqual([m["name"] for m in recs[6]["mobs"]], ["Stonetusk Boar"], "no corpse among the mobs")

    def test_each_members_can_and_looted(self):
        recs, _, _, _ = W.run_scenario(tempfile.mkdtemp(), loot_window_s=90)
        everyone = ["Owenfrost", "Owenheal", "Owentank"]
        bandit, thug, murloc = recs[6]["corpses"]
        self.assertEqual(bandit, {"id": W.BANDIT, "entry": 116, "name": "Defias Bandit", "pos": [5.0, 0.0, 0.0],
                                  "map": 0, "level": 12, "rank": "normal", "loot_owner": "Owentank",
                                  "can": ["Owenheal"], "looted": ["Owenfrost", "Owentank"], "seen_by": everyone},
                         "Owentank looted it, Owenheal still sees his own share: the quest-item signal")
        self.assertEqual((thug["entry"], thug["loot_owner"], thug["can"], thug["looted"], thug["rank"]),
                         (38, None, everyone, [], "elite"), "free for all: no owner (an empty loot_owner), all can")
        self.assertEqual((murloc["can"], murloc["looted"], murloc["loot_owner"]), ([], everyone, "Owentank"))
        self.assertEqual(set(bandit), {"id", "entry", "name", "pos", "map", "level", "rank", "loot_owner", "can",
                                       "looted", "seen_by"}, "the design's fields (section 3.6)")
        self.assertEqual(entry_of(W.BANDIT), 116)
        self.assertEqual([c["name"] for c in recs[6]["corpses"]],
                         ["Defias Bandit", "Defias Thug", "Murloc Coastrunner"], "nearest first")
        self.assertEqual(recs[7]["corpses"], recs[6]["corpses"])

    def test_only_the_members_that_view_count(self):
        """Review item 3: a member whose look did not go without alive (or did not come back) is no viewer: its
        corpse_view is false and it is in no corpse's can / looted / seen_by (not viewing is not "gone")."""
        self.open_window(corpse_unit(1, 6.0))
        self.world.fail[("Owenfrost", "look")] = runner.mcp.ToolError("look: server busy")
        rec, looks = self.step()
        self.assertEqual(looks["Owenfrost"], "corpses", "sent without alive, failed")
        self.assertEqual({n: m["corpse_view"] for n, m in rec["members"].items()},
                         {"Owentank": True, "Owenheal": True, "Owenfrost": False})
        self.assertEqual(rec["corpses"][0]["seen_by"], ["Owenheal", "Owentank"])
        rec, looks = self.step()
        self.assertEqual((self.kind(looks), "corpses" in rec), ("alive", False),
                         "an unread member may be fighting: the window closes (self.fighting)")

    def test_the_window_ends_loot_window_s_after_the_last_fight_sign(self):
        self.c.close()
        self.c = W.collector(self.tmp, self.world, self.clock, loot_window_s=5)
        self.open_window()                               # the fight in round 0 (t0 1000)
        self.assertEqual(self.kinds(5), ["corpses"] * 4 + ["alive"], "t0 1002-1005: within 5 s of 1000; 1006: closed")
        self.world.selfs["Owenheal"]["combat"] = True    # a new fight (round t0 1007) ...
        self.assertEqual(self.kinds(1), ["alive"])
        self.world.selfs["Owenheal"]["combat"] = False
        self.assertEqual(self.kinds(7), ["alive"] + ["corpses"] * 4 + ["alive"] * 2,
                         "... the window again, counted from its last fight sign (1007): t0 1009-1012")

    def test_off_at_run_time_and_on_again(self):
        """loot_window_s is re-read every round, like the other tunables."""
        self.open_window()
        self.assertEqual(self.kinds(1), ["corpses"])
        cfg = json.loads((self.tmp / "config.json").read_text(encoding="utf-8"))
        (self.tmp / "config.json").write_text(json.dumps({**cfg, "loot_window_s": 0}), encoding="utf-8")
        rec, looks = self.step()
        self.assertEqual((self.kind(looks), "corpses" in rec, "loot_window" in rec), ("alive", False, False))
        (self.tmp / "config.json").write_text(json.dumps({**cfg, "loot_window_s": 90, "poll_s": 1, "range_yd": 99}),
                                              encoding="utf-8")
        self.assertEqual(self.kinds(1), ["corpses"], "on again: still within 90 s of the fight")

    def test_no_window_before_any_fight(self):
        self.world.units = [corpse_unit(1, 6.0)]
        self.assertEqual(self.kinds(4), ["alive"] * 4, "no fight sign seen since the start: nothing to loot after")

    def test_the_wide_and_npc_only_looks_and_the_cache_are_as_they_were(self):
        """Review item 12: only the record's look changes; the sightings cache gets the corpse looks without their
        corpses (it gets corpses from the wide look, as before)."""
        self.c.close()
        cfg = {"poll_s": 1, "status_s": 1, "sightings_port": 8999, "bags_s": 0, "loot_window_s": 90,
               "members": W.MEMBERS}
        (self.tmp / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
        self.c = runner.Collector(self.tmp / "config.json", self.tmp / "data" / "snapshot.json", self.tmp / "logs",
                                  client_factory=self.world.client, clock=self.clock, sleep=lambda s: None,
                                  out=lambda s: None)
        cid = W.uid(500, 1)
        self.world.units = [corpse_unit(1, 6.0, only=["Owenheal"])]   # only Owenheal sees it
        self.world.selfs["Owentank"]["combat"] = True
        got = []
        for k in range(5):     # the wide look's turn: Owentank, Owenheal, Owenfrost, Owentank, Owenheal
            if k == 1:
                self.world.selfs["Owentank"]["combat"] = False
            if k == 2:
                self.c.sightings.items.clear()               # what round 1's wide look of Owenheal's brought
            self.world.calls = []
            rec = self.c.round()
            self.clock.t += 1
            wide = [n for n, t, a in self.world.calls if t == "look" and a == runner.WIDE_LOOK_ARGS]
            got.append((wide, [c["id"] for c in rec.get("corpses", [])], cid in self.c.sightings.items))
            others = [a for _, t, a in self.world.calls if t == "look" and a.get("kinds") != ALIVE["kinds"]]
            self.assertTrue(all(a in (runner.WIDE_LOOK_ARGS, runner.QUEST_LOOK_ARGS) for a in others), others)
        self.assertEqual(got[2:], [(["Owenfrost"], [cid], False), (["Owentank"], [cid], False),
                                   (["Owenheal"], [cid], True)],
                         "in the record from Owenheal's corpse look every round; in the cache from his wide look only")
        self.assertEqual(self.c.sightings.items[cid]["category"], "corpse")


class Request(Base):
    """loot+ asks for the window (data/lootplus/corpse_request.json {"until", "why"}, loot+ the only writer): with
    loot_window_s on and the whole party out of the fight it is open until then, REQUEST_MAX_S (120 s) at most; a
    missing or bad file is none."""

    def calm_rounds(self, n=1):
        """n rounds with nobody fighting (the first record makes that known)."""
        self.world.units = [corpse_unit(1, 6.0)]
        return self.kinds(n)

    def test_a_request_opens_the_window_without_a_fight(self):
        self.assertEqual(self.calm_rounds(2), ["alive", "alive"])
        self.write_request(1010.0, why="loot+ run #3")
        rec, looks = self.step()                              # t0 1002
        self.assertEqual(self.kind(looks), "corpses")
        self.assertEqual(rec["loot_window"], {"until": 1010.0, "by": ["request"], "why": "loot+ run #3",
                                              "alternating": []})
        self.assertEqual([c["id"] for c in rec["corpses"]], [W.uid(500, 1)])
        self.assertEqual(self.kinds(7), ["corpses"] * 7, "t0 1003-1009")
        self.assertEqual(self.kinds(1), ["alive"], "t0 1010: its until has come")

    def test_at_most_120_s_after_the_files_mtime_and_a_rewrite_is_a_new_request(self):
        """Design 3.6 (review-lootplus-p0-20261209 item 8): until counts at most to the file's modification time +
        REQUEST_MAX_S, whenever the collector first reads it."""
        self.calm_rounds(1)
        p = self.write_request(9999.0)
        os.utime(p, (1001.0, 1001.0))                         # written at 1001
        rec, _ = self.step()                                  # t0 1001
        self.assertEqual(rec["loot_window"]["until"], 1001.0 + runner.REQUEST_MAX_S)
        self.clock.t = 1120.0
        self.assertEqual(self.kinds(1), ["corpses"])
        self.clock.t = 1121.0
        self.assertEqual(self.kinds(1), ["alive"], "120 s after the file's mtime")
        p = self.write_request(9999.0, why="loot+ run #2")
        os.utime(p, (1122.0, 1122.0))                         # a new write (mtime), as loot+ would
        rec, looks = self.step()
        self.assertEqual((self.kind(looks), rec["loot_window"]["until"]), ("corpses", 1122.0 + runner.REQUEST_MAX_S))

    def test_a_request_read_late_counts_from_its_mtime(self):
        """Written in the fight (or before a collector restart), read later: the 120 s count from the write, not
        from the round that first read it; a restarted collector gives it no new 120 s."""
        self.calm_rounds(1)
        p = self.write_request(9999.0, why="written during the fight")
        os.utime(p, (950.0, 950.0))
        rec, looks = self.step()                              # t0 1001: first read
        self.assertEqual((self.kind(looks), rec["loot_window"]["until"]), ("corpses", 1070.0))
        self.clock.t = 1069.0
        self.assertEqual(self.kinds(1), ["corpses"])
        self.assertEqual(self.kinds(1), ["alive"], "t0 1070: 950 + 120")
        self.c.close()
        self.clock.t = 1030.0
        self.c = W.collector(self.tmp, self.world, self.clock, loot_window_s=90)   # a restart
        self.assertEqual(self.kinds(1), ["alive"], "the first round: no record yet (everyone may be fighting)")
        rec, looks = self.step()
        self.assertEqual((self.kind(looks), rec["loot_window"]["until"]), ("corpses", 1070.0),
                         "the same file after a restart: still 950 + 120, not 1031 + 120")

    def test_a_request_caught_mid_replace_keeps_the_last_one(self):
        """Review-lootplus-p0-20261209 item 9: loot+ replacing the file as the collector reads it (PermissionError):
        this round goes on with the last request, the next round reads the new one."""
        self.calm_rounds(1)
        self.write_request(1050.0, why="loot+ run #1")
        rec, _ = self.step()
        self.assertEqual((rec["loot_window"]["until"], rec["loot_window"]["why"]), (1050.0, "loot+ run #1"))
        p = self.write_request(1060.0, why="loot+ run #2")
        os.utime(p, ns=(time.time_ns(), time.time_ns() + 10_000_000))
        real, held = Path.read_text, []

        def read_text(path, *a, **k):
            if path == p and not held:
                held.append(path)
                raise PermissionError(13, "The process cannot access the file", str(path))
            return real(path, *a, **k)
        with mock.patch.object(Path, "read_text", read_text):
            rec, looks = self.step()
            self.assertEqual(held, [p], "the read was refused once")
            self.assertEqual((self.kind(looks), rec["loot_window"]["until"], rec["loot_window"]["why"]),
                             ("corpses", 1050.0, "loot+ run #1"), "the last request holds this round")
            rec, looks = self.step()
        self.assertEqual((self.kind(looks), rec["loot_window"]["until"], rec["loot_window"]["why"]),
                         ("corpses", 1060.0, "loot+ run #2"), "read again the next round: the new one")

    def test_the_whole_party_out_of_the_fight_and_loot_window_s_on(self):
        self.calm_rounds(1)
        self.write_request(1050.0)
        self.world.selfs["Owenfrost"]["combat"] = True
        self.assertEqual(self.kinds(3), ["corpses", "alive", "alive"], "a fight closes it from the next round on")
        self.world.selfs["Owenfrost"]["combat"] = False
        rec, looks = self.step()
        self.assertEqual(self.kinds(1), ["corpses"])
        self.assertEqual(self.c.window_state(self.clock.t)["by"], ["fight", "request"], "both: the later until")
        self.assertEqual(self.c.window_state(self.clock.t)["until"], max(1050.0, self.c.fight_t + 90))
        cfg = json.loads((self.tmp / "config.json").read_text(encoding="utf-8"))
        (self.tmp / "config.json").write_text(json.dumps({**cfg, "loot_window_s": 0}), encoding="utf-8")
        self.assertEqual(self.kinds(1), ["alive"], "loot_window_s 0: the request does not count")

    def test_a_missing_or_bad_file_is_none(self):
        self.calm_rounds(1)
        p = self.write_request(1050.0)
        self.assertEqual(self.kinds(1), ["corpses"])
        for bad in ("{not json", json.dumps([1050.0]), json.dumps({"until": "soon"}), json.dumps({"why": "x"}),
                    json.dumps({"until": True}), json.dumps({"until": float("inf")}).replace("Infinity", "1e999")):
            p.write_text(bad, encoding="utf-8")
            os.utime(p, ns=(time.time_ns(), time.time_ns() + 10_000_000))
            self.assertEqual(self.kinds(1), ["alive"], bad)
        self.write_request(1050.0)
        os.utime(p, ns=(time.time_ns(), time.time_ns() + 20_000_000))
        self.assertEqual(self.kinds(1), ["corpses"])
        p.unlink()
        self.assertEqual(self.kinds(1), ["alive"], "the file gone: no request")
        self.write_request(self.clock.t - 1)
        self.assertEqual(self.kinds(1), ["alive"], "an until in the past")


class FightBringsAliveBack(Base):
    """Guard a) (11.1 item 2 a, review item 12): the window only while the whole party is out of the fight (nobody in
    combat, attacked or unread in the last record); and the next round's look has alive: true again."""

    def assert_back(self, make_fight, end_fight):
        self.open_window()
        rec, looks = self.step()
        self.assertEqual((self.kind(looks), "corpses" in rec), ("corpses", True))
        make_fight()
        rec, looks = self.step()
        self.assertEqual(looks["Owentank"], "corpses", "this round was planned on the last record (no fight yet)")
        for _ in range(3):
            rec, looks = self.step()
            self.assertEqual((self.kind(looks), "corpses" in rec, "loot_window" in rec), ("alive", False, False),
                             "alive: true from the next round on, as long as it goes on")
        end_fight()
        self.assertEqual(self.kinds(2), ["alive", "corpses"], "planned on the last fight record, then the window again")

    def test_a_member_in_combat(self):
        heal = self.world.selfs["Owenheal"]
        self.assert_back(lambda: heal.update(combat=True), lambda: heal.update(combat=False))
        self.assertTrue(record.fight_sign({"members": {"A": {"combat": True}}, "mobs": []}))

    def test_a_member_attacked_not_in_combat(self):
        """By a mob nobody sees (its own status lists it): attacked, combat still false by its look."""
        st = {"life": {"state": "alive"}, "map": 0, "zone": "Westfall",
              "attacker_details": [{"id": "W", "name": "Wall Mob", "level": 12, "distance": 5.0}]}
        self.assert_back(lambda: self.world.status.update(Owenfrost=st), lambda: self.world.status.pop("Owenfrost"))
        self.assertFalse(any(s["combat"] for s in self.world.selfs.values()))

    def test_an_unread_member(self):
        self.assert_back(lambda: self.world.fail.update({("Owenfrost", "look"): runner.mcp.ToolError("busy")}),
                         self.world.fail.clear)

    def test_a_mob_on_an_unread_member_counts_as_a_fight_sign(self):
        """The window's time restarts from a record where only a mob on a member says there is a fight (his own read
        failed, nobody else in combat or attacked); a member merely unread does not restart it."""
        self.c.close()
        self.c = W.collector(self.tmp, self.world, self.clock, loot_window_s=5)
        self.open_window()                                    # fight sign at t0 1000
        mob = {"id": W.uid(116, 9), "kind": "creature", "name": "Defias Bandit", "reaction": "hostile", "alive": True,
               "level": 12, "rank": "normal", "hp": {"pct": 100}, "pos": [20.0, 0.0, 0.0],
               "target": {"id": "2138", "name": "Owenfrost"}}
        self.world.fail[("Owenfrost", "look")] = runner.mcp.ToolError("look: server busy")
        self.world.units.append(mob)
        rec, _ = self.step()                                  # t0 1002: Owenfrost unread, the mob on him
        self.assertFalse(any(m["combat"] or m["attacked"] for m in rec["members"].values()))
        self.assertTrue(record.fight_sign(rec))
        self.world.fail.clear()
        self.world.units.remove(mob)
        self.assertEqual(self.kinds(7), ["alive"] + ["corpses"] * 4 + ["alive"] * 2,
                         "t0 1004-1007: within 5 s of 1002 (counted from 1000 it would end after 1005)")
        # the same with Owenfrost unread and no mob: the time still counts from the last sign
        self.world.selfs["Owentank"]["combat"] = True
        self.step()                                           # sign at t0 1010
        self.world.selfs["Owentank"]["combat"] = False
        self.world.fail[("Owenfrost", "look")] = runner.mcp.ToolError("look: server busy")
        self.step()                                           # t0 1011: unread, no sign
        self.world.fail.clear()
        self.assertEqual(self.kinds(6), ["alive"] + ["corpses"] * 3 + ["alive"] * 2, "t0 1013-1015: from 1010")

    def test_fight_sign(self):
        quiet = {"members": {"A": {"ok": True, "combat": False, "attacked": False}, "B": {"ok": False, "combat": None,
                                                                                          "attacked": None}},
                 "mobs": [{"id": "1", "attacking": None}]}
        self.assertFalse(record.fight_sign(quiet))
        self.assertTrue(record.fight_sign({**quiet, "members": {"A": {"ok": True, "combat": True, "attacked": False}}}))
        self.assertTrue(record.fight_sign({**quiet, "members": {"A": {"ok": True, "combat": False, "attacked": True}}}))
        self.assertTrue(record.fight_sign({**quiet, "mobs": [{"id": "1", "attacking": "B"}]}))


class FullLooksAlternate(Base):
    """Guard b) (11.1 item 2 b, review item 12): per member: a corpse look of 40 and that member's next look goes with
    alive: true, then his alternate (one without, one with) until a corpse look comes back short of 40, then without
    every round again; a closed window forgets it (a new one starts afresh). count_full counts on."""

    @staticmethod
    def crowd(n, only=None):
        units = [corpse_unit(k, 3.0 + k) for k in range(n)]
        for u in units if only else ():
            u["only"] = only
        return units

    def test_alternate_until_one_comes_back_short(self):
        self.open_window(*self.crowd(45))
        got, full = [], []
        for k in range(10):
            if k == 5:
                self.world.units = self.crowd(30)    # looted and gone: 30 corpses + 2 players, short of 40
            rec, looks = self.step()
            got.append((self.kind(looks), len(rec.get("corpses") or []), rec["loot_window"]["alternating"]))
            full.append({m["look_full"] for m in rec["members"].values()})
        everyone = sorted(NAMES)
        self.assertEqual(got, [("corpses", 38, []), ("alive", 0, everyone), ("corpses", 38, everyone),
                               ("alive", 0, everyone), ("corpses", 38, everyone), ("alive", 0, everyone),
                               ("corpses", 30, everyone), ("corpses", 30, []), ("corpses", 30, []),
                               ("corpses", 30, [])],
                         "40 entities each (2 players, the 38 nearest corpses); short of 40: every round again")
        self.assertEqual(full, [{True}, {False}] * 3 + [{False}] * 4,
                         "review-lootplus-p0 item 7: look_full says which look came back with 40 in the round it did "
                         "(the first one too, while alternating is still [])")
        self.c.stats["t0"] = time.time() - 60
        self.c.summary(force=True)
        line = [json.loads(x) for x in (self.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8").splitlines()
                if '"summary"' in x][-1]["summary"]
        self.assertEqual(line["loot_window"], {"rounds": 10, "corpse_looks": 21, "full": 9})
        self.assertEqual(line["look_full"], {n: 3 for n in NAMES}, "count_full counts the full corpse looks")

    def test_per_member(self):
        self.open_window(*self.crowd(45, only=["Owenfrost"]))
        got = [self.step() for _ in range(4)]
        self.assertEqual([lk["Owenfrost"] for _, lk in got], ["corpses", "alive", "corpses", "alive"])
        self.assertEqual({(lk["Owentank"], lk["Owenheal"]) for _, lk in got}, {("corpses", "corpses")},
                         "the others' looks are short of 40: theirs go without alive every round")
        rec = got[1][0]
        self.assertEqual(({n: m["corpse_view"] for n, m in rec["members"].items()}, rec["loot_window"]["alternating"]),
                         ({"Owentank": True, "Owenheal": True, "Owenfrost": False}, ["Owenfrost"]))
        self.assertEqual(rec["corpses"], [], "the crowd is Owenfrost's alone: nobody viewing sees it this round")
        self.assertEqual([[r["members"][n]["look_full"] for n in NAMES] for r, _ in got],
                         [[False, False, True], [False] * 3] * 2, "his look_full alone, in his full rounds")

    def test_a_new_window_starts_afresh(self):
        self.c.close()
        self.c = W.collector(self.tmp, self.world, self.clock, loot_window_s=3)
        self.open_window(*self.crowd(45))
        self.assertEqual(self.kinds(3), ["corpses", "alive", "alive"], "t0 1002 full, 1003 alive, 1004 closed")
        self.assertEqual(self.c.crowded, set())
        self.world.selfs["Owentank"]["combat"] = True
        self.step()
        self.world.selfs["Owentank"]["combat"] = False
        self.assertEqual(self.kinds(2), ["alive", "corpses"], "a new window starts with corpse looks")
        self.world.selfs["Owentank"]["combat"] = True         # a fight in the middle of the alternation ...
        self.assertEqual(self.kinds(2), ["alive", "alive"])
        self.world.selfs["Owentank"]["combat"] = False
        self.assertEqual(self.kinds(2), ["alive", "corpses"], "... and the window after it starts afresh too")


class Contract(Base):
    """What loot+ reads in every record while loot_window_s > 0 (review-lootplus-p0-20261209 items 2 and 7)."""

    def test_corpse_view_false_and_look_full_with_the_window_closed(self):
        """No fight yet (no window), 45 living mobs around: every member's corpse_view false, look_full true (an
        alive look of 40 cuts the farther mobs too: this record's mobs may miss some)."""
        self.world.units = [{"id": W.uid(600, k), "kind": "creature", "name": f"Kobold {k}", "reaction": "hostile",
                             "alive": True, "level": 10, "rank": "normal", "hp": {"pct": 100},
                             "pos": [3.0 + k, 5.0, 0.0]} for k in range(45)]
        for _ in range(2):
            rec, looks = self.step()
            self.assertEqual(self.kind(looks), "alive")
            self.assertNotIn("loot_window", rec)
            self.assertEqual({n: (m["corpse_view"], m["look_full"]) for n, m in rec["members"].items()},
                             {n: (False, True) for n in NAMES})
        self.world.units = self.world.units[:5]
        rec, _ = self.step()
        self.assertEqual({m["look_full"] for m in rec["members"].values()}, {False})
        self.world.fail[("Owenheal", "look")] = runner.mcp.ToolError("look: server busy")
        rec, _ = self.step()
        self.assertEqual((rec["members"]["Owenheal"]["corpse_view"], rec["members"]["Owenheal"]["look_full"]),
                         (False, False), "an unread member: both false")

    def test_a_member_still_reading_is_no_corpse_look(self):
        """A member whose read is still running gets no call this round: not counted in the corpse looks (summary
        "corpse_looks"), not the last round's corpse looks, corpse_view false. (A member left waiting is unread in the
        record before, so the window is closed; this forces both, as a guard on the count.)"""
        from concurrent.futures import Future
        self.open_window()
        self.step()
        before = self.c.stats["corpse_looks"]
        self.c.inflight["Owenfrost"] = (Future(), self.clock.t - 1.0)   # never done
        self.c.fighting = set()
        rec, looks = self.step()
        self.assertNotIn("Owenfrost", looks, "no call to a member whose read still runs")
        self.assertIn("Owenfrost", rec["waiting"])
        self.assertEqual(self.c.stats["corpse_looks"] - before, 2, "the two looks that went, not three")
        self.assertEqual(self.c.corpse_last, {"Owentank", "Owenheal"})
        self.assertFalse(rec["members"]["Owenfrost"]["corpse_view"])


class Record(unittest.TestCase):
    """record.py: corpses_of, alive_only, build_record(corpses=<viewers>)."""
    MEMBERS = {"Owentank": {"server": "s1", "id": "2136"}, "Owenheal": {"server": "s2", "id": "2137"},
               "Owenfrost": {"server": "s3", "id": "2138"}}

    @staticmethod
    def look(pos, ents):
        return {"self": {"level": 22, "pos": pos, "hp_pct": 100, "hp": {"cur": 1, "max": 1}, "combat": False},
                "entities": ents}

    def test_corpses_merge_the_viewers_nearest_sighting_first(self):
        cid, npc = W.uid(116, 1), W.uid(2228, 2)
        far = {"id": cid, "kind": "creature", "name": "Bandit", "alive": False, "level": 12, "rank": "normal",
               "pos": [10, 0, 0], "distance": 10.0, "can": ["loot"], "looted": False, "loot_owner": ""}
        near = dict(far, pos=[1, 0, 0], distance=3.0, can=[], looted=True, loot_owner="Owenheal", level=13)
        dead_npc = {"id": npc, "kind": "npc", "name": "Farmer", "reaction": "hostile", "alive": False,
                    "pos": [2, 0, 0], "can": ["loot"]}
        skip = [{"id": "2137", "kind": "player", "alive": False, "pos": [0, 0, 0]},
                {"id": W.uid(1, 3), "kind": "creature", "alive": True, "pos": [1, 0, 0]},
                {"id": W.uid(1, 4), "kind": "object", "alive": False, "pos": [1, 0, 0]},
                {"kind": "creature", "alive": False, "pos": [1, 0, 0]}, "junk"]
        looks = {"Owentank": self.look([0, 0, 0], [far, *skip]), "Owenheal": self.look([4, 0, 0], [near, dead_npc]),
                 "Owenfrost": {"_error": "timeout"}}
        out = record.corpses_of(self.MEMBERS, looks, {"Owentank": {"map": 0}, "Owenheal": {"map": 1}})
        self.assertEqual(out, [
            {"id": npc, "entry": 2228, "name": "Farmer", "pos": [2, 0, 0], "map": 1, "level": None, "rank": None,
             "loot_owner": None, "can": ["Owenheal"], "looted": [], "seen_by": ["Owenheal"]},
            {"id": cid, "entry": 116, "name": "Bandit", "pos": [1, 0, 0], "map": 1, "level": 13, "rank": "normal",
             "loot_owner": "Owenheal", "can": ["Owentank"], "looted": ["Owenheal"],
             "seen_by": ["Owenheal", "Owentank"]}],
            "a dead hostile NPC (no distance: from the viewer's pos, 2 yd) before the bandit (3 yd); the nearest "
            "viewer's fields and map; players, living units, objects, units without an id, failed looks left out")

    def test_the_rest_of_the_record_is_built_from_the_living_units(self):
        """A dead party member the server would mark alive: false (live looks so far showed dead members as alive:
        true, hp 0) leaves its seen_by as alive: true would; corpses never reach the mobs; only the viewers' looks
        make the corpses."""
        corpse = {"id": W.uid(116, 1), "kind": "creature", "name": "Bandit", "reaction": "hostile", "alive": False,
                  "pos": [1, 0, 0], "distance": 1.0, "can": ["loot"], "target": {"id": "2137"}}
        mob = {"id": W.uid(38, 2), "kind": "creature", "name": "Thug", "reaction": "hostile", "alive": True,
               "pos": [3, 0, 0], "distance": 3.0}
        dead_heal = {"id": "2137", "kind": "player", "name": "Owenheal", "alive": False, "pos": [2, 0, 0]}
        raw = {"Owentank": self.look([0, 0, 0], [corpse, dead_heal, mob]), "Owenheal": self.look([2, 0, 0], [mob]),
               "Owenfrost": self.look([4, 0, 0], [corpse, mob])}
        living = {n: record.alive_only(lk) for n, lk in raw.items()}
        self.assertEqual([len(lk["entities"]) for lk in living.values()], [1, 1, 1])
        args = ({}, {}, 100, 3.0)
        viewers = {"Owentank", "Owenheal", "Owenfrost"}
        with_corpses = record.build_record(self.MEMBERS, raw, *args, corpses=viewers)
        without = record.build_record(self.MEMBERS, living, *args)
        self.assertEqual({k: v for k, v in with_corpses.items() if k not in ("corpses", "members")},
                         {k: v for k, v in without.items() if k != "members"})
        self.assertEqual({n: {k: v for k, v in m.items() if k != "corpse_view"}
                          for n, m in with_corpses["members"].items()}, without["members"])
        self.assertEqual(with_corpses["members"]["Owenheal"]["seen_by"], [])
        self.assertEqual([m["name"] for m in with_corpses["mobs"]], ["Thug"])
        self.assertEqual([(c["name"], c["seen_by"]) for c in with_corpses["corpses"]],
                         [("Bandit", ["Owenfrost", "Owentank"])])
        one = record.build_record(self.MEMBERS, raw, *args, corpses={"Owentank"})
        self.assertEqual(([c["seen_by"] for c in one["corpses"]], [m["corpse_view"] for m in one["members"].values()]),
                         ([["Owentank"]], [True, False, False]), "Owenfrost's look is no viewer's: not counted")
        none = record.build_record(self.MEMBERS, raw, *args, corpses=set())
        self.assertEqual((none["corpses"], [m["corpse_view"] for m in none["members"].values()]), ([], [False] * 3))
        plain = record.build_record(self.MEMBERS, raw, *args)
        self.assertNotIn("corpses", plain)
        self.assertNotIn("corpse_view", plain["members"]["Owentank"])
        self.assertEqual([m["name"] for m in plain["mobs"]], ["Thug"], "is_mob leaves corpses out anyway")
        self.assertEqual(record.alive_only({"_error": "x"}), {"_error": "x"})


if __name__ == "__main__":
    unittest.main()
