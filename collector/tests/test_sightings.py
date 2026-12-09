"""The sightings cache (collector/sightings.py) and its page / API (collector/sightings_http.py): user 2026-12-05
"直接放在内存中，不放json，不放Redis，但是，要做一个展示界面，能查看，那时间先后倒序查看，要把物品种类聚合成下拉". Run from the
project root: python -m unittest discover -s collector/tests -t ."""
import http.client
import json
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from collector import runner, sightings_http
from collector.atlas import Atlas
from collector.mapcoord import Zones
from collector.sightings import Sightings, category, entry_of

OGRE, OGRE2, HERB = "17379390981792429956", "17379390981792429943", "17370383789963900221"
SVEN, LARS = "17379390967240462492", "17379390977004802203"     # Duskwood quest givers, entries 311 / 893 (live)


def sven(eid=SVEN, pos=(-10329.0, 623.1, 27.2), status="available", roles=("questgiver",), dist=20.0, name="Sven Yorgen"):
    e = {"id": eid, "kind": "npc", "name": name, "level": 20, "rank": "normal", "reaction": "friendly",
         "alive": True, "hp": {"pct": 100}, "pos": list(pos), "distance": dist, "can": ["talk", "quest"],
         "roles": list(roles)}
    if status is not None:
        e["quest_status"] = status
    return e


def look(entities, pos=(0, 0, 0), level=23):
    return {"self": {"level": level, "pos": list(pos), "hp_pct": 100}, "entities": list(entities)}


def ogre(eid=OGRE, hp=100, dist=10.0, alive=True, **kw):
    return {"id": eid, "kind": "creature", "name": "Mo'grosh Ogre", "level": 19, "rank": "elite", "reaction": "hostile",
            "alive": alive, "hp": {"pct": hp}, "pos": [-4978.98, -3914.4, 306.09], "distance": dist, **kw}


def herb(dist=31.9):
    return {"id": HERB, "kind": "object", "name": "Briarthorn", "can": ["gather"], "gather_skill": "herbalism",
            "go_type": 3, "quest_objective": False, "pos": [-4921.13, -3886.59, 303.86], "distance": dist}


class Kinds(unittest.TestCase):
    def test_categories(self):
        self.assertEqual(category(ogre()), "mob_hostile")
        self.assertEqual(category({**ogre(), "reaction": "neutral"}), "mob_neutral")
        self.assertEqual(category({**ogre(), "reaction": "friendly"}), "npc")
        self.assertEqual(category(ogre(alive=False)), "corpse")
        self.assertEqual(category(herb()), "herb")
        self.assertEqual(category({**herb(), "gather_skill": "mining", "name": "Copper Vein"}), "ore")
        self.assertEqual(category({**herb(), "quest_objective": True}), "quest", "the sparkle first")
        self.assertEqual(category({"kind": "object", "go_type": 3, "can": ["use"], "name": "Barrel of Milk"}), "chest")
        self.assertEqual(category({"kind": "object", "go_type": 19, "can": [], "name": "Mailbox"}), "object")
        self.assertEqual(category({"kind": "npc", "name": "Innkeeper"}), "npc")
        self.assertIsNone(category({"kind": "player", "name": "Owentank"}))

    def test_entry_from_the_id(self):
        self.assertEqual(entry_of(OGRE), 1178)
        self.assertEqual(entry_of("17379390981842692860"), 1181)      # Mo'grosh Shaman
        self.assertEqual(entry_of("17379390999536637671"), 2236)      # Raging Reef Crawler
        self.assertEqual(entry_of(HERB), 1621)                         # Briarthorn
        self.assertIsNone(entry_of("2136"))                            # a player
        self.assertIsNone(entry_of("abc"))
        self.assertIsNone(entry_of(None))


class Cache(unittest.TestCase):
    def test_merged_by_id_nearest_viewer_describes_it(self):
        s = Sightings()
        s.add_round(100.0, [("Owentank", look([ogre(hp=80, dist=10.0)])), ("Owenheal", look([ogre(hp=70, dist=40.0)]))],
                    {"Owentank": {"map": 0, "zone": "Loch Modan"}})
        (v,) = s.query()["items"]
        self.assertEqual((v["viewer"], v["state"]["hp_pct"], v["distance"]), ("Owentank", 80, 10.0))
        self.assertEqual(v["seen_by"], {"Owentank": 10.0, "Owenheal": 40.0})
        self.assertEqual((v["map"], v["zone"], v["entry"], v["category"], v["label"]), (0, "Loch Modan", 1178,
                                                                                       "mob_hostile", "敌对怪"))

    def test_first_seen_kept_state_follows_the_last_sighting(self):
        s = Sightings()
        s.add_round(100.0, [("Owentank", look([ogre(hp=100)]))])
        s.add_round(105.0, [("Owenblade", look([ogre(hp=30, target={"id": "2136", "name": "Owentank"})]))])
        s.add_round(110.0, [("Owenblade", look([ogre(alive=False, hp=0, can=["loot"], loot_owner="Owenblade")]))])
        (v,) = s.query(now=112.0)["items"]
        self.assertEqual((v["first_seen"], v["last_seen"], v["rounds"], v["age_s"]), (100.0, 110.0, 3, 2.0))
        self.assertEqual((v["category"], v["state"]["loot_owner"]), ("corpse", "Owenblade"), "the same id, dead now")
        self.assertEqual(v["seen_by"], {"Owenblade": 10.0}, "who saw it in its last round")

    def test_ten_minutes_then_gone(self):
        s = Sightings()
        s.add_round(100.0, [("Owentank", look([ogre()]))])
        s.add_round(700.0, [("Owentank", look([herb()]))])
        self.assertEqual(len(s.items), 2, "600 s unseen: still kept")
        s.add_round(700.5, [("Owentank", look([herb()]))])
        self.assertEqual([v["state"]["name"] for v in s.query()["items"]], ["Briarthorn"])

    def test_capped(self):
        s = Sightings(max_entries=3)
        for k in range(5):
            s.add_round(100.0 + k, [("Owentank", look([ogre(eid=str(17379390981792429900 + k))]))])
        self.assertEqual(len(s.items), 3)
        self.assertEqual(min(v["last_seen"] for v in s.items.values()), 102.0, "the longest unseen went first")

    def test_bad_replies_and_players_are_skipped(self):
        s = Sightings()
        n = s.add_round(100.0, [("Owentank", {"_error": "timeout"}), ("Owenheal", look([ogre()], level=0)),
                                ("Owenlight", None), ("Owenfrost", look([{"id": "2136", "kind": "player", "name": "Owentank"}]))])
        self.assertEqual((n, len(s.items)), (0, 0))

    def test_query_filters_and_order(self):
        s = Sightings()
        s.add_round(100.0, [("Owentank", look([ogre()]))])
        s.add_round(101.0, [("Owentank", look([herb()]))])
        s.add_round(102.0, [("Owentank", look([ogre(eid=OGRE2, alive=False)]))])
        s.add_round(103.0, [("Owentank", look([ogre()]))])        # the first ogre again: newest by last seen
        self.assertEqual([v["id"] for v in s.query()["items"]], [OGRE, OGRE2, HERB])
        self.assertEqual([v["id"] for v in s.query(sort="first")["items"]], [OGRE2, HERB, OGRE])
        self.assertEqual([v["id"] for v in s.query(name="OGRE")["items"]], [OGRE, OGRE2], "a fragment, any case")
        self.assertEqual([v["id"] for v in s.query(exact="Briarthorn")["items"]], [HERB])
        self.assertEqual([v["id"] for v in s.query(cat="corpse")["items"]], [OGRE2])
        self.assertEqual([v["id"] for v in s.query(name="ogre", alive=True)["items"]], [OGRE])
        self.assertEqual([v["id"] for v in s.query(name="ogre", alive=False)["items"]], [OGRE2])
        r = s.query(limit=1)
        self.assertEqual((r["total"], r["count"]), (3, 1))
        near = s.query(exact="Briarthorn", near=[-4921.13, -3876.59, 0])["items"][0]
        self.assertEqual(near["near_yd"], 10.0)

    def test_names_and_categories_for_the_drop_downs(self):
        s = Sightings()
        s.add_round(100.0, [("Owentank", look([ogre(), ogre(eid=OGRE2, alive=False), herb()]))])
        names = {n["name"]: (n["count"], n["alive"], n["by_category"]) for n in s.names()}
        self.assertEqual(names, {"Mo'grosh Ogre": (2, 1, {"mob_hostile": 1, "corpse": 1}), "Briarthorn": (1, 1, {"herb": 1})},
                         "one entry per name, alive and dead counted apart")
        self.assertEqual([n["name"] for n in s.names(cat="herb")], ["Briarthorn"])
        self.assertEqual(s.names(cat="corpse")[0]["by_category"], {"corpse": 1})
        cats = {c["category"]: c["count"] for c in s.categories()}
        self.assertEqual((cats["mob_hostile"], cats["corpse"], cats["herb"], cats["ore"]), (1, 1, 1, 0),
                         "every category listed")


