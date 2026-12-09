"""Offline tests of the shared record (collector/record.py). Run from the project root:
    python -m unittest discover -s collector/tests -t ."""
import unittest

from collector import record

TANK, HEAL = "Owentank", "Owenheal"
MEMBERS = {TANK: {"server": "wow_owenzb", "id": "2136"}, HEAL: {"server": "wow_owenzc", "id": "2137"}}


def look(pos, entities=(), hp_pct=100, combat=False, level=22, power=None):
    return {"self": {"level": level, "pos": list(pos), "hp_pct": hp_pct, "hp": {"cur": 5 * hp_pct, "max": 500},
                     "power": power or {"type": "mana", "cur": 700, "max": 734, "pct": 95}, "combat": combat},
            "entities": list(entities)}


def mob(mid, pos, dist, name="Redridge Brute", reaction="hostile", target=None, kind="creature", alive=True):
    e = {"id": mid, "kind": kind, "name": name, "level": 17, "rank": "normal", "reaction": reaction,
         "pos": list(pos), "distance": dist, "hp": {"pct": 80}, "alive": alive}
    if target:
        e["target"] = target
    return e


def build(looks, statuses=None, ages=None, range_yd=100, keep_s=5.0, members=MEMBERS):
    return record.build_record(members, looks, statuses or {}, ages or {}, range_yd, keep_s)


class Vitals(unittest.TestCase):
    def test_member_fields_from_look_self(self):
        st = {TANK: {"life": {"state": "alive"}, "map": 0, "zone": "Redridge Mountains", "attacker_details": []}}
        r = build({TANK: look([1, 2, 3], hp_pct=40, combat=True, power={"type": "rage", "cur": 30, "max": 1000, "pct": 3}),
                   HEAL: look([5, 5, 5])}, st, {TANK: 0.4})
        t = r["members"][TANK]
        self.assertEqual(r["ok"], [TANK, HEAL])
        self.assertEqual(t["pos"], [1, 2, 3])
        self.assertEqual(t["hp"], {"cur": 200, "max": 500, "pct": 40})
        self.assertEqual(t["power"]["type"], "rage")
        self.assertTrue(t["combat"])
        self.assertTrue(t["alive"])
        self.assertEqual((t["life"], t["map"], t["zone"], t["status_age_s"]), ("alive", 0, "Redridge Mountains", 0.4))
        self.assertFalse(t["attacked"])
        self.assertEqual(t["attackers"], [])
        self.assertEqual(set(t), set(record.MEMBER_KEYS))
        self.assertEqual(t["transports"], [], "no transport in sight")

    def test_transports_from_the_members_own_look(self):
        """For the long move: the tram car / ship it can board, docked or moving, with departs_in_sec."""
        lk = look([1, 2, 3])
        lk["transports"] = [{"id": 177, "name": "Subway", "type": "tram", "pos": [-10.0, 12.0, -4.0], "distance": 9.5,
                             "state": "docked", "docked": True, "departs_in_sec": 12, "can": ["board"]},
                            {"id": "s1", "name": "The Bravery", "type": "ship", "pos": [5, 5, 0], "docked": False},
                            {"name": "no id"}]
        t = build({TANK: lk, HEAL: look([5, 5, 5])})["members"][TANK]
        self.assertEqual(t["transports"], [
            {"id": "177", "name": "Subway", "type": "tram", "pos": [-10.0, 12.0, -4.0], "state": "docked",
             "departs_in_sec": 12, "distance": 9.5},
            {"id": "s1", "name": "The Bravery", "type": "ship", "pos": [5, 5, 0], "state": "moving",
             "departs_in_sec": None, "distance": None}])

    def test_failed_and_loading_look(self):
        r = build({TANK: {"_error": "timeout"}, HEAL: look([0, 0, 0], level=0)})
        self.assertEqual(r["failed"], [TANK, HEAL])
        self.assertEqual(r["members"][TANK]["error"], "timeout")
        self.assertEqual(r["members"][HEAL]["error"], "loading")
        self.assertFalse(r["members"][TANK]["ok"])
        self.assertIsNone(r["members"][TANK]["attacked"])  # unknown, not "not attacked"
        self.assertEqual(set(r["members"][TANK]), set(record.MEMBER_KEYS))

    def test_dead_and_ghost(self):
        r = build({TANK: look([0, 1, 0], hp_pct=0), HEAL: look([0, 2, 0], hp_pct=0)},
                  {TANK: {"life": {"state": "ghost"}}, HEAL: {"life": {"state": "alive"}}}, {TANK: 1, HEAL: 1})
        self.assertEqual((r["members"][TANK]["alive"], r["members"][TANK]["life"]), (False, "ghost"))
        self.assertEqual(r["members"][HEAL]["life"], "dead")  # hp 0 now, the status from before still said alive


