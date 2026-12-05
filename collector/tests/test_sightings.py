"""The sightings cache (collector/sightings.py) and its page / API (collector/sightings_http.py): user 2026-12-05
"直接放在内存中，不放json，不放Redis，但是，要做一个展示界面，能查看，那时间先后倒序查看，要把物品种类聚合成下拉". Run from the
project root: python -m unittest discover -s collector/tests -t ."""
import json
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from collector import runner, sightings_http
from collector.sightings import Sightings, category, entry_of

OGRE, OGRE2, HERB = "17379390981792429956", "17379390981792429943", "17370383789963900221"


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

    def test_a_cache_error_never_breaks_the_round(self):
        def boom(*a, **k):
            raise RuntimeError("x")
        self.c.sightings.add_round = boom
        rec = self.c.round()
        self.assertEqual(rec["ok"], ["Owentank", "Owenheal"])
        log = (self.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8")
        self.assertIn("sightings_error", log)

    def test_port_0_turns_it_off(self):
        data = json.loads(self.cfg.read_text(encoding="utf-8"))
        data["sightings_port"] = 0
        self.cfg.write_text(json.dumps(data), encoding="utf-8")
        c = runner.Collector(self.cfg, self.tmp / "s2.json", self.tmp / "logs2", client_factory=lambda s: None)
        self.assertEqual((c.sightings_port, c.start_sightings_http()), (0, None))
        c.close()


if __name__ == "__main__":
    unittest.main()