class Views(unittest.TestCase):
    """2026-12-05, the orca supervisor's sub-agents: a full item is ~530 characters, limit=10 ~6000 in Duskwood."""

    def setUp(self):
        self.s = Sightings()
        self.s.add_round(100.0, [("Owentank", look([ogre(hp=40), herb()]))])
        self.s.add_round(101.0, [("Owentank", look([ogre(eid=OGRE2, alive=False)]))])

    def test_compact_keeps_what_an_agent_needs(self):
        full = self.s.query()["items"]
        small = self.s.query(view="compact")["items"]
        self.assertEqual(small[0], {"id": OGRE2, "name": "Mo'grosh Ogre", "entry": 1178, "category": "corpse",
                                    "pos": [-4979.0, -3914.4, 306.1], "level": 19, "alive": False, "hp_pct": 100,
                                    "age_s": 0.0, "source": "cache"})
        self.assertLess(len(json.dumps(small)) * 2, len(json.dumps(full)), "half the size or less")
        self.assertEqual(self.s.query(view="compact", fields=["name", "hp_pct"], exact="Briarthorn")["items"],
                         [{"name": "Briarthorn"}], "fields: only those (empty ones left out)")

    def test_summary_one_line_per_name_nearest_first(self):
        r = self.s.query(view="summary", near=[-4921.13, -3876.59, 0])
        self.assertEqual([(g["name"], g["count"], g["alive"], g["entry"], g["pick"]["near_yd"]) for g in r["items"]],
                         [("Briarthorn", 1, 1, 1621, 10.0), ("Mo'grosh Ogre", 2, 1, 1178, 69.1)])
        self.assertEqual((r["total"], r["count"]), (3, 2))
        r = self.s.query(view="summary")
        self.assertEqual([g["name"] for g in r["items"]], ["Mo'grosh Ogre", "Briarthorn"], "no near: newest first")
        self.assertEqual(r["items"][0]["pick"]["id"], OGRE2, "the newest one of the name")

    def test_by_template_entry_and_by_role(self):
        self.assertEqual(sorted(v["id"] for v in self.s.query(entries={1178})["items"]), sorted([OGRE, OGRE2]))
        self.assertEqual(len(self.s.query(entries={1178, 1621})["items"]), 3)
        self.assertEqual(self.s.query(entries={9999})["items"], [])
        self.s.add_round(102.0, [("Owenheal", look([sven()]))])
        self.assertEqual([v["state"]["name"] for v in self.s.query(role="questgiver")["items"]], ["Sven Yorgen"])

    def test_the_old_answer_is_unchanged_but_for_two_added_fields(self):
        (v,) = self.s.query(exact="Briarthorn")["items"]
        self.assertEqual(set(v) - {"source", "marker_hint"},
                         {"id", "entry", "first_seen", "rounds", "last_seen", "seen_by", "category", "pos", "distance",
                          "viewer", "map", "zone", "state", "age_s", "first_age_s", "label"})


class MarkerHint(unittest.TestCase):
    """User 2026-12-05 (through the supervisor): whether a quest can be handed in is not the cache's call; it keeps
    the marker each member saw, with the time, as a hint."""

    def test_each_members_marker_with_its_time(self):
        s = Sightings()
        s.add_round(100.0, [("Owenheal", look([sven(status="completable", dist=10.0)])),
                            ("Owenblade", look([sven(status="available", dist=30.0)]))])
        (v,) = s.query()["items"]
        self.assertEqual(v["marker_hint"], {"Owenheal": {"marker": "completable", "seen_t": 100.0},
                                            "Owenblade": {"marker": "available", "seen_t": 100.0}},
                         "the farther viewer's marker is kept too")
        (c,) = s.query(view="compact")["items"]
        self.assertNotIn("quest_status", c, "compact leaves the merged marker out")
        self.assertEqual(c["marker_hint"]["Owenblade"]["marker"], "available")
        self.assertNotIn("quest_status", s.query(view="summary")["items"][0]["pick"])
        self.assertEqual(v["state"]["quest_status"], "completable", "the old field stays for the page")