class Mobs(unittest.TestCase):
    def test_merged_from_every_viewer_nearest_sighting_wins(self):
        r = build({TANK: look([0, 0, 0], [mob("A", [10, 0, 0], 10.0)]),
                   HEAL: look([20, 0, 0], [mob("A", [10.5, 0, 0], 9.5), mob("B", [50, 0, 0], 30.0, "Boar", "neutral")])})
        self.assertEqual([m["id"] for m in r["mobs"]], ["A", "B"])
        a, b = r["mobs"]
        self.assertEqual((a["pos"], a["distance"], a["nearest"]), ([10.5, 0, 0], 9.5, HEAL))
        self.assertEqual(a["seen_by"], {TANK: 10.0, HEAL: 9.5})
        self.assertEqual((b["reaction"], b["seen_by"]), ("neutral", {HEAL: 30.0}))
        self.assertEqual((a["level"], a["rank"], a["hp_pct"]), (17, "normal", 80))

    def test_range_counts_from_the_nearest_member(self):
        r = build({TANK: look([0, 0, 0], [mob("in", [100, 0, 0], 100.0), mob("out", [100.5, 0, 0], 100.5),
                                          mob("far", [130, 0, 0], 130.0)]),
                   HEAL: look([200, 0, 0], [mob("far", [130, 0, 0], 70.0)])})
        self.assertEqual(sorted(m["id"] for m in r["mobs"]), ["far", "in"])
        r2 = build({TANK: look([0, 0, 0], [mob("x", [60, 0, 0], 60.0)]), HEAL: look([0, 0, 0])}, range_yd=50)
        self.assertEqual(r2["mobs"], [])

    def test_friendly_creature_player_and_corpses_left_out(self):
        r = build({TANK: look([0, 0, 0], [mob("f", [1, 0, 0], 1.0, reaction="friendly"),
                                          mob("p", [3, 0, 0], 3.0, kind="player"),
                                          mob("o", [3, 0, 0], 3.0, kind="object"),
                                          mob("dead", [4, 0, 0], 4.0, alive=False)]),
                   HEAL: look([0, 0, 0])})
        self.assertEqual(r["mobs"], [])

    def test_a_failed_viewer_adds_nothing(self):
        r = build({TANK: {"_error": "x", "entities": [mob("A", [1, 0, 0], 1.0)]}, HEAL: look([0, 0, 0])})
        self.assertEqual(r["mobs"], [])

    def test_distance_computed_when_the_reply_lacks_it(self):
        e = mob("A", [3, 4, 0], None)
        del e["distance"]
        r = build({TANK: look([0, 0, 0], [e]), HEAL: look([500, 0, 0])})
        self.assertEqual(r["mobs"][0]["distance"], 5.0)


ADAMANT = "17379391026601548469"   # Deathstalker Adamant, Shadowfang Keep (logs 2026-12-08 10:51-10:53 UTC)


def npc(mid, pos, dist, name="Deathstalker Adamant", reaction="hostile", target=None, roles=("gossip",), alive=True,
        level=18):
    """A look NPC entity (kind npc) with the fields the look gives NPCs (the same as a creature's: rank, hp, facing
    ...), its roles, a target when it has one."""
    e = {"id": mid, "kind": "npc", "name": name, "level": level, "rank": "normal", "reaction": reaction,
         "pos": list(pos), "distance": dist, "hp": {"pct": 90}, "alive": alive, "facing": 1.0, "aggressive": True,
         "difficulty": "even", "can": ["attack", "talk"]}
    if roles is not None:
        e["roles"] = list(roles) if isinstance(roles, (list, tuple)) else roles
    if target:
        e["target"] = target
    return e