class QuestMarkers(unittest.TestCase):
    """Supervisor 2026-12-08 ("把每个 questgiver 对每个成员的 quest_status 记进视野缓存，带时间戳"): every member's own
    marker, in the cache and in the atlas, replaced when it changes, seen_t kept for its age."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.a = Atlas(self.tmp / "atlas.json")
        self.s = Sightings(atlas=self.a)
        self.places = {n: {"map": 0, "zone": "Duskwood"} for n in ("Owenheal", "Owenblade")}

    def test_a_members_marker_is_replaced_when_it_changes(self):
        self.s.add_round(100.0, [("Owenheal", look([sven(dist=10.0)])), ("Owenblade", look([sven(dist=30.0)]))],
                         self.places)
        self.assertTrue(self.a.save())
        self.s.add_round(160.0, [("Owenheal", look([sven(status="accepted", dist=10.0)]))], self.places)
        want = {"Owenheal": {"marker": "accepted", "seen_t": 160.0}, "Owenblade": {"marker": "available", "seen_t": 100.0}}
        self.assertEqual(self.s.items[SVEN]["marker_hint"], want, "Owenheal took the quest: its marker is the new one")
        (rec,) = self.a.records()
        self.assertEqual(rec["marker_hint"], want, "the atlas the same")
        self.assertTrue(self.a.dirty, "a changed marker is written to the file")
        (it,) = self.s.quest_givers(now=170.0)["items"]
        self.assertEqual((it["members"], it["markers"]), (["Owenblade"], {"Owenblade": {"marker": "available", "age_s": 70.0},
                                                                          "Owenheal": {"marker": "accepted", "age_s": 10.0}}))
        self.assertEqual(self.s.quest_givers(status=["accepted"], now=170.0)["items"][0]["members"], ["Owenheal"])
        self.s.add_round(200.0, [("Owenblade", look([sven(status="none", dist=30.0)]))], self.places)
        self.assertEqual(self.s.quest_givers(now=200.0)["items"], [], "turned in, nothing more: no longer listed")
        self.assertEqual(self.a.records()[0]["marker_hint"]["Owenblade"], {"marker": "none", "seen_t": 200.0})

    def test_a_farther_viewers_marker_reaches_the_atlas(self):
        """Before 2026-12-08 only the nearest viewer of a round wrote to the atlas: a member that saw the quest
        giver from farther in the same round had no marker there (or an old one)."""
        near = ("Owenheal", look([sven(status="completable", dist=10.0)]))
        far = ("Owenblade", look([sven(status="available", dist=30.0, pos=(-10331.0, 624.0, 27.2))]))
        for order in ([near, far], [far, near]):
            a = Atlas(Path(tempfile.mkdtemp()) / "atlas.json")
            Sightings(atlas=a).add_round(100.0, order, self.places)
            (rec,) = a.records()
            self.assertEqual(rec["marker_hint"], {"Owenheal": {"marker": "completable", "seen_t": 100.0},
                                                  "Owenblade": {"marker": "available", "seen_t": 100.0}},
                             [n for n, _ in order])
            self.assertEqual(rec["rounds"], 1, "one round, counted once")
            if order[0] is near:
                self.assertEqual(rec["pos"], [-10329.0, 623.1, 27.2], "the nearest viewer's position")

    def test_a_quest_giver_counts_without_the_nearest_viewers_quest_status(self):
        """The nearest viewer's sighting carries no quest_status (and no service role): the cache's state has none,
        the atlas would not have kept it; a farther member's marker still makes it a quest giver for that member."""
        self.s.add_round(100.0, [("Owenheal", look([sven(status=None, roles=("gossip",), dist=10.0)])),
                                 ("Owenblade", look([sven(status="available", dist=40.0)]))], self.places)
        self.assertNotIn("quest_status", self.s.items[SVEN]["state"])
        (it,) = self.s.quest_givers(now=100.0)["items"]
        self.assertEqual((it["name"], it["members"], it["source"]), ("Sven Yorgen", ["Owenblade"], "cache"))
        (rec,) = self.a.records()
        self.assertEqual(rec["marker_hint"], {"Owenblade": {"marker": "available", "seen_t": 100.0}})
        self.s.add_round(800.0, [("Owenheal", look([ogre()]))])
        (it,) = self.s.quest_givers(now=800.0)["items"]
        self.assertEqual((it["source"], it["members"]), ("atlas", ["Owenblade"]), "and from the atlas later")


def uid(entry, n):
    """A unit id with this template entry (0xF130 << 48 | entry << 24 | spawn number)."""
    return str((0xF130 << 48) | (entry << 24) | n)


PHIN, TERENTHIS, REDPATH_OLD, REDPATH, DIBBS = uid(2711, 1), uid(3693, 2), uid(2263, 3), uid(2263, 4), uid(2277, 5)


def npc(eid, name, pos, status, dist=20.0):
    return sven(eid=eid, name=name, pos=pos, status=status, dist=dist)


def southshore():
    """A cache and atlas as the party leaves them: -> Sightings (with its atlas). Terenthis (Darkshore) seen long
    ago, in the atlas only; Marshal Redpath seen long ago under another id (before a server restart) and now; Phin
    Odelic now, available for Owenheal and accepted for Owentank; Loremaster Dibbs now, none."""
    a = Atlas(Path(tempfile.mkdtemp()) / "atlas.json")
    s = Sightings(atlas=a)
    hb, ds = {"map": 0, "zone": "Hillsbrad Foothills"}, {"map": 1, "zone": "Darkshore"}
    s.add_round(100.0, [("Owenfrost", look([npc(TERENTHIS, "Terenthis", (6341.4, 557.7, 20.0), "available")])),
                        ("Owenblade", look([npc(REDPATH_OLD, "Marshal Redpath", (-853.0, -516.4, 7.0), "available")]))],
                {"Owenfrost": ds, "Owenblade": hb})
    s.add_round(1000.0, [("Owenheal", look([npc(PHIN, "Phin Odelic", (-859.6, -544.5, 7.0), "available", 10.0),
                                            npc(REDPATH, "Marshal Redpath", (-853.5, -517.0, 7.0), "none", 15.0),
                                            npc(DIBBS, "Loremaster Dibbs", (-817.9, -551.6, 7.0), "none")])),
                         ("Owentank", look([npc(PHIN, "Phin Odelic", (-859.6, -544.5, 7.0), "accepted", 30.0)]))],
                {"Owenheal": hb, "Owentank": hb})
    # the atlas record of Redpath still carries the old id (as when the new spawn's sighting is not noted there)
    (key,) = [k for k, r in a.items.items() if r["name"] == "Marshal Redpath"]
    a.items[key]["id"] = REDPATH_OLD
    a.items[key]["marker_hint"]["Owenheal"] = {"marker": "available", "seen_t": 101.0}   # older than its "none"
    return s


class QuestGivers(unittest.TestCase):
    """GET /api/quests/givers (Sightings.quest_givers): the cache and the atlas together, one item per NPC, only those
    whose marker for at least one member is asked for."""

    def setUp(self):
        self.s = southshore()

    def names(self, **kw):
        return [it["name"] for it in self.s.quest_givers(now=1000.0, **kw)["items"]]

    def test_available_by_default_one_item_per_npc(self):
        r = self.s.quest_givers(now=1000.0)
        self.assertEqual((r["status"], r["total"], r["count"]), (["available"], 3, 3))
        self.assertEqual([it["name"] for it in r["items"]], ["Marshal Redpath", "Phin Odelic", "Terenthis"],
                         "newest first (then by name); Dibbs ('none' for everyone) is left out, Phin once though "
                         "it is in the cache and the atlas")
        red, phin, ter = r["items"]
        self.assertEqual(phin, {"name": "Phin Odelic", "entry": 2711, "id": PHIN, "pos": [-859.6, -544.5, 7.0], "map": 0,
                                "zone": "Hillsbrad Foothills", "roles": ["questgiver"], "source": "cache", "age_s": 0.0,
                                "members": ["Owenheal"],
                                "markers": {"Owenheal": {"marker": "available", "age_s": 0.0},
                                            "Owentank": {"marker": "accepted", "age_s": 0.0}}})
        self.assertEqual((ter["source"], ter["age_s"], ter["members"], ter["map"], ter["zone"]),
                         ("atlas", 900.0, ["Owenfrost"], 1, "Darkshore"), "gone from the cache, kept in the atlas")

    def test_the_cache_and_the_atlas_record_of_one_npc_are_merged(self):
        (red,) = [it for it in self.s.quest_givers(now=1000.0)["items"] if it["name"] == "Marshal Redpath"]
        self.assertEqual((red["id"], red["source"], red["pos"]), (REDPATH, "cache", [-853.5, -517.0, 7.0]),
                         "the cache's fields (its new id), though the atlas record has the old one")
        self.assertEqual(red["markers"], {"Owenblade": {"marker": "available", "age_s": 900.0},
                                          "Owenheal": {"marker": "none", "age_s": 0.0}},
                         "Owenblade's marker from the atlas; Owenheal's the newer of the two")
        self.assertEqual(red["members"], ["Owenblade"])
        self.assertEqual(self.s.query(name="redpath", atlas="also")["total"], 2, "query(atlas=also) matches by id only")

    def test_status_and_member(self):
        self.assertEqual([(it["name"], it["members"]) for it in self.s.quest_givers(status=["accepted"],
                                                                                    now=1000.0)["items"]],
                         [("Phin Odelic", ["Owentank"])])
        (phin,) = [it for it in self.s.quest_givers(status=["available", "accepted"], now=1000.0)["items"]
                   if it["name"] == "Phin Odelic"]
        self.assertEqual(phin["members"], ["Owenheal", "Owentank"])
        self.assertEqual(self.names(status=["none"]), ["Loremaster Dibbs", "Marshal Redpath"])
        r = self.s.quest_givers(member="Owenheal", now=1000.0)
        self.assertEqual([(it["name"], it["members"], list(it["markers"])) for it in r["items"]],
                         [("Phin Odelic", ["Owenheal"], ["Owenheal"])], "only Owenheal's marker counts (Redpath: none)")
        self.assertEqual(self.names(member="Owentank"), [])

    def test_zone_and_map(self):
        self.assertEqual(self.names(zone="HILLSBRAD FOOTHILLS"), ["Marshal Redpath", "Phin Odelic"], "any case")
        self.assertEqual(self.names(zone="Hillsbrad"), [], "the whole name")
        self.assertEqual(self.names(map_id=1), ["Terenthis"])
        self.assertEqual(self.names(map_id=0), ["Marshal Redpath", "Phin Odelic"])

    def test_near_and_radius(self):
        r = self.s.quest_givers(near=[-850.0, -540.0], now=1000.0)
        self.assertEqual([(it["name"], it["near_yd"]) for it in r["items"]],
                         [("Phin Odelic", 10.6), ("Marshal Redpath", 23.3), ("Terenthis", 7274.7)],
                         "nearest first, 2-D (Redpath from the cache's position; the atlas's would be 23.8)")
        self.assertEqual(self.names(near=[-850.0, -540.0, 500.0], radius_yd=20), ["Phin Odelic"], "z does not count")
        self.assertEqual(self.names(near=[-850.0, -540.0], radius_yd=30, map_id=0), ["Phin Odelic", "Marshal Redpath"])

    def test_max_age_and_limit(self):
        r = self.s.quest_givers(max_age_s=600, now=1000.0)
        self.assertEqual([it["name"] for it in r["items"]], ["Phin Odelic"],
                         "Terenthis's and Redpath's available markers are 900 s old")
        self.assertEqual(self.s.quest_givers(max_age_s=900, now=1000.0)["total"], 3)
        r = self.s.quest_givers(limit=1, now=1000.0)
        self.assertEqual((r["total"], r["count"], len(r["items"])), (3, 1, 1))
        (key,) = [k for k, r in self.s.atlas.items.items() if r["name"] == "Terenthis"]
        self.s.atlas.items[key]["marker_hint"]["Owenlight"] = {"marker": "available"}    # no time: age unknown
        ter = [it for it in self.s.quest_givers(now=1000.0)["items"] if it["name"] == "Terenthis"]
        self.assertEqual((ter[0]["members"], ter[0]["markers"]["Owenlight"]), (["Owenfrost", "Owenlight"],
                                                                              {"marker": "available", "age_s": None}))
        ter = [it for it in self.s.quest_givers(max_age_s=10 ** 6, now=1000.0)["items"] if it["name"] == "Terenthis"]
        self.assertEqual(ter[0]["members"], ["Owenfrost"], "with max_age_s a marker of unknown age does not count")

    def test_the_cache_alone(self):
        s = Sightings()
        s.add_round(100.0, [("Owenheal", look([sven()]))])
        (it,) = s.quest_givers()["items"]
        self.assertEqual((it["name"], it["source"], it["members"]), ("Sven Yorgen", "cache", ["Owenheal"]))

    def test_a_walking_npc_is_one_item_with_its_newest_markers(self):
        """Review 2026-12-08 (item 1): an NPC that walks more than 30 yd between two sightings gets an atlas record
        at each place, one id; the old record's 'available' must not stay listed after the member took the quest,
        and a member that saw it only at the old place keeps its marker (follow-up item 2)."""
        a = Atlas(Path(tempfile.mkdtemp()) / "atlas.json")
        s = Sightings(atlas=a)
        hb = {n: {"map": 0, "zone": "Hillsbrad Foothills"} for n in ("Owenheal", "Owenblade")}
        lad = uid(2289, 9)
        s.add_round(100.0, [("Owenheal", look([npc(lad, "Watcher Ladimore", (-10000.0, 0.0, 0.0), "available")])),
                            ("Owenblade", look([npc(lad, "Watcher Ladimore", (-10000.0, 0.0, 0.0), "available", 40.0)]))],
                    hb)
        s.add_round(800.0, [("Owenheal", look([ogre()]))])            # out of the cache (and its markers with it)
        s.add_round(1000.0, [("Owenheal", look([npc(lad, "Watcher Ladimore", (-10100.0, 0.0, 0.0), "available")]))], hb)
        s.add_round(1010.0, [("Owenheal", look([npc(lad, "Watcher Ladimore", (-10100.0, 0.0, 0.0), "accepted")]))], hb)
        self.assertEqual(len(a.items), 2, "the atlas keeps a record at each place (left as it is)")
        want = {"Owenblade": {"marker": "available", "age_s": 910.0}, "Owenheal": {"marker": "accepted", "age_s": 0.0}}
        (it,) = s.quest_givers(now=1010.0)["items"]
        self.assertEqual((it["source"], it["pos"], it["members"], it["markers"]),
                         ("cache", [-10100.0, 0.0, 0.0], ["Owenblade"], want),
                         "one item: Owenheal took its quest (no longer available), Owenblade's marker from the old place")
        s.add_round(1700.0, [("Owenheal", look([ogre()]))])           # gone from the 10-minute cache
        (it,) = s.quest_givers(status=["available", "accepted"], now=1700.0)["items"]
        self.assertEqual((it["source"], it["id"], it["pos"], it["age_s"], it["members"]),
                         ("atlas", lad, [-10100.0, 0.0, 0.0], 690.0, ["Owenblade", "Owenheal"]),
                         "the atlas alone: one item, the newest record's place, each member's newest marker")
        self.assertEqual(it["markers"]["Owenheal"], {"marker": "accepted", "age_s": 690.0})
        self.assertEqual(s.quest_givers(member="Owenheal", now=1700.0)["items"], [])

    def test_one_atlas_record_joins_one_cache_entry_only(self):
        """Two NPCs of one kind 10 yd apart are one atlas record (its rule: within 30 yd), with the last noted id;
        the other cache entry, by the position rule, must not take that record's markers too (follow-up item 2)."""
        a = Atlas(Path(tempfile.mkdtemp()) / "atlas.json")
        s = Sightings(atlas=a)
        hb = {n: {"map": 0, "zone": "Elwynn Forest"} for n in ("Owenheal", "Owenblade")}
        x, y = uid(1650, 30), uid(1650, 31)
        s.add_round(100.0, [("Owenheal", look([npc(x, "Terry Palin", (-9460.0, 30.0, 56.0), "available")]))], hb)
        s.add_round(101.0, [("Owenblade", look([npc(y, "Terry Palin", (-9450.0, 30.0, 56.0), "accepted")]))], hb)
        (rec,) = a.records()
        self.assertEqual((rec["id"], sorted(rec["marker_hint"])), (y, ["Owenblade", "Owenheal"]))
        items = {it["id"]: it for it in s.quest_givers(status=["available", "accepted"], now=101.0)["items"]}
        self.assertEqual(sorted(items), sorted([x, y]), "two NPCs, two items")
        self.assertEqual(items[x]["markers"], {"Owenheal": {"marker": "available", "age_s": 1.0}},
                         "the record went to the entry of its id (y) only, not by position to x as well")
        self.assertEqual(items[y]["markers"]["Owenblade"], {"marker": "accepted", "age_s": 0.0})

    def test_two_npcs_of_one_kind_60_yd_apart_are_two(self):
        """The position rule (for an NPC whose id changed) only joins within atlas.SAME_YD (30 yd)."""
        a = Atlas(Path(tempfile.mkdtemp()) / "atlas.json")
        s = Sightings(atlas=a)
        hb = {n: {"map": 0, "zone": "Hillsbrad Foothills"} for n in ("Owenheal", "Owenblade")}
        far, here = uid(2263, 20), uid(2263, 21)
        s.add_round(100.0, [("Owenblade", look([npc(far, "Marshal Redpath", (-913.0, -516.4, 7.0), "available")]))], hb)
        s.add_round(1000.0, [("Owenheal", look([npc(here, "Marshal Redpath", (-853.0, -516.4, 7.0), "available")]))], hb)
        (key,) = [k for k, r in a.items.items() if r["id"] == here]
        del a.items[key]                    # as if this one had not reached the atlas: only the position rule is left
        r = s.quest_givers(now=1000.0)
        self.assertEqual(sorted((it["source"], it["members"][0]) for it in r["items"]),
                         [("atlas", "Owenblade"), ("cache", "Owenheal")], "60 yd apart: two NPCs, two items")

    def test_the_same_id_is_the_same_npc_at_any_distance(self):
        (key,) = [k for k, r in self.s.atlas.items.items() if r["id"] == PHIN]
        self.s.atlas.items[key]["pos"] = [-959.6, -544.5, 7.0]     # 100 yd from the cache's Phin
        self.assertEqual([it["name"] for it in self.s.quest_givers(now=1000.0)["items"]].count("Phin Odelic"), 1)

    def test_a_newer_marker_in_the_atlas_wins(self):
        (key,) = [k for k, r in self.s.atlas.items.items() if r["id"] == PHIN]
        self.s.atlas.items[key]["marker_hint"]["Owenheal"] = {"marker": "accepted", "seen_t": 1005.0}
        self.assertNotIn("Phin Odelic", [it["name"] for it in self.s.quest_givers(now=1006.0)["items"]],
                         "the cache's 'available' (1000) is older than the atlas's 'accepted' (1005)")
        (phin,) = self.s.quest_givers(status=["accepted"], member="Owenheal", now=1006.0)["items"]
        self.assertEqual((phin["source"], phin["markers"]), ("cache", {"Owenheal": {"marker": "accepted", "age_s": 1.0}}))