class HostileNpcs(unittest.TestCase):
    """Supervisor 2026-12-08: "敌对 NPC 进守护的怪物列表：做。每轮 look 加上 npc，只收 reaction=hostile 的；打队员或盯着队员
    的敌对 NPC，按普通怪处理". Deathstalker Adamant (a hostile NPC with gossip) hit Owenheal for ~100 s and was never
    a mob: only Owenheal's status knew him (seen: false, no look position)."""
    FIELDS = {"id", "name", "level", "rank", "reaction", "pos", "hp_pct", "target", "attacking", "cast", "facing",
              "distance", "nearest", "seen_by", "kind"}

    def test_a_hostile_npc_is_a_mob_with_every_field_a_creature_has(self):
        def one(kind):
            e = npc(ADAMANT, [3, 0, 0], 3.0, target={"id": "2137", "name": HEAL})
            e["kind"] = kind
            e["cast"] = {"spell_id": 7, "name": "Shoot", "left_ms": 500, "interruptible": True,
                         "target": {"id": "2137", "name": HEAL}}
            e2 = dict(e, distance=6.5)
            r = build({TANK: look([0, 0, 0], [e]), HEAL: look([9, 0, 0], [e2])})
            (m,) = r["mobs"]
            return m
        c, n = one("creature"), one("npc")
        self.assertEqual(set(c), self.FIELDS, "a creature: the fields as before, plus kind")
        self.assertEqual(set(n), self.FIELDS | {"roles"}, "an NPC: the same fields, plus kind and roles")
        self.assertEqual((c["kind"], n["kind"], n["roles"]), ("creature", "npc", ["gossip"]))
        self.assertEqual({k: v for k, v in n.items() if k not in ("kind", "roles")},
                         {k: v for k, v in c.items() if k != "kind"}, "everything else as a creature would have it")
        self.assertEqual((n["id"], n["name"], n["level"], n["rank"], n["reaction"], n["pos"], n["hp_pct"],
                          n["target"], n["attacking"], n["facing"], n["distance"], n["nearest"], n["seen_by"]),
                         (ADAMANT, "Deathstalker Adamant", 18, "normal", "hostile", [3, 0, 0], 90,
                          {"id": "2137", "name": HEAL}, HEAL, 1.0, 3.0, TANK, {TANK: 3.0, HEAL: 6.5}))
        self.assertEqual(n["cast"]["name"], "Shoot")

    def test_roles_empty_when_the_look_gives_none(self):
        r = build({TANK: look([0, 0, 0], [npc("g1", [2, 0, 0], 2.0, name="Tarren Mill Deathguard", roles=None),
                                          npc("g2", [3, 0, 0], 3.0, roles="gossip"),
                                          npc("q", [4, 0, 0], 4.0, name="Samantha Swifthoof",
                                              roles=("questgiver", "gossip"))]),
                   HEAL: look([5, 5, 5])})
        self.assertEqual({m["id"]: m["roles"] for m in r["mobs"]},
                         {"g1": [], "g2": [], "q": ["questgiver", "gossip"]}, "the look's list as it is, [] when none")

    def test_a_neutral_npc_on_a_party_member_is_a_mob(self):
        """Supervisor 2026-12-08: "正在打队员或者盯着队员的中立 NPC 也收进怪物列表，按普通怪处理；没在打人的中立 NPC 照旧不收";
        the member it targets must be in combat by its own look (review neutral 2, approved: a vendor facing a member
        who talks to it is no mob)."""
        r = build({TANK: look([0, 0, 0], combat=True, entities=[npc("n", [1, 0, 0], 1.0, name="Goblin Vendor", reaction="neutral",
                                              roles=("vendor",), target={"id": "2137", "name": HEAL}),
                                          npc("y", [2, 0, 0], 2.0, name="Booty Bay Bruiser", reaction="neutral",
                                              roles=(), target={"id": "x", "name": "you"}),
                                          npc("o", [3, 0, 0], 3.0, name="Bartender", reaction="neutral",
                                              target={"id": "999", "name": "Someone Else"}),
                                          npc("i", [4, 0, 0], 4.0, name="Idle Goblin", reaction="neutral"),
                                          npc("f", [5, 0, 0], 5.0, name="Southshore Guard", reaction="friendly",
                                              target={"id": "2137", "name": HEAL})]),
                   HEAL: look([5, 5, 5], combat=True)})
        by = {m["id"]: m for m in r["mobs"]}
        self.assertEqual(sorted(by), ["n", "y"], "on Owenheal, on the viewer (you); not on someone else, idle, friendly")
        self.assertEqual((by["n"]["kind"], by["n"]["reaction"], by["n"]["attacking"], by["n"]["roles"]),
                         ("npc", "neutral", HEAL, ["vendor"]))
        self.assertEqual(by["y"]["attacking"], TANK)
        self.assertTrue(r["members"][HEAL]["attacked"], "a seen attacker of Owenheal, as a creature would be")
        self.assertEqual([a["id"] for a in r["members"][HEAL]["attackers"]], ["n"])
        dead = build({TANK: look([0, 0, 0], [npc("n", [1, 0, 0], 1.0, reaction="neutral", alive=False,
                                                 target={"id": "2137", "name": HEAL})]), HEAL: look([5, 5, 5], combat=True)})
        self.assertEqual(dead["mobs"], [], "a neutral NPC's corpse never")
        self.assertEqual(record.neutral_on_party(r), {"n", "y"}, "the runner keeps these two")

    def test_a_neutral_npc_facing_a_member_out_of_combat_is_no_mob(self):
        """Review neutral 2: Owenheal talks to a vendor that faces him; nobody is in combat."""
        e = npc("n", [1, 0, 0], 1.0, name="Goblin Vendor", reaction="neutral", roles=("vendor",),
                target={"id": "2137", "name": HEAL})
        r = build({TANK: look([0, 0, 0], combat=True, entities=[e]), HEAL: look([5, 5, 5])})
        self.assertEqual(r["mobs"], [], "the tank's combat does not count: the one it targets must fight")
        self.assertFalse(r["members"][HEAL]["attacked"])

    def test_a_neutral_npc_facing_the_viewer_out_of_combat_is_no_mob(self):
        """Review neutral follow-up 2: the member who talks to it sees its target as "you"; out of combat: no mob."""
        e = npc("n", [1, 0, 0], 1.0, name="Goblin Vendor", reaction="neutral", roles=("vendor",),
                target={"id": "x", "name": "you"})
        self.assertEqual(build({TANK: look([0, 0, 0], entities=[e]), HEAL: look([5, 5, 5], combat=True)})["mobs"], [],
                         "the tank talks to it: Owenheal's combat does not count")
        self.assertEqual([m["id"] for m in build({TANK: look([0, 0, 0], combat=True, entities=[e]),
                                                  HEAL: look([5, 5, 5])})["mobs"]], ["n"], "the tank fights it")

    def test_a_kept_neutral_npc_stays_a_mob_without_a_target(self):
        """Review neutral 1: on Owenheal in combat, then fleeing / stunned (no target): kept by keep_npcs while it
        lives; without keep_npcs it is gone."""
        e = npc("n", [1, 0, 0], 1.0, name="Goblin Vendor", reaction="neutral", roles=("vendor",))
        looks = {TANK: look([0, 0, 0], combat=True, entities=[e]), HEAL: look([5, 5, 5], combat=True)}
        kept = record.build_record(MEMBERS, looks, {}, {}, 100, 5.0, keep_npcs={"n"})
        self.assertEqual([(m["id"], m["attacking"]) for m in kept["mobs"]], [("n", None)])
        self.assertEqual(record.neutral_on_party(kept), set(), "kept, not on a member: the runner does not renew it")
        self.assertEqual(build(looks)["mobs"], [])
        facing = {TANK: look([0, 0, 0], entities=[dict(e, target={"id": "2137", "name": HEAL})]), HEAL: look([5, 5, 5])}
        talk = record.build_record(MEMBERS, facing, {}, {}, 100, 5.0, keep_npcs={"n"})
        self.assertEqual([m["id"] for m in talk["mobs"]], ["n"], "still kept")
        self.assertEqual(record.neutral_on_party(talk), set(),
                         "on Owenheal out of combat (the fight is over, he talks to it): not renewed")
        dead = {TANK: look([0, 0, 0], entities=[dict(e, alive=False)]), HEAL: look([5, 5, 5])}
        self.assertEqual(record.build_record(MEMBERS, dead, {}, {}, 100, 5.0, keep_npcs={"n"})["mobs"], [], "dead")

    def test_neutral_and_friendly_npcs_and_npc_corpses_never(self):
        r = build({TANK: look([0, 0, 0], [npc("n", [1, 0, 0], 1.0, reaction="neutral"),
                                          npc("f", [2, 0, 0], 2.0, name="Southshore Guard", reaction="friendly"),
                                          npc("d", [3, 0, 0], 3.0, alive=False),
                                          npc("bad", [4, 0, 0], 4.0, roles=None) | {"kind": ["npc"]}]),
                   HEAL: look([5, 5, 5])})
        self.assertEqual(r["mobs"], [])
        self.assertFalse(r["members"][HEAL]["attacked"], "nobody's target: no attacker either")

    def test_friendly_and_neutral_npcs_change_nothing_in_the_record(self):
        """The every-round look brings the NPCs of every reaction (its filters are global): with only friendly and
        neutral ones among them the record is the one without them, members, party sightings, attackers and all."""
        st = {HEAL: {"attacker_details": [{"id": "W", "name": "Wall Mob", "level": 18, "pos": [5, 5, 0],
                                            "distance": 7.1}]}}
        aoe = [{"name": "Poison Cloud", "spell_id": 1, "hostile": True, "inside": True, "center": [1, 1, 0], "radius": 6}]
        base_t = [mob("A", [3, 0, 0], 3.0, target={"id": "2136", "name": "you"}),
                  player("2137", HEAL, [5, 0, 0], {"id": "A", "name": "Redridge Brute"})]
        base_h = [player("2136", TANK, [0, 0, 0], {"id": "A", "name": "Redridge Brute"})]
        npcs = [npc("n1", [1, 0, 0], 1.0, name="Innkeeper", reaction="friendly", roles=("innkeeper", "vendor")),
                npc("n2", [2, 1, 0], 2.2, name="Goblin Vendor", reaction="neutral", roles=("vendor",),
                    target={"id": "999", "name": "Someone Else"}),
                npc("n3", [4, 4, 0], 5.0, name="Guard", reaction="friendly", roles=(),
                    target={"id": "2136", "name": "you"})]

        def rec(extra):
            lt, lh = look([0, 0, 0], base_t + extra), look([5, 0, 0], extra + base_h)
            lt["area_effects"] = aoe
            return build({TANK: lt, HEAL: lh}, st, {HEAL: 1.0})
        self.assertEqual(rec(npcs), rec([]))
        self.assertEqual([m["id"] for m in rec(npcs)["mobs"]], ["A"])

    def test_a_hostile_npc_on_owenheal_is_a_seen_attacker_the_rest_unchanged(self):
        """10:51: Owenheal's status listed Deathstalker Adamant, nobody's look made him a mob (seen: false, his
        position from the status). Now the tank's look makes him one: an attacker seen, at his look position, once."""
        st = {HEAL: {"attacker_details": [{"id": ADAMANT, "name": "Deathstalker Adamant", "level": 18,
                                            "pos": [11, 1, 0], "distance": 2.0}]}}
        adamant = npc(ADAMANT, [11, 0, 0], 11.0, target={"id": "2137", "name": HEAL})

        def rec(extra):
            return build({TANK: look([0, 0, 0], [player("2137", HEAL, [12, 0, 0])] + extra),
                          HEAL: look([12, 0, 0], [player("2136", TANK, [0, 0, 0])])}, st, {HEAL: 1.0})
        old, new = rec([]), rec([adamant])
        self.assertEqual(old["members"][HEAL]["attackers"],
                         [{"id": ADAMANT, "name": "Deathstalker Adamant", "level": 18, "pos": [11, 1, 0],
                           "distance": 2.0, "seen": False}], "before: only the status knew him")
        self.assertEqual(new["members"][HEAL]["attackers"],
                         [{"id": ADAMANT, "name": "Deathstalker Adamant", "level": 18, "pos": [11, 0, 0],
                           "distance": 1.0, "seen": True}], "a mob now: seen, his look position, listed once")
        self.assertEqual([(m["id"], m["attacking"], m["kind"]) for m in new["mobs"]], [(ADAMANT, HEAL, "npc")])
        for n in (TANK, HEAL):
            self.assertEqual({k: v for k, v in new["members"][n].items() if k != "attackers"},
                             {k: v for k, v in old["members"][n].items() if k != "attackers"},
                             f"{n}: seen_by, target, hostile_aoe, attacked ... as before")

    def test_an_idle_hostile_npc_is_a_mob_that_attacks_nobody(self):
        r = build({TANK: look([0, 0, 0], [npc("g", [20, 0, 0], 20.0, name="Tarren Mill Deathguard", level=55,
                                              roles=())]),
                   HEAL: look([5, 5, 5])})
        (g,) = r["mobs"]
        self.assertEqual((g["kind"], g["roles"], g["target"], g["attacking"]), ("npc", [], None, None))
        self.assertFalse(any(m["attacked"] for m in r["members"].values()))