class QuestGiversHttp(unittest.TestCase):
    """GET /api/quests/givers: every parameter, and 400 {"error"} for a bad one."""

    def setUp(self):
        self.s = southshore()
        self.srv = sightings_http.start(self.s, 0, where=lambda m: [-850.0, -540.0, 7.0] if m == "Owenheal" else None,
                                        map_of=lambda m: 0 if m == "Owenheal" else None,
                                        members=["Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"])
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}/api/quests/givers"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def get(self, query=""):
        with urllib.request.urlopen(self.base + query, timeout=5) as r:
            return json.loads(r.read().decode("utf-8"))

    def names(self, query=""):
        return [it["name"] for it in self.get(query)["items"]]

    def test_parameters(self):
        r = self.get()
        self.assertEqual((r["status"], r["total"]), (["available"], 3))
        self.assertEqual(sorted(self.names()), ["Marshal Redpath", "Phin Odelic", "Terenthis"])
        r = self.get("?status=accepted,available&member=owenheal")
        self.assertEqual([(it["name"], it["members"], list(it["markers"])) for it in r["items"]],
                         [("Phin Odelic", ["Owenheal"], ["Owenheal"])], "member in any case")
        self.assertEqual(r["status"], ["accepted", "available"])
        self.assertEqual(self.names("?status=completable"), [])
        self.assertEqual(self.names("?zone=HILLSBRAD%20FOOTHILLS"), ["Marshal Redpath", "Phin Odelic"])
        self.assertEqual(self.names("?zone=Hillsbrad+Foothills&status=none"), ["Loremaster Dibbs", "Marshal Redpath"])
        self.assertEqual(self.names("?map=1"), ["Terenthis"])
        r = self.get("?near=-850,-540,7&radius_yd=20")
        self.assertEqual([(it["name"], it["near_yd"]) for it in r["items"]], [("Phin Odelic", 10.6)])
        self.assertEqual(self.names("?near=-850,-540"), ["Phin Odelic", "Marshal Redpath", "Terenthis"])
        self.assertEqual(self.names("?near=Owenheal"), ["Phin Odelic", "Marshal Redpath"], "a member: on its map")
        self.assertEqual(self.names("?near=owenheal&map=1"), ["Terenthis"], "map= says another")
        self.assertEqual(self.names("?max_age_s=600"), ["Phin Odelic"])
        r = self.get("?limit=1")
        self.assertEqual((r["total"], r["count"]), (3, 1))
        self.assertEqual(self.get("?status=")["status"], ["available"], "empty: the default")
        self.assertEqual(self.get("?status=Available,COMPLETABLE")["status"], ["available", "completable"], "any case")

    def test_bad_parameters_answer_400(self):
        for bad in ("?status=yellow", "?status=available,done", "?status=,", "?member=Nobody", "?map=zero",
                    "?near=1,2,3,4", "?near=a,b", "?near=1,nan", "?near=Nobody", "?near=Owenblade", "?radius_yd=20",
                    "?near=1,2&radius_yd=-1", "?near=1,2&radius_yd=x", "?max_age_s=abc", "?max_age_s=-5",
                    "?max_age_s=inf", "?limit=ten"):
            with self.assertRaises(urllib.error.HTTPError, msg=bad) as e:
                self.get(bad)
            self.assertEqual(e.exception.code, 400, bad)
            self.assertIn("error", json.loads(e.exception.read().decode("utf-8")), bad)

    def test_the_old_answers_are_unchanged(self):
        with urllib.request.urlopen(self.base.replace("/api/quests/givers", "/api/sightings?name=phin"), timeout=5) as r:
            (v,) = json.loads(r.read().decode("utf-8"))["items"]
        self.assertEqual(set(v), {"id", "entry", "first_seen", "rounds", "last_seen", "seen_by", "category", "pos",
                                  "distance", "viewer", "map", "zone", "state", "age_s", "first_age_s", "label",
                                  "source", "marker_hint"})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(self.base.replace("givers", "nope"), timeout=5)
        self.assertEqual(e.exception.code, 404)