class Attackers(unittest.TestCase):
    def test_look_target_names_the_victim(self):
        r = build({TANK: look([0, 0, 0], [mob("A", [3, 0, 0], 3.0, target={"id": "2137", "name": HEAL})]),
                   HEAL: look([10, 0, 0])})
        h = r["members"][HEAL]
        self.assertTrue(h["attacked"])
        self.assertEqual(h["attackers"], [{"id": "A", "name": "Redridge Brute", "level": 17, "pos": [3, 0, 0],
                                           "distance": 7.0, "seen": True}])  # from Owenheal, who does not see it
        self.assertFalse(r["members"][TANK]["attacked"])
        self.assertEqual(r["mobs"][0]["attacking"], HEAL)

    def test_you_means_the_viewer(self):
        r = build({TANK: look([0, 0, 0]), HEAL: look([0, 0, 0], [mob("A", [2, 0, 0], 2.0, target={"id": "2137", "name": "you"})])})
        self.assertEqual([a["id"] for a in r["members"][HEAL]["attackers"]], ["A"])
        self.assertEqual(r["mobs"][0]["target"], {"id": "2137", "name": HEAL})

    def test_occluded_attacker_from_status(self):
        st = {HEAL: {"attacker_details": [
            {"id": "W", "name": "Wall Mob", "level": 18, "pos": [5, 5, 0], "distance": 7.1, "evading": False},
            {"id": "E", "name": "Going Home", "level": 18, "pos": [9, 9, 0], "distance": 12.0, "evading": True}]}}
        r = build({TANK: look([0, 0, 0]), HEAL: look([0, 0, 0])}, st, {HEAL: 1.0})
        self.assertEqual(r["members"][HEAL]["attackers"],
                         [{"id": "W", "name": "Wall Mob", "level": 18, "pos": [5, 5, 0], "distance": 7.1, "seen": False}])
        self.assertTrue(r["members"][HEAL]["attacked"])
        self.assertEqual(r["mobs"], [])  # nobody sees it: an attacker, but not a mob "around" anyone

    def test_old_status_is_not_trusted(self):
        st = {HEAL: {"attacker_details": [{"id": "W", "name": "Wall Mob", "distance": 7.1}]}}
        r = build({TANK: look([0, 0, 0]), HEAL: look([0, 0, 0])}, st, {HEAL: 6.0}, keep_s=5.0)
        self.assertFalse(r["members"][HEAL]["attacked"])

    def test_a_seen_mob_counts_only_for_its_look_target(self):
        st = {TANK: {"attacker_details": [{"id": "A", "name": "Redridge Brute", "distance": 2.0}]}}
        r = build({TANK: look([0, 0, 0], [mob("A", [2, 0, 0], 2.0, target={"id": "2137", "name": HEAL})]),
                   HEAL: look([4, 0, 0])}, st, {TANK: 0.5})
        self.assertFalse(r["members"][TANK]["attacked"])
        self.assertEqual([a["id"] for a in r["members"][HEAL]["attackers"]], ["A"])

    def test_attackers_nearest_first(self):
        r = build({TANK: look([0, 0, 0], [mob("far", [9, 0, 0], 9.0, target={"id": "2136", "name": TANK}),
                                          mob("near", [2, 0, 0], 2.0, target={"id": "2136", "name": TANK})]),
                   HEAL: look([0, 0, 0])})
        self.assertEqual([a["id"] for a in r["members"][TANK]["attackers"]], ["near", "far"])