class AtlasNpcs(unittest.TestCase):
    """The fixed NPCs past the 10 minutes, in memory and in a file (user 2026-12-05: "可以保存到文件，也要在内存中，
    加速查询"). Live case: Sven Yorgen (Duskwood -10329, 623) was gone from the cache and a sub-agent nearly gave up."""

    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "atlas.json"
        self.a = Atlas(self.path)
        self.s = Sightings(atlas=self.a)

    def test_kept_past_ten_minutes_and_marked_as_atlas(self):
        self.s.add_round(100.0, [("Owenfrost", look([sven()]))], {"Owenfrost": {"map": 0, "zone": "Duskwood"}})
        self.s.add_round(800.0, [("Owenfrost", look([ogre()]))])
        self.assertEqual([v["state"]["name"] for v in self.s.query()["items"]], ["Mo'grosh Ogre"],
                         "without atlas=: the 10-minute cache only, as before")
        r = self.s.query(name="sven", atlas="also", view="compact")
        self.assertEqual(r["items"], [{"id": SVEN, "name": "Sven Yorgen", "entry": 311, "category": "npc",
                                       "pos": [-10329.0, 623.1, 27.2], "zone": "Duskwood", "level": 20, "alive": True,
                                       "roles": ["questgiver"], "age_s": 700.0, "source": "atlas",
                                       "marker_hint": {"Owenfrost": {"marker": "available", "seen_t": 100.0}}}])

    def test_saved_and_read_back_after_a_restart(self):
        self.s.add_round(100.0, [("Owenfrost", look([sven()]))], {"Owenfrost": {"map": 0, "zone": "Duskwood"}})
        self.assertTrue(self.a.save())
        self.assertFalse(self.a.save(), "nothing new: not written again")
        s2 = Sightings(atlas=Atlas(self.path))
        (v,) = s2.query(atlas="only", entries={311})["items"]
        self.assertEqual((v["state"]["name"], v["pos"], v["zone"], v["source"]), ("Sven Yorgen", [-10329.0, 623.1, 27.2],
                                                                                 "Duskwood", "atlas"))

    def test_one_record_per_npc_that_walks_about(self):
        self.s.add_round(100.0, [("Owenfrost", look([sven()]))])
        self.a.save()
        self.s.add_round(101.0, [("Owenfrost", look([sven(pos=(-10331.0, 624.0, 27.2))]))])
        self.assertFalse(self.a.dirty, "2 yd: not worth a write")
        self.s.add_round(102.0, [("Owenfrost", look([sven(pos=(-10320.0, 630.0, 27.2))]))])
        self.assertTrue(self.a.dirty, "11 yd from the saved spot: written again")
        self.assertEqual(len(self.a.items), 1)
        self.s.add_round(103.0, [("Owenfrost", look([sven(pos=(-10200.0, 623.1, 27.2))]))])
        self.assertEqual(len(self.a.items), 2, "the same entry 130 yd away: another spawn")
        self.s.add_round(104.0, [("Owenfrost", look([sven(eid=LARS, name="Lars", pos=(-10313.9, 626.0, 26.8))]))])
        self.assertEqual(len(self.a.items), 3, "another entry next to it: another NPC")

    def test_only_fixed_npcs(self):
        guard = sven(eid="17379390967240462400", name="Night Watch Guard", status=None, roles=("gossip",))
        self.s.add_round(100.0, [("Owenfrost", look([ogre(), herb(), guard]))])
        self.assertEqual(self.a.items, {}, "a hostile mob, a herb and a gossip-only guard are not kept")

    def test_no_double_while_it_is_in_the_cache(self):
        self.s.add_round(100.0, [("Owenfrost", look([sven()]))])
        self.assertEqual([v["source"] for v in self.s.query(atlas="also")["items"]], ["cache"])
        self.assertEqual([v["source"] for v in self.s.query(atlas="only")["items"]], ["atlas"])

    def test_a_bad_file_is_kept_aside(self):
        self.path.write_text("{not json", encoding="utf-8")
        a = Atlas(self.path)
        self.assertEqual(a.items, {})
        self.assertIn("JSONDecodeError", a.load_error)
        self.assertEqual(len(list(self.path.parent.glob("atlas.json.bak-*"))), 1)

    def test_the_writer_thread_writes_and_close_flushes(self):
        self.a.start(every_s=0.05)
        self.s.add_round(100.0, [("Owenfrost", look([sven()]))])
        for _ in range(40):
            if self.path.exists():
                break
            time.sleep(0.05)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["npcs"][0]["name"], "Sven Yorgen")
        self.s.add_round(101.0, [("Owenfrost", look([sven(eid=LARS, name="Lars", pos=(-10313.9, 626.0, 26.8))]))])
        self.a.close()
        self.assertEqual(len(json.loads(self.path.read_text(encoding="utf-8"))["npcs"]), 2)


class MapCoord(unittest.TestCase):
    """Map percent <-> world (zone_bounds.csv from the 1.12.1 client). Checked points: flight masters whose map
    percent was checked in the game (coords README)."""

    def setUp(self):
        self.z = Zones()

    def near(self, got, x, y, yd=15.0):
        self.assertLess(((got["x"] - x) ** 2 + (got["y"] - y) ** 2) ** 0.5, yd, got)

    def test_percent_to_world(self):
        self.near(self.z.to_world("Westfall", 56.6, 52.7), -10628.89, 1036.68)       # Thor, Sentinel Hill
        self.near(self.z.to_world("darkshore", 36.4, 45.6), 6341.38, 557.68)         # Auberdine
        self.near(self.z.to_world("The Barrens", 51.5, 30.4), -441.8, -2596.08)      # Crossroads
        self.assertEqual(self.z.to_world("40", 56.6, 52.7)["zone"], "Westfall", "by area id")

    def test_world_to_percent(self):
        zs = self.z.to_pct(0, -10628.89, 1036.68)
        self.assertEqual((zs[0]["zone"], zs[0]["x_pct"], zs[0]["y_pct"]), ("Westfall", 56.6, 52.7))
        self.assertEqual(self.z.to_pct(0, 99999.0, 0.0), [])

    def test_the_members_status_zone_first_where_rectangles_overlap(self):
        """Live 2026-12-06: Owenheal in Tranquil Gardens (status zone Duskwood) came out as Deadwind Pass 19.3, 65.6,
        the smaller rectangle; the game's map said Duskwood ~79.6, 69.1."""
        zs = self.z.to_pct(0, -10960.4, -1315.49)
        self.assertEqual(zs[0]["zone"], "Deadwind Pass", "no zone named: smallest first, as before")
        self.assertIn("Duskwood", [z["zone"] for z in zs])
        d = self.z.to_pct(0, -10960.4, -1315.49, prefer="duskwood")[0]
        self.assertEqual((d["zone"], round(d["x_pct"]), round(d["y_pct"])), ("Duskwood", 80, 69))
        self.assertEqual(self.z.to_pct(0, -10960.4, -1315.49, prefer="Westfall")[0]["zone"], "Deadwind Pass",
                         "a zone the point is not in changes nothing")

    def test_bad_zones(self):
        with self.assertRaises(ValueError):
            self.z.to_world("Nowhere", 50, 50)
        with self.assertRaises(ValueError):
            self.z.to_world("Mountains", 50, 50)   # Redridge Mountains, Alterac Mountains ...: say which


class Http(unittest.TestCase):
    def setUp(self):
        self.s = Sightings()
        self.s.add_round(100.0, [("Owentank", look([ogre(), herb()]))])
        self.srv = sightings_http.start(self.s, 0, where=lambda m: [-4921.13, -3876.59, 0] if m == "Owenheal" else None)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as r:
            return r.status, r.headers.get("Content-Type"), r.read().decode("utf-8")

    def test_api(self):
        _, ctype, body = self.get("/api/sightings?name=briar&near=Owenheal")
        r = json.loads(body)
        self.assertIn("application/json", ctype)
        self.assertEqual((r["total"], r["items"][0]["state"]["name"], r["items"][0]["near_yd"]), (1, "Briarthorn", 10.0))
        self.assertEqual(json.loads(self.get("/api/sightings?category=mob_hostile")[2])["items"][0]["entry"], 1178)
        self.assertEqual(len(json.loads(self.get("/api/names")[2])["names"]), 2)
        self.assertEqual(len(json.loads(self.get("/api/categories")[2])["categories"]), 9)
        self.assertEqual(json.loads(self.get("/api/health")[2])["entries"], 2)

    def test_page_and_unknown_paths(self):
        _, ctype, body = self.get("/")
        self.assertIn("text/html", ctype)
        self.assertIn("视野缓存", body)
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.get("/nope")
        self.assertEqual(e.exception.code, 404)

    def test_added_parameters_and_endpoints(self):
        """2026-12-05: compact / summary / fields, entry, atlas, mapcoord, mappct; a bad parameter is a 400."""
        s = Sightings(atlas=Atlas(Path(tempfile.mkdtemp()) / "atlas.json"))
        s.add_round(100.0, [("Owenheal", look([ogre(), herb(), sven()]))], {"Owenheal": {"map": 0, "zone": "Duskwood"}})
        s.add_round(800.0, [("Owenheal", look([ogre()]))])
        srv = sightings_http.start(s, 0, where=lambda m: [-10628.89, 1036.68, 34.0] if m == "Owenheal" else None,
                                   map_of=lambda m: 0 if m == "Owenheal" else None)
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        def get(path):
            with urllib.request.urlopen(base + path, timeout=5) as r:
                return json.loads(r.read().decode("utf-8"))
        try:
            r = get("/api/sightings?entry=1178&compact=1")
            self.assertEqual((r["count"], set(r["items"][0])), (1, {"id", "name", "entry", "category", "pos", "level",
                                                                    "alive", "hp_pct", "age_s", "source"}))
            self.assertEqual(get("/api/sightings?name=sven")["count"], 0, "gone from the 10-minute cache")
            r = get("/api/sightings?name=sven&atlas=1&summary=1&near=Owenheal")
            self.assertEqual((r["items"][0]["name"], r["items"][0]["sources"], r["items"][0]["pick"]["source"]),
                             ("Sven Yorgen", {"atlas": 1}, "atlas"))
            self.assertEqual(get("/api/atlas?role=questgiver&fields=name,pos")["items"],
                             [{"name": "Sven Yorgen", "pos": [-10329.0, 623.1, 27.2]}])
            m = get("/api/mapcoord?zone=Westfall&x=56.6&y=52.7")
            self.assertEqual((m["zone"], m["map_id"], round(m["x"]), round(m["y"])), ("Westfall", 0, -10630, 1036))
            self.assertEqual(get("/api/mappct?map=0&x=-10628.89&y=1036.68")["zone"]["zone"], "Westfall")
            p = get("/api/mappct?near=Owenheal")
            self.assertEqual((p["zone"]["zone"], p["zone"]["x_pct"], p["zone"]["y_pct"]), ("Westfall", 56.6, 52.7))
            self.assertEqual(get("/api/health")["atlas"]["entries"], 1)
            for bad in ("/api/sightings?entry=abc", "/api/mapcoord?zone=Nowhere&x=1&y=1", "/api/mapcoord?zone=Westfall",
                        "/api/mappct?near=Owenblade"):
                with self.assertRaises(urllib.error.HTTPError) as e:
                    get(bad)
                self.assertEqual(e.exception.code, 400, bad)
                self.assertIn("error", json.loads(e.exception.read().decode("utf-8")))
        finally:
            srv.shutdown()
            srv.server_close()

    def test_party_state_for_the_agents(self):
        """2026-12-06 (add-only): /api/party answers module 2's travel hold and retreat."""
        srv = sightings_http.start(Sightings(), 0, party=lambda: {"ok": True, "pause_moves": True, "retreat": {"on": True}})
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/api/party", timeout=5) as r:
                self.assertEqual(json.loads(r.read().decode("utf-8"))["pause_moves"], True)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_bag_space_for_the_agents(self):
        """2026-12-07 (user: "只检查包裹是不是快满了"): /api/bags answers each member's last bag read."""
        srv = sightings_http.start(Sightings(), 0, bags=lambda: {"ok": True, "low_free": 4, "members": {
            "Owentank": {"free": 3, "total": 80, "level": "low", "age_s": 12.0}}})
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/api/bags", timeout=5) as r:
                self.assertEqual(json.loads(r.read().decode("utf-8"))["members"]["Owentank"]["level"], "low")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_mappct_near_a_member_takes_its_status_zone(self):
        """2026-12-06: where rectangles overlap, ?near= answers in the member's own status zone (zone_by says which);
        ?zone= names one for a bare map / x / y."""
        srv = sightings_http.start(Sightings(), 0, where=lambda m: [-10960.4, -1315.49, 40.0],
                                   map_of=lambda m: 0, zone_of=lambda m: "Duskwood" if m == "Owenheal" else None)
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        def get(path):
            with urllib.request.urlopen(base + path, timeout=5) as r:
                return json.loads(r.read().decode("utf-8"))
        try:
            p = get("/api/mappct?near=Owenheal")
            self.assertEqual((p["zone"]["zone"], round(p["zone"]["x_pct"]), p["zone_by"]), ("Duskwood", 80, "status zone"))
            self.assertIn("Deadwind Pass", [z["zone"] for z in p["candidates"]])
            p = get("/api/mappct?near=Owenblade")
            self.assertEqual((p["zone"]["zone"], p["zone_by"]), ("Deadwind Pass", "smallest"), "no status zone known")
            p = get("/api/mappct?map=0&x=-10960.4&y=-1315.49&zone=Duskwood")
            self.assertEqual((p["zone"]["zone"], p["zone_by"]), ("Duskwood", "status zone"))
            self.assertIsNone(get("/api/mappct?map=0&x=99999&y=0")["zone_by"])
        finally:
            srv.shutdown()
            srv.server_close()