class CastsAndAuras(unittest.TestCase):
    def test_a_mobs_cast_and_its_target(self):
        e = mob("C", [3, 0, 0], 3.0)
        e["cast"] = {"spell_id": 686, "name": "Shadow Bolt", "left_ms": 1200, "total_ms": 3000, "interruptible": True,
                     "target": {"id": "2137", "name": "you"}}
        r = build({TANK: look([0, 0, 0]), HEAL: look([0, 0, 0], [e])})
        self.assertEqual(r["mobs"][0]["cast"], {"spell_id": 686, "name": "Shadow Bolt", "target": {"id": "2137", "name": HEAL},
                                                "target_pos": None, "left_ms": 1200, "channel": False, "interruptible": True})
        r = build({TANK: look([0, 0, 0], [mob("D", [3, 0, 0], 3.0)]), HEAL: look([0, 0, 0])})
        self.assertIsNone(r["mobs"][0]["cast"])

    def test_auras_from_the_last_status(self):
        st = {HEAL: {"auras": [{"name": "Drink", "spell_id": 430, "type": "buff", "remaining_sec": 18}]}}
        r = build({TANK: look([0, 0, 0]), HEAL: look([0, 0, 0])}, st, {HEAL: 1.0})
        self.assertEqual(r["members"][HEAL]["auras"], [{"name": "Drink", "type": "buff", "remaining_sec": 18}])
        self.assertIsNone(r["members"][TANK]["auras"])  # no status read yet: unknown, not "none"


if __name__ == "__main__":
    unittest.main()


def player(pid, name, pos, target=None):
    e = {"id": pid, "kind": "player", "name": name, "reaction": "friendly", "pos": list(pos), "alive": True}
    if target:
        e["target"] = target
    return e


class PartySightings(unittest.TestCase):
    """2026-12-04: who sees whom (line of sight), each member's own target, the hostile ground areas it stands in."""
    MEMBERS3 = {**MEMBERS, "Owenfrost": {"server": "wow_owenzd", "id": "2138"}}

    def test_seen_by_and_target_from_the_others_looks(self):
        looks = {TANK: look([0, 0, 0], [player("2137", HEAL, [5, 0, 0])]),
                 HEAL: look([5, 0, 0], [player("2136", TANK, [0, 0, 0], {"id": 99, "name": "Brute"}),
                                        player("9999", "Stranger", [6, 0, 0])]),
                 "Owenfrost": look([9, 9, 0], [player("2136", TANK, [0, 0, 0], {"id": 99, "name": "Brute"}),
                                               player("2137", HEAL, [5, 0, 0], {"name": "you"})])}
        r = build(looks, members=self.MEMBERS3)
        t, h, f = (r["members"][n] for n in (TANK, HEAL, "Owenfrost"))
        self.assertEqual((t["seen_by"], t["target"]), (["Owenfrost", "Owenheal"], {"id": "99", "name": "Brute"}))
        self.assertEqual((h["seen_by"], h["target"]), (["Owenfrost", "Owentank"], {"id": "2138", "name": "Owenfrost"}),
                         "'you' in Owenfrost's look is Owenfrost")
        self.assertEqual((f["seen_by"], f["target"]), ([], None), "nobody sees Owenfrost: no target known")
        self.assertEqual(r["mobs"], [], "players are not mobs")

    def test_hostile_ground_areas_it_stands_in(self):
        lk = look([0, 0, 0])
        lk["area_effects"] = [{"name": "Poison Cloud", "spell_id": 1, "hostile": True, "inside": True,
                               "center": [1, 1, 0], "radius": 6, "left_ms": 4000},
                              {"name": "Blizzard", "hostile": False, "inside": True, "center": [0, 0, 0], "radius": 8},
                              {"name": "Fire", "hostile": True, "inside": False, "center": [20, 0, 0], "radius": 5}]
        r = build({TANK: lk, HEAL: look([5, 5, 5])})
        self.assertEqual([a["name"] for a in r["members"][TANK]["hostile_aoe"]], ["Poison Cloud"])
        self.assertEqual(r["members"][TANK]["hostile_aoe"][0]["center"], [1, 1, 0])
        self.assertEqual(r["members"][HEAL]["hostile_aoe"], [])

    def test_friendly_creatures_are_not_mobs(self):
        guard = mob("7", [3, 0, 0], 3.0, name="Watcher", reaction="friendly")
        r = build({TANK: look([0, 0, 0], [guard]), HEAL: look([5, 5, 5])})
        self.assertEqual(r["mobs"], [])

    def test_a_mob_keeps_its_facing(self):
        m = mob("5", [3, 0, 0], 3.0)
        m["facing"] = 1.5
        r = build({TANK: look([0, 0, 0], [m]), HEAL: look([5, 5, 5])})
        self.assertEqual(r["mobs"][0]["facing"], 1.5)


class Water(unittest.TestCase):
    """swimming / breath from the member's own status (2026-12-05, decide/trees/breath.py)."""

    def test_status_fields_ask_for_swimming_and_breath(self):
        from collector import runner
        self.assertIn("swimming", runner.STATUS_FIELDS)
        self.assertIn("breath", runner.STATUS_FIELDS)
        self.assertIn("swimming", record.MEMBER_KEYS)
        self.assertIn("breath", record.MEMBER_KEYS)

    def test_breath_bar_and_swimming_reach_the_member(self):
        st = {TANK: {"life": {"state": "alive"}, "swimming": True,
                     "breath": {"remaining_sec": 42, "max_sec": 60, "state": "draining"}},
              HEAL: {"life": {"state": "alive"}, "swimming": False, "breath": None}}
        r = build({TANK: look([1, 2, -8]), HEAL: look([5, 5, 5])}, st, {TANK: 1.2, HEAL: 0.3})
        t, h = r["members"][TANK], r["members"][HEAL]
        self.assertEqual((t["swimming"], t["breath"], t["status_age_s"]),
                         (True, {"remaining_sec": 42, "max_sec": 60, "state": "draining"}, 1.2))
        self.assertEqual((h["swimming"], h["breath"]), (False, None))

    def test_breath_parsing(self):
        self.assertIsNone(record._breath(None))
        self.assertIsNone(record._breath({"breath": None}))
        self.assertIsNone(record._breath({"breath": {"max_sec": 60}}))           # no seconds left: not usable
        self.assertIsNone(record._breath({"breath": {"remaining_sec": True}}))
        self.assertEqual(record._breath({"breath": {"remaining_sec": 9.5, "max_sec": "x", "state": "odd"}}),
                         {"remaining_sec": 9.5, "max_sec": None, "state": None})
        self.assertEqual(record._breath({"breath": {"remaining_sec": 50, "max_sec": 60, "state": "recovering"}})["state"],
                         "recovering")
        self.assertIsNone(record._swimming({"map": 0}))
        self.assertIsNone(record._swimming({"swimming": None}))
        self.assertIs(record._swimming({"swimming": 1}), True)


FROST = "Owenfrost"
MEMBERS3 = {**MEMBERS, FROST: {"server": "wow_owenzd", "id": "2138"}}
HEAL_CAST = {"spell_id": 6063, "name": "Heal", "left_ms": 1770, "total_ms": 2500, "channel": False,
             "interruptible": True, "target": {"id": "2137", "name": "Owenheal"}}   # Southshore 2026-12-08, live


def casting(pid, name, pos, cast, dist=None):
    """A party member as a teammate's look lists it, casting (cast: the look's cast object)."""
    e = player(pid, name, pos)
    e["cast"] = dict(cast)
    if dist is not None:
        e["distance"] = dist
    return e