class InTheCollector(unittest.TestCase):
    """One member a round looks wide (objects, NPCs, corpses) for the cache; the record itself is unchanged."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg = self.tmp / "config.json"
        members = {"Owentank": {"server": "a", "id": "2136"}, "Owenheal": {"server": "b", "id": "2137"}}
        self.cfg.write_text(json.dumps({"poll_s": 1, "status_s": 2, "members": members, "sightings_port": 8999}),
                            encoding="utf-8")
        self.calls = []
        test = self

        class Client:
            def __init__(self, server):
                self.server = server

            def call(self, tool, **args):
                test.calls.append((self.server, tool, args))
                if tool == "look" and args == runner.WIDE_LOOK_ARGS:
                    return look([herb()])
                if tool == "look":
                    return look([ogre()])
                return {"life": {"state": "alive"}, "map": 0, "zone": "Loch Modan"}

            def close(self):
                pass

        self.c = runner.Collector(self.cfg, self.tmp / "snapshot.json", self.tmp / "logs", client_factory=Client,
                                  clock=lambda: 1000.0, sleep=lambda s: None, out=lambda s: None)

    def tearDown(self):
        self.c.close()

    def test_wide_look_in_turn_and_the_cache_fills(self):
        self.c.round()
        self.c.round()
        wide = sorted(s for s, t, a in self.calls if t == "look" and a == runner.WIDE_LOOK_ARGS)
        self.assertEqual(wide, ["a", "b"], "one member a round, in turn")
        names = sorted(v["state"]["name"] for v in self.c.sightings.query()["items"])
        self.assertEqual(names, ["Briarthorn", "Mo'grosh Ogre"])
        self.assertEqual(self.c.sightings.query(exact="Briarthorn")["items"][0]["zone"], "Loch Modan")
        rec = json.loads((self.tmp / "snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual([m["name"] for m in rec["mobs"]], ["Mo'grosh Ogre"], "the record: from the every-round look only")
        self.assertEqual(self.c.last_place["Owenheal"], {"map": 0, "zone": "Loch Modan"}, "for /api/mappct?near=")

    def test_a_cache_error_never_breaks_the_round(self):
        def boom(*a, **k):
            raise RuntimeError("x")
        self.c.sightings.add_round = boom
        rec = self.c.round()
        self.assertEqual(rec["ok"], ["Owentank", "Owenheal"])
        log = (self.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8")
        self.assertIn("sightings_error", log)

    def test_the_party_state_comes_from_the_guard_files(self):
        self.assertFalse(self.c.party_state()["ok"], "no guard file yet")
        guards = self.tmp / "guards"
        guards.mkdir()
        info = {"ts": 1000.0, "time": "t", "main": {"name": "Owentank"}, "travel": {"hold": False},
                "retreat": {"on": True, "why": "threat 6 >= 6.0", "routes": {"Owentank": [[1, 2, 3], [4, 5, 6]]}}}
        (guards / "Owenheal.json").write_text(json.dumps(info), encoding="utf-8")
        p = self.c.party_state()
        self.assertEqual((p["ok"], p["main"], p["pause_moves"], p["retreat"]["routes"]), (True, "Owentank", True,
                                                                                          {"Owentank": 2}))

    def test_the_collector_serves_its_bag_reads(self):
        """Review 2026-12-07: start_sightings_http wires bags_state to /api/bags."""
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        data = json.loads(self.cfg.read_text(encoding="utf-8"))
        data["sightings_port"] = port
        self.cfg.write_text(json.dumps(data), encoding="utf-8")
        c = runner.Collector(self.cfg, self.tmp / "s3.json", self.tmp / "logs3", client_factory=lambda s: None)
        try:
            c.bags["Owentank"] = {"free": 3, "total": 50, "t": c.clock(), "level": "low"}
            self.assertIsNotNone(c.start_sightings_http())
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/bags", timeout=5) as r:
                got = json.loads(r.read().decode("utf-8"))
            self.assertEqual((got["ok"], got["low_free"], got["members"]["Owentank"]["free"],
                              got["members"]["Owenheal"]), (True, 4, 3, None))
        finally:
            c.close()

    def test_the_collector_serves_the_quest_givers(self):
        """2026-12-08: start_sightings_http wires the party's names (member= is checked) and the members' places
        (near=<member>, on its map) to /api/quests/givers."""
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        data = json.loads(self.cfg.read_text(encoding="utf-8"))
        data["sightings_port"] = port
        self.cfg.write_text(json.dumps(data), encoding="utf-8")
        c = runner.Collector(self.cfg, self.tmp / "s4.json", self.tmp / "logs4", client_factory=lambda s: None)
        base = f"http://127.0.0.1:{port}/api/quests/givers"
        try:
            c.sightings.add_round(100.0, [("Owenheal", look([sven()]))], {"Owenheal": {"map": 0, "zone": "Duskwood"}})
            c.last_pos, c.last_place = {"Owenheal": [-10329.0, 633.1, 27.2]}, {"Owenheal": {"map": 0}}
            self.assertIsNotNone(c.start_sightings_http())
            with urllib.request.urlopen(base + "?near=owenheal&member=OWENHEAL", timeout=5) as r:
                (it,) = json.loads(r.read().decode("utf-8"))["items"]
            self.assertEqual((it["name"], it["members"], it["near_yd"]), ("Sven Yorgen", ["Owenheal"], 10.0))
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(base + "?member=Owenlight", timeout=5)
            self.assertEqual(e.exception.code, 400, "not one of this collector's members")
            self.assertIn("Owentank, Owenheal", json.loads(e.exception.read().decode("utf-8"))["error"])
        finally:
            c.close()

    def test_port_0_turns_it_off(self):
        data = json.loads(self.cfg.read_text(encoding="utf-8"))
        data["sightings_port"] = 0
        self.cfg.write_text(json.dumps(data), encoding="utf-8")
        c = runner.Collector(self.cfg, self.tmp / "s2.json", self.tmp / "logs2", client_factory=lambda s: None)
        self.assertEqual((c.sightings_port, c.start_sightings_http(), c.atlas), (0, None, None))
        c.close()

    def test_the_atlas_file_sits_next_to_the_snapshot(self):
        test = self

        class Client:
            def __init__(self, server):
                self.server = server

            def call(self, tool, **args):
                if tool == "look" and args == runner.WIDE_LOOK_ARGS:
                    return look([sven()])
                if tool == "look":
                    return look([ogre()])
                return {"life": {"state": "alive"}, "map": 0, "zone": "Duskwood"}

            def close(self):
                pass
        c = runner.Collector(self.cfg, self.tmp / "d" / "snapshot.json", self.tmp / "logs3", client_factory=Client,
                             clock=lambda: 1000.0, sleep=lambda s: None, out=lambda s: None)
        c.round()
        c.close()
        saved = json.loads((self.tmp / "d" / "atlas.json").read_text(encoding="utf-8"))
        test.assertEqual([(n["name"], n["entry"], n["zone"]) for n in saved["npcs"]], [("Sven Yorgen", 311, "Duskwood")])


class HostHeader(unittest.TestCase):
    """Review-lootplus-p0-20261209 item 10: every path on the sightings port (8771) answers only a request whose Host
    names this server, 127.0.0.1:<port> or localhost:<port> (a page on another name that resolves to 127.0.0.1, DNS
    rebinding, sends its own name: 403), as longmove/http.py does on 8772."""
    PATHS = ("/", "/index.html", "/api/sightings?name=x", "/api/atlas", "/api/mapcoord?zone=Westfall&x=50&y=50",
             "/api/mappct?map=0&x=-10628.9&y=1036.7", "/api/names", "/api/categories", "/api/health", "/api/party",
             "/api/bags", "/api/party_items", "/api/quests/givers", "/no/such/path")

    def setUp(self):
        self.srv = sightings_http.start(Sightings(), 0, party=lambda: {"ok": True, "pause_moves": False},
                                        bags=lambda: {"ok": True, "members": {}},
                                        party_items=lambda: {"ok": True, "members": {"Owentank": {}}})
        self.port = self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def raw(self, path, host):
        """GET path with this Host header (None: none at all) -> (status, body)."""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            c.putrequest("GET", path, skip_host=True, skip_accept_encoding=True)
            if host is not None:
                c.putheader("Host", host)
            c.endheaders()
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    def test_another_host_is_refused_on_every_path(self):
        for path in self.PATHS:
            for host in ("evil.example", f"evil.example:{self.port}", "127.0.0.1", f"127.0.0.1:{self.port + 1}",
                         f"localhost:{self.port}.evil.example", f"[::1]:{self.port}", "", None):
                code, body = self.raw(path, host)
                self.assertEqual((code, json.loads(body)), (403, {"error": "unexpected Host"}), (path, host))

    def test_this_servers_names_are_answered(self):
        for path in self.PATHS:
            for host in (f"127.0.0.1:{self.port}", f"localhost:{self.port}"):
                code, _ = self.raw(path, host)
                self.assertEqual(code, 404 if path == "/no/such/path" else 200, (path, host))

    def test_the_consoles_window_and_longmoves_live_are_answered(self):
        """The console opens http://127.0.0.1:<port>/ (heal-guard-app/main.js sightingsUrl; check.js checks that
        URL) and the page fetches relative paths: Host 127.0.0.1:<port>, as urllib sends it here. longmove's Live
        reads http://127.0.0.1:<sightings_port> with urllib (longmove/live.py API, _get)."""
        base = f"http://127.0.0.1:{self.port}"
        with urllib.request.urlopen(base + "/", timeout=5) as r:
            self.assertEqual((r.status, r.headers.get_content_type()), (200, "text/html"))
        with urllib.request.urlopen(base + "/api/categories", timeout=5) as r:
            self.assertIn("categories", json.loads(r.read().decode("utf-8")))
        from longmove import live
        self.assertEqual(live.API.format(port=self.port), base)
        deps = live.Live.__new__(live.Live)
        deps.api = live.API.format(port=self.port)
        self.assertEqual(deps._get("/api/party"), {"ok": True, "pause_moves": False})
        self.assertEqual(deps._get("/api/sightings", category="corpse", limit=5)["items"], [])
        self.assertEqual(deps._get("/api/party_items")["members"], {"Owentank": {}})


if __name__ == "__main__":
    unittest.main()