class MemberCasts(unittest.TestCase):
    """A member's own cast bar as the others' looks show it (2026-12-08, Supervisor msg_93b5c09eaa35 "A：collector 记队友
    look 里看到的读条"): it is in neither its own look.self nor its status, only in the teammates' look entities for it
    (Southshore, live: Owentank's look 2.5 yd away showed Owenheal's Heal at left_ms 2269 -> 1770 -> 1200 -> 707 of
    2500), while it is in their sight."""

    def rec(self, looks, read_ts=None, members=MEMBERS3):
        return record.build_record(members, looks, {}, {}, 100, 5.0, read_ts=read_ts)

    def test_one_viewer_the_mob_shape_plus_total_ms_viewer_and_read_ts(self):
        looks = {TANK: look([0, 0, 0], [casting("2137", HEAL, [2.5, 0, 0], HEAL_CAST, 2.5)]),
                 HEAL: look([2.5, 0, 0], [player("2136", TANK, [0, 0, 0])]), FROST: look([400, 0, 0])}
        r = self.rec(looks, {TANK: 1000.1234567, HEAL: 1000.2, FROST: 1000.3})
        h = r["members"][HEAL]
        self.assertEqual(h["cast"], {"spell_id": 6063, "name": "Heal", "target": {"id": "2137", "name": HEAL},
                                     "target_pos": None, "left_ms": 1770, "channel": False, "interruptible": True,
                                     "total_ms": 2500, "viewer": TANK, "read_ts": 1000.123})
        self.assertIs(h["cast_seen"], True)
        t = r["members"][TANK]
        self.assertEqual((t["cast"], t["cast_seen"]), (None, True), "seen by Owenheal, not casting")
        self.assertEqual(h["seen_by"], [TANK], "seen_by / target as before")
        self.assertIsNone(h["target"])
        self.assertTrue({"cast", "cast_seen"} <= set(record.MEMBER_KEYS))
        self.assertEqual(set(h), set(record.MEMBER_KEYS))

    def test_two_viewers_the_freshest_look_wins(self):
        """left_ms counts down and a hit pushes the bar back: the latest reading is the closest to now."""
        early = dict(HEAL_CAST, left_ms=300)            # Owentank's look came back first
        pushed = dict(HEAL_CAST, left_ms=900)           # Owenfrost's 0.2 s later: a hit pushed the bar back
        looks = {TANK: look([0, 0, 0], [casting("2137", HEAL, [2.5, 0, 0], early, 2.5)]),
                 HEAL: look([2.5, 0, 0]),
                 FROST: look([30, 0, 0], [casting("2137", HEAL, [2.5, 0, 0], pushed, 27.5)])}
        for ts in ({TANK: 1000.1, FROST: 1000.3}, {TANK: 1000.3, FROST: 1000.1}):
            c = self.rec(looks, ts)["members"][HEAL]["cast"]
            want = max(ts, key=ts.get)
            self.assertEqual((c["viewer"], c["read_ts"]), (want, 1000.3), "the freshest, not the nearest")
            self.assertEqual(c["left_ms"], 300 if want == TANK else 900)
        # members in the other order: the same pick
        rev = {n: MEMBERS3[n] for n in (FROST, HEAL, TANK)}
        c = self.rec(looks, {TANK: 1000.1, FROST: 1000.3}, rev)["members"][HEAL]["cast"]
        self.assertEqual(c["viewer"], FROST)
        # a known read time before an unknown one; both unknown: by viewer name
        c = self.rec(looks, {TANK: 1000.1, FROST: None})["members"][HEAL]["cast"]
        self.assertEqual((c["viewer"], c["read_ts"]), (TANK, 1000.1))
        c = self.rec(looks)["members"][HEAL]["cast"]
        self.assertEqual((c["viewer"], c["read_ts"]), (FROST, None))
        self.assertEqual(self.rec(looks)["members"][HEAL]["seen_by"], [FROST, TANK])

    def test_one_viewer_sees_it_casting_another_does_not_both_are_reported(self):
        """Review-castbar-a-collector items 1 and the follow-up's 1-3: Owentank's look (1000.1) shows a Heal with 1800 ms
        left, Owenfrost's (1000.3) shows Owenheal not casting. Viewers do not always agree (old looks: in 12 of 25 such
        pairs the bar went on), so cast stays the casting sighting and cast_idle_ts tells the later "not casting" one;
        the reader decides. Same precision (ms) on both sides; a look with no read time gives no cast_idle_ts."""
        looks = {TANK: look([0, 0, 0], [casting("2137", HEAL, [2.5, 0, 0], dict(HEAL_CAST, left_ms=1800))]),
                 HEAL: look([2.5, 0, 0]), FROST: look([5, 0, 0], [player("2137", HEAL, [2.5, 0, 0])])}
        h = self.rec(looks, {TANK: 1000.1, FROST: 1000.3})["members"][HEAL]
        self.assertEqual((h["cast"]["viewer"], h["cast"]["read_ts"], h["cast_idle_ts"], h["cast_seen"]),
                         (TANK, 1000.1, 1000.3, True))
        h = self.rec(looks, {TANK: 1000.3, FROST: 1000.1})["members"][HEAL]
        self.assertEqual((h["cast"]["left_ms"], h["cast_idle_ts"]), (1800, 1000.1))
        h = self.rec(looks, {TANK: 1000.1, FROST: None})["members"][HEAL]
        self.assertEqual((h["cast"]["viewer"], h["cast_idle_ts"]), (TANK, None))
        h = self.rec(looks, {TANK: 1000.12345, FROST: 1000.12349})["members"][HEAL]
        self.assertEqual((h["cast"]["read_ts"], h["cast_idle_ts"]), (1000.123, 1000.123), "the same ms: a tie")
        self.assertIn("cast_idle_ts", record.MEMBER_KEYS)

    def test_cast_idle_ts_the_latest_not_casting_look_never_its_own(self):
        """Two viewers see it not casting: the later read time; its own look (listing itself idle) never counts; a
        failed look never counts; nobody sees it idle: None."""
        idle_h = player("2137", HEAL, [2.5, 0, 0])
        looks = {TANK: look([0, 0, 0], [idle_h]), HEAL: look([2.5, 0, 0], [player("2137", HEAL, [2.5, 0, 0])]),
                 FROST: look([5, 0, 0], [player("2137", HEAL, [2.5, 0, 0])])}
        h = self.rec(looks, {TANK: 1000.2, HEAL: 1000.9, FROST: 1000.4})["members"][HEAL]
        self.assertEqual((h["cast"], h["cast_idle_ts"]), (None, 1000.4), "its own look at 1000.9 is not used")
        looks[FROST] = {"error": "look: ERR server busy"}
        h = self.rec(looks, {TANK: 1000.2, HEAL: 1000.9, FROST: 1000.4})["members"][HEAL]
        self.assertEqual(h["cast_idle_ts"], 1000.2, "a failed look is no sighting")
        looks = {TANK: look([0, 0, 0]), HEAL: look([300, 0, 0]), FROST: look([600, 0, 0])}
        h = self.rec(looks, {TANK: 1.0, HEAL: 2.0, FROST: 3.0})["members"][HEAL]
        self.assertEqual((h["cast_idle_ts"], h["cast_seen"]), (None, False))

    def test_nobody_sees_it_unknown_not_not_casting(self):
        looks = {TANK: look([0, 0, 0]), HEAL: look([300, 0, 0]), FROST: look([600, 0, 0])}
        for n, m in self.rec(looks, {TANK: 1.0, HEAL: 2.0, FROST: 3.0})["members"].items():
            self.assertEqual((m["cast"], m["cast_seen"], m["seen_by"]), (None, False, []), n)

    def test_not_casting(self):
        idle = player("2137", HEAL, [2.5, 0, 0])
        idle["cast"] = None
        looks = {TANK: look([0, 0, 0], [idle]), HEAL: look([2.5, 0, 0]), FROST: look([5, 0, 0], [player("2137", HEAL, [2.5, 0, 0])])}
        h = self.rec(looks, {TANK: 1.0, FROST: 2.0})["members"][HEAL]
        self.assertEqual((h["cast"], h["cast_seen"], h["seen_by"]), (None, True, [FROST, TANK]))

    def test_a_channel(self):
        blizzard = {"spell_id": 10, "name": "Blizzard", "left_ms": 6000, "total_ms": 8000, "channel": True,
                    "interruptible": True, "target_pos": [12.0, 3.0, 0.5]}
        looks = {TANK: look([0, 0, 0], [casting("2138", FROST, [20, 0, 0], blizzard, 20.0)]),
                 HEAL: look([2.5, 0, 0]), FROST: look([20, 0, 0])}
        c = self.rec(looks, {TANK: 5.0})["members"][FROST]["cast"]
        self.assertEqual(c, {"spell_id": 10, "name": "Blizzard", "target": None, "target_pos": [12.0, 3.0, 0.5],
                             "left_ms": 6000, "channel": True, "interruptible": True, "total_ms": 8000,
                             "viewer": TANK, "read_ts": 5.0})

    def test_a_spell_already_flying_left_ms_0(self):
        """left_ms 0: the bar is done, the spell is on its way (a Frostbolt in the air); kept as 0, not dropped."""
        bolt = {"spell_id": 116, "name": "Frostbolt", "left_ms": 0, "total_ms": 1500, "channel": False,
                "interruptible": False, "target": {"id": "99", "name": "Brute"}}
        looks = {TANK: look([0, 0, 0]), HEAL: look([2.5, 0, 0], [casting("2138", FROST, [20, 0, 0], bolt)]),
                 FROST: look([20, 0, 0])}
        c = self.rec(looks, {HEAL: 7.0})["members"][FROST]["cast"]
        self.assertIsNotNone(c)
        self.assertEqual((c["left_ms"], c["total_ms"], c["target"], c["interruptible"]),
                         (0, 1500, {"id": "99", "name": "Brute"}, False))

    def test_its_own_look_is_never_used_for_itself(self):
        """Even if its own look listed itself casting, only the others' looks count (and it is not in its seen_by)."""
        looks = {TANK: look([0, 0, 0]), HEAL: look([2.5, 0, 0], [casting("2137", HEAL, [2.5, 0, 0], HEAL_CAST)]),
                 FROST: look([400, 0, 0])}
        h = self.rec(looks, {HEAL: 1.0})["members"][HEAL]
        self.assertEqual((h["cast"], h["cast_seen"], h["seen_by"]), (None, False, []))

    def test_a_target_you_is_the_viewer_and_a_failed_look_counts_for_nothing(self):
        on_tank = dict(HEAL_CAST, target={"id": "2136", "name": "you"})
        looks = {TANK: look([0, 0, 0], [casting("2137", HEAL, [2.5, 0, 0], on_tank)]),
                 HEAL: {"_error": "timeout"},
                 FROST: {"_error": "timeout", "self": {"level": 22}, "entities": [
                     casting("2137", HEAL, [2.5, 0, 0], dict(HEAL_CAST, left_ms=5))]}}
        r = self.rec(looks, {TANK: 1.0, FROST: 9.0})
        h = r["members"][HEAL]
        self.assertEqual(h["cast"]["target"], {"id": "2136", "name": TANK})
        self.assertEqual((h["cast"]["viewer"], h["cast"]["left_ms"]), (TANK, 1770), "Owenfrost's look failed")
        self.assertFalse(h["ok"], "its own read failed: the others still see its bar, like seen_by / target")

    def test_mobs_keep_their_cast_shape(self):
        """Add-only: the mobs' cast is as before (no total_ms, viewer, read_ts)."""
        e = mob("C", [3, 0, 0], 3.0)
        e["cast"] = dict(HEAL_CAST, name="Shadow Bolt", spell_id=686)
        r = self.rec({TANK: look([0, 0, 0], [e]), HEAL: look([0, 0, 0]), FROST: look([0, 0, 0])}, {TANK: 1.0})
        self.assertEqual(set(r["mobs"][0]["cast"]),
                         {"spell_id", "name", "target", "target_pos", "left_ms", "channel", "interruptible"})
