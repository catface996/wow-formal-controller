"""gear: scoring, filters, slot comparison, cross-member suggestions, unreadable members and the read-only tool scan.
Fake replies only (shapes copied from live inventory / equipment / item_info / skills / status replies); no game
server is called. Run from the repo root: python3 -m unittest discover -s gear/tests -t ."""
import ast
import json
import tempfile
import unittest
from pathlib import Path

from gear import core

GEAR_DIR = Path(core.__file__).resolve().parent


# ---------------------------------------------------------------- fake items (item_info reply shape)

def armor(iid, name, slot, sub, armor_=0, stats=None, req=0, bind="on_equip", sell=100, **kw):
    d = {"ok": True, "id": iid, "name": name, "class": "armor", "slot": slot, "subclass_id": sub,
         "required_level": req, "bind": bind, "sell_price": sell, "quality": "uncommon", "quality_id": 2,
         "usable_by_you": True}
    if armor_:
        d["armor"] = armor_
    if stats:
        d["stats"] = [{"stat": k, "value": v} for k, v in stats.items()]
    d.update(kw)
    return d


def weapon(iid, name, slot, sub, dps, stats=None, req=0, bind="on_equip", **kw):
    d = {"ok": True, "id": iid, "name": name, "class": "weapon", "slot": slot, "subclass_id": sub, "dps": dps,
         "speed": 2.0, "damage": [{"min": 1, "max": 2, "school": "physical"}], "required_level": req, "bind": bind,
         "sell_price": 500, "quality": "uncommon", "quality_id": 2, "usable_by_you": True}
    if stats:
        d["stats"] = [{"stat": k, "value": v} for k, v in stats.items()]
    d.update(kw)
    return d


ITEMS = {i["id"]: i for i in [
    # equipped
    armor(100, "Old Mail Chest", "chest", 3, 200, {"strength": 5}),
    armor(101, "Old Ring A", "finger", 0, 0, {"strength": 10}),
    armor(102, "Old Ring B", "finger", 0, 0, {"strength": 3}),
    weapon(103, "Old Sword", "one_hand", 7, 10.0),
    armor(104, "Old Shield", "off_hand_shield", 6, 300, {"stamina": 2}, block=10),
    armor(110, "Cloth Robe", "chest", 1, 40, {"intellect": 5}),
    armor(111, "Leather Vest", "chest", 2, 90, {"agility": 4}),
    weapon(112, "Mage Staff", "two_hand", 10, 15.0, {"intellect": 8}),
    weapon(113, "Rogue Dagger", "one_hand", 15, 20.0, {"agility": 2}),
    weapon(114, "Rogue Offhand Dagger", "one_hand", 15, 12.0),
    # bag candidates
    armor(200, "Better Mail Chest", "chest", 3, 220, {"strength": 12, "stamina": 6}),
    armor(201, "Mid Ring", "finger", 0, 0, {"strength": 6}),
    armor(202, "Great Ring", "finger", 0, 0, {"strength": 12}),
    armor(203, "Leather Chest of Agility", "chest", 2, 100, {"agility": 14, "stamina": 3}),
    armor(204, "Plate Chest", "chest", 4, 400, {"strength": 15}, req=40),
    armor(205, "High Level Cloth", "chest", 1, 50, {"intellect": 20}, req=40),
    weapon(206, "Two-Hand Sword", "two_hand", 8, 30.0, {"strength": 10}, bind="on_pickup"),
    weapon(207, "Fine Sword", "one_hand", 7, 22.0, {"agility": 5}),
    armor(208, "Frost Wand Thing", "held_in_off_hand", 0, 0, {"intellect": 3},
          spells=[{"id": 7703, "name": "Increase Frost Dam 10", "trigger": "on_equip"}]),
    armor(209, "Suffix Boots", "feet", 1, 30),
    armor(210, "Warm Cloak", "back", 1, 20, {"stamina": 5}),
    armor(211, "Bound Cloth Gloves", "hands", 1, 20, {"intellect": 9}, bind="on_pickup"),
    armor(212, "Junk Mail Gloves", "hands", 3, 5, {"spirit": 1}),
    {"ok": True, "id": 300, "name": "Silk Cloth", "class": "trade_goods", "slot": "none", "subclass_id": 0,
     "required_level": 0, "bind": "none", "sell_price": 150},
]}


def bag_item(iid, slot, container="bag1", suffix=None):
    d = {"id": iid, "name": ITEMS.get(iid, {}).get("name", "x"), "count": 1, "quality": 2, "container": container,
         "slot": slot}
    if suffix:
        d["suffix"] = suffix
    return d


def eq_entry(iid, suffix=None):
    d = {"count": 1, "id": iid, "name": ITEMS[iid]["name"], "quality": 2}
    if suffix:
        d["suffix"] = suffix
    return d


def skills_reply(weapons, armor_, lines):
    out = [{"category": 6, "name": n, "value": 100, "max": 175, "id": i} for i, n in enumerate(weapons)]
    out += [{"category": 8, "name": n, "value": 1, "max": 1, "id": 400 + i} for i, n in enumerate(armor_)]
    out += [{"category": 7, "name": n, "value": 175, "max": 175, "id": 300 + i} for i, n in enumerate(lines)]
    return {"ok": True, "count": len(out), "skills": out}


SUFFIX_OWL = {"bonuses": [], "full_name": "Suffix Boots of the Owl", "id": 770, "name": "of the Owl",
              "lines": ["+7 Intellect", "+6 Spirit"],
              "stats": [{"stat": "intellect", "value": 7}, {"stat": "spirit", "value": 6}]}


class FakeClient:
    """Answers like collector.mcp.Client.call(); records every tool asked."""

    def __init__(self, replies, items=ITEMS, down=False):
        self.replies, self.items, self.down, self.calls = replies, items, down, []

    def call(self, tool, **arguments):
        self.calls.append(tool)
        if self.down:
            raise ConnectionRefusedError("[Errno 111] Connection refused")
        if tool == "item_info":
            info = self.items.get(arguments.get("item"))
            if info is None:
                raise RuntimeError(f"item_info: no such item {arguments.get('item')}")
            return info
        r = self.replies.get(tool)
        if isinstance(r, Exception):
            raise r
        return r

    def close(self):
        pass


def world():
    """Five fake members -> {name: replies}."""
    def member(level, bags, slots, skills):
        return {"status": {"level_num": level, "level": f"level {level} xp 1/2"},
                "inventory": {"slots_free": 3, "slots_total": 20, "slots_used": 17, "items": bags},
                "equipment": {"ok": True, "slots": slots, "bags": []},
                "skills": skills}
    return {
        "Owentank": member(35, [bag_item(200, 0), bag_item(201, 1), bag_item(202, 2), bag_item(204, 3),
                                bag_item(206, 4), bag_item(212, 5), bag_item(300, 6)],
                           {"chest": eq_entry(100), "finger1": eq_entry(101), "finger2": eq_entry(102),
                            "main_hand": eq_entry(103), "off_hand": eq_entry(104)},
                           skills_reply(["Swords", "Axes", "Maces", "Defense", "Dual Wield"],
                                        ["Cloth", "Leather", "Mail", "Shield"], ["Arms", "Fury", "Protection"])),
        "Owenlight": member(35, [], {"chest": eq_entry(100)},
                            skills_reply(["Maces", "Two-Handed Maces"], ["Cloth", "Leather", "Mail", "Shield"],
                                         ["Holy", "Retribution"])),
        "Owenheal": member(35, [bag_item(211, 0)], {"chest": eq_entry(110)},
                           skills_reply(["Maces", "Staves", "Wands"], ["Cloth"], ["Holy", "Discipline"])),
        "Owenfrost": member(35, [bag_item(203, 0), bag_item(205, 1), bag_item(208, 2),
                                 bag_item(209, 3, suffix=SUFFIX_OWL)],
                            {"chest": eq_entry(110), "main_hand": eq_entry(112)},
                            skills_reply(["Staves", "Wands"], ["Cloth"], ["Frost", "Fire", "Arcane"])),
        "Owenblade": member(35, [bag_item(207, 0), bag_item(210, 1)],
                            {"chest": eq_entry(111), "main_hand": eq_entry(113), "off_hand": eq_entry(114)},
                            skills_reply(["Daggers", "Maces", "Dual Wield", "Thrown"], ["Cloth", "Leather"],
                                         ["Combat", "Subtlety", "Assassination"])),
    }


NAMES = ["Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"]


def run_world(w=None, down=(), cache=None):
    w = w or world()
    clients = {}

    def factory(name):
        if name in down and down[name] == "factory":
            raise KeyError(f"wow_x is not in mcp.json")
        clients[name] = FakeClient(w[name], down=name in down)
        return clients[name]

    report = core.run(client_factory=factory, names=NAMES, cache=cache or core.ItemCache(None))
    return report, clients


def section(report, name):
    return next(s for s in report["members"] if s["name"] == name)


def member(name, cls, level=35, weapons=(), armor_=("Cloth",), equipped=None):
    return {"name": name, "class": cls, "level": level, "ok": True, "error": None, "notes": [], "bags": [],
            "equipped": equipped or {}, "weapon_skills": set(weapons), "armor_skills": set(armor_),
            "skills_from": "skills"}


# ---------------------------------------------------------------- tests

class Scoring(unittest.TestCase):
    def test_warrior_weights_stats_and_armor(self):
        pts, st = core.score("warrior", ITEMS[200], None, "chest")
        w = core.WEIGHTS["warrior"]["stats"]
        self.assertAlmostEqual(pts, round(12 * w["strength"] + 6 * w["stamina"] + 220 * w["armor"], 1))
        self.assertEqual(st, {"strength": 12, "stamina": 6, "armor": 220})

    def test_class_weights_differ(self):
        self.assertEqual(core.score("mage", ITEMS[203])[0], round(3 * core.WEIGHTS["mage"]["stats"]["stamina"], 1))
        self.assertGreater(core.score("priest", ITEMS[110])[0], core.score("warrior", ITEMS[110])[0])

    def test_weapon_dps_by_use(self):
        main, _ = core.score("warrior", ITEMS[207], None, "main_hand")
        off, _ = core.score("warrior", ITEMS[207], None, "off_hand")
        w = core.WEIGHTS["warrior"]
        self.assertAlmostEqual(main, round(22.0 * w["melee_dps"] + 5 * w["stats"]["agility"], 1))
        self.assertAlmostEqual(off, round(22.0 * w["offhand_dps"] + 5 * w["stats"]["agility"], 1))
        # a caster's staff: stats only, no melee DPS
        self.assertEqual(core.score("mage", ITEMS[112], None, "main_hand")[0], 8.0)

    def test_suffix_and_spell_bonuses(self):
        st = core.item_stats(ITEMS[209], SUFFIX_OWL)
        self.assertEqual(st, {"armor": 30, "intellect": 7, "spirit": 6})
        st = core.item_stats(ITEMS[208])
        self.assertEqual(st["spell_damage_frost"], 10)
        defense = {"bonuses": [{"skill": "defense", "type": "skill", "value": 8}], "stats": []}
        self.assertEqual(core.item_stats({"armor": 167}, defense), {"armor": 167, "defense": 8})
        self.assertEqual(core.item_stats({"spells": [{"name": "Increase Spell Dam 5", "trigger": "on_equip"},
                                                     {"name": "Increase Healing 11", "trigger": "on_equip"},
                                                     {"name": "Poison Cloud", "trigger": "chance_on_hit"}]}),
                         {"spell_damage": 5, "healing": 11})


class Filters(unittest.TestCase):
    def test_armor_type(self):
        mage = member("M", "mage", armor_=("Cloth",))
        ok, why = core.usable(mage, ITEMS[203])
        self.assertFalse(ok)
        self.assertEqual(why[0], "class")
        self.assertTrue(core.usable(mage, ITEMS[110])[0])
        # a cloak is "cloth" but any class wears it
        tank = member("T", "warrior", armor_=("Mail",))
        self.assertTrue(core.usable(tank, ITEMS[210])[0])
        # a shield needs the Shield proficiency
        self.assertFalse(core.usable(member("R", "rogue", armor_=("Cloth", "Leather")), ITEMS[104])[0])
        self.assertTrue(core.usable(member("T", "warrior", armor_=("Mail", "Shield")), ITEMS[104])[0])

    def test_plate_before_40_is_a_level_matter(self):
        ok, why = core.usable(member("T", "warrior", level=38, armor_=("Mail",)), dict(ITEMS[204], required_level=0))
        self.assertEqual((ok, why[0]), (False, "level"))
        ok, why = core.usable(member("R", "rogue", armor_=("Leather",)), dict(ITEMS[204], required_level=0))
        self.assertEqual((ok, why[0]), (False, "class"))

    def test_weapon_skill(self):
        rogue = member("R", "rogue", weapons=("Daggers",))
        ok, why = core.usable(rogue, ITEMS[207])           # swords: a rogue can learn them
        self.assertEqual((ok, why[0]), (False, "untrained"))
        priest = member("P", "priest", weapons=("Maces", "Staves"))
        ok, why = core.usable(priest, ITEMS[206])          # two-hand swords: never for a priest
        self.assertEqual((ok, why[0]), (False, "class"))
        self.assertTrue(core.usable(member("T", "warrior", weapons=("Swords",)), ITEMS[207])[0])

    def test_level(self):
        ok, why = core.usable(member("M", "mage", level=35), ITEMS[205])
        self.assertEqual((ok, why[0]), (False, "level"))
        self.assertIn("40", why[1])
        self.assertTrue(core.usable(member("M", "mage", level=40), ITEMS[205])[0])
        self.assertTrue(core.usable(member("M", "mage", level=None), ITEMS[205])[0])   # level unknown: no filter

    def test_class_rules_fallback(self):
        w, a = core.class_rule_skills("warrior", 35)
        self.assertNotIn("Plate Mail", a)
        self.assertIn("Dual Wield", w)
        self.assertIn("Plate Mail", core.class_rule_skills("paladin", 40)[1])
        self.assertEqual(core.class_rule_skills("mage", 35)[1], {"Cloth"})


class Compare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report, cls.clients = run_world()

    def test_tank_swaps_chest_and_weaker_ring(self):
        tank = section(self.report, "Owentank")
        by_slot = {tuple(r["slots"]): r for r in tank["swaps"]}
        self.assertEqual(by_slot[("chest",)]["new"], "Better Mail Chest")
        # Great Ring (12) replaces the weaker ring (Old Ring B, 3), then Mid Ring (6) has nothing weaker left:
        # Old Ring A (10) stays
        self.assertEqual(by_slot[("finger2",)]["new"], "Great Ring")
        self.assertAlmostEqual(by_slot[("finger2",)]["delta"], 9.0)
        self.assertNotIn(("finger1",), by_slot)
        self.assertIn("Mid Ring", [r["new"] for r in tank["alternates"]])

    def test_two_rings_both_better_take_both_fingers(self):
        w = world()
        w["Owentank"]["equipment"]["slots"]["finger1"] = eq_entry(102)   # both rings weak (3, 3)
        report, _ = run_world(w)
        rings = {r["slots"][0]: r["new"] for r in section(report, "Owentank")["swaps"] if r["slots"][0][:6] == "finger"}
        self.assertEqual(sorted(rings.values()), ["Great Ring", "Mid Ring"])
        self.assertEqual(set(rings), {"finger1", "finger2"})

    def test_empty_slot_counts_as_zero(self):
        mage = member("M", "mage", equipped={})
        cur = core._equipped_scores(mage, ITEMS)
        o = core.best_option(mage, ITEMS[210], None, cur)
        self.assertEqual(o[0], ("back",))
        self.assertEqual(o[2], 0.0)

    def test_two_hand_against_main_plus_off(self):
        tank = member("T", "warrior", weapons=("Two-Handed Swords", "Swords"), armor_=("Mail", "Shield"),
                      equipped={"main_hand": eq_entry(103), "off_hand": eq_entry(104)})
        cur = core._equipped_scores(tank, ITEMS)
        for _, _, e in cur.values():
            e["_slot"], e["_class"] = ITEMS[e["id"]]["slot"], ITEMS[e["id"]]["class"]
        taken, new, old, _, olds = core.best_option(tank, ITEMS[206], None, cur)
        self.assertEqual(taken, ("main_hand", "off_hand"))
        self.assertAlmostEqual(old, round(cur["main_hand"][0] + cur["off_hand"][0], 1))

    def test_one_hand_in_off_hand_needs_dual_wield_and_no_shield(self):
        blade = section(self.report, "Owenblade")
        # Fine Sword: swords untrained -> not suggested for the rogue
        self.assertEqual([r["new"] for r in blade["swaps"]], ["Warm Cloak"])
        rogue = member("R", "rogue", weapons=("Swords", "Daggers"), armor_=("Leather",),
                       equipped={"main_hand": eq_entry(113), "off_hand": eq_entry(114)})
        cur = core._equipped_scores(rogue, ITEMS)
        for _, _, e in cur.values():
            e["_slot"], e["_class"] = ITEMS[e["id"]]["slot"], ITEMS[e["id"]]["class"]
        self.assertEqual([o[0] for o in core.options(rogue, ITEMS[207], None, cur)], [("main_hand",)])
        rogue["weapon_skills"].add("Dual Wield")
        self.assertEqual([o[0] for o in core.options(rogue, ITEMS[207], None, cur)],
                         [("main_hand",), ("off_hand",)])

    def test_main_hand_two_hand_blocks_off_hand_items(self):
        frost = section(self.report, "Owenfrost")
        item = next(b for b in frost["bag_items"] if b["id"] == 208)
        self.assertFalse(item["for"]["Owenfrost"]["usable"])
        self.assertEqual(item["for"]["Owenfrost"]["reason_kind"], "slot")

    def test_cross_member_suggestion(self):
        # Owenfrost's leather chest is the rogue's upgrade; it is bind-on-equip, so it can be handed over
        blade = section(self.report, "Owenblade")
        mates = [(r["new"], r["holder"]) for r in blade["from_mates"]]
        self.assertIn(("Leather Chest of Agility", "Owenfrost"), mates)
        frost = section(self.report, "Owenfrost")
        chest = next(b for b in frost["bag_items"] if b["id"] == 203)
        self.assertTrue(chest["for"]["Owenblade"]["upgrade"])
        self.assertFalse(chest["for"]["Owenfrost"]["usable"])    # cloth wearer
        text = core.format_text(self.report)
        self.assertIn("Leather Chest of Agility（bag1:0）→ 对 Owenblade", text)

    def test_bind_on_pickup_stays_with_holder(self):
        # Owenheal's bound gloves would also be good for Owenfrost, but they cannot be traded
        heal = section(self.report, "Owenheal")
        gloves = next(b for b in heal["bag_items"] if b["id"] == 211)
        self.assertEqual(set(gloves["for"]), {"Owenheal"})
        self.assertEqual([r["new"] for r in heal["swaps"]], ["Bound Cloth Gloves"])
        self.assertNotIn("Bound Cloth Gloves", [r["new"] for r in section(self.report, "Owenfrost")["from_mates"]])

    def test_sellable_and_level_locked(self):
        sell = {s["name"]: s for s in self.report["sellable"]}
        self.assertEqual(sell["Two-Hand Sword"]["why"], "无人可用")          # bound, the tank has no 2H swords
        self.assertEqual(sell["Junk Mail Gloves"]["why"], "对谁都不是升级")
        self.assertNotIn("Silk Cloth", sell)                                 # not gear
        self.assertNotIn("Better Mail Chest", sell)
        locked = {s["name"]: s["members"] for s in self.report["level_locked"]}
        self.assertIn("High Level Cloth", locked)
        self.assertIn("Owenfrost", locked["High Level Cloth"])
        self.assertIn("Plate Chest", locked)
        self.assertNotIn("High Level Cloth", sell)

    def test_only_read_tools_are_called(self):
        for c in self.clients.values():
            self.assertLessEqual(set(c.calls), core.ALLOWED_TOOLS)

    def test_text_and_json(self):
        text = core.format_text(self.report)
        self.assertIn("== Owentank（战士 35级）==", text)
        self.assertIn("Old Ring B → Great Ring  分差 +9", text)
        self.assertIn("== 可卖", text)
        json.loads(core.to_json(self.report))
        only = core.format_text(self.report, only="Owenblade")
        self.assertNotIn("Owentank（", only)


class Unreachable(unittest.TestCase):
    def test_one_member_down_others_go_on(self):
        report, clients = run_world(down={"Owenheal": "call", "Owenlight": "factory"})
        self.assertEqual({u["name"] for u in report["unreadable"]}, {"Owenheal", "Owenlight"})
        self.assertEqual({s["name"] for s in report["members"]}, {"Owentank", "Owenfrost", "Owenblade"})
        self.assertEqual(clients["Owenheal"].calls, ["inventory"])   # a dead server is not asked again
        text = core.format_text(report)
        self.assertIn("Owenheal：无法读取", text)
        self.assertIn("Connection refused", text)
        self.assertIn("Owenlight：无法读取", text)
        # the others still get their swaps
        self.assertTrue(section(report, "Owentank")["swaps"])

    def test_failed_skills_and_status_fall_back(self):
        w = world()
        w["Owenfrost"]["skills"] = RuntimeError("skills: timeout")
        w["Owenfrost"]["status"] = RuntimeError("status: timeout")
        report, _ = run_world(w)
        frost = section(report, "Owenfrost")
        self.assertIsNone(frost["level"])
        self.assertEqual(frost["skills_from"], "class_rules")
        self.assertTrue(any("技能未读到" in n for n in frost["notes"]))

    def test_item_info_failure_skips_slot(self):
        items = dict(ITEMS)
        del items[100]   # the tank's chest is unknown
        tank = member("Owentank", "warrior", armor_=("Mail",), equipped={"chest": eq_entry(100)})
        tank["bags"] = [bag_item(200, 0)]
        report = core.analyze([tank], items)
        self.assertEqual(section(report, "Owentank")["swaps"], [])
        self.assertTrue(any("资料缺失" in n for n in section(report, "Owentank")["notes"]))


class Cache(unittest.TestCase):
    def test_cache_round_trip_and_gitignore(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "gear" / "items.json"
            c = core.ItemCache(path)
            c.put(200, ITEMS[200])
            c.put(1, {"ok": False})      # a bad reply is not kept
            c.save()
            self.assertEqual((path.parent / ".gitignore").read_text(), "*\n")
            again = core.ItemCache(path)
            self.assertEqual(set(again.items), {200})
            # a second run asks item_info only for what the cache lacks
            report, clients = run_world(cache=again)
            asked = sum(c.calls.count("item_info") for c in clients.values())
            seen = set()
            for rep in world().values():
                seen |= {i["id"] for i in rep["inventory"]["items"]}
                seen |= {e["id"] for e in rep["equipment"]["slots"].values()}
            self.assertEqual(asked, len(seen - {200}))


class ReadOnly(unittest.TestCase):
    """Fails when the gear package could call any tool but the read ones."""
    FORBIDDEN = {"equip", "unequip", "sell", "destroy_item", "move_item", "delete_character", "create_character",
                 "recall_to_start", "use_item", "buy", "loot", "trade"}

    def sources(self):
        files = [p for p in GEAR_DIR.rglob("*.py") if "tests" not in p.relative_to(GEAR_DIR).parts]
        self.assertTrue(files)
        return {p: p.read_text(encoding="utf-8") for p in files}

    def test_allowlist_is_the_read_tools(self):
        self.assertEqual(core.ALLOWED_TOOLS, {"inventory", "equipment", "item_info", "skills", "status"})

    def test_every_call_names_a_read_tool(self):
        for path, src in self.sources().items():
            for node in ast.walk(ast.parse(src)):
                if not isinstance(node, ast.Call):
                    continue
                f = node.func
                fname = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
                if fname == "call":
                    # the one generic .call( is inside _call, behind the allowlist check
                    arg = node.args[0] if node.args else None
                    if isinstance(arg, ast.Constant):
                        self.assertIn(arg.value, core.ALLOWED_TOOLS, f"{path.name}:{node.lineno}")
                    else:
                        self.assertIsInstance(arg, ast.Name, f"{path.name}:{node.lineno}")
                        self.assertEqual(arg.id, "tool", f"{path.name}:{node.lineno}")
                        fn = self._enclosing(src, node)
                        self.assertEqual(fn, "_call", f"{path.name}:{node.lineno}: .call( outside _call")
                if fname == "_call":
                    tool = node.args[1] if len(node.args) > 1 else None
                    if isinstance(tool, ast.Constant):
                        self.assertIn(tool.value, core.ALLOWED_TOOLS, f"{path.name}:{node.lineno}")
                    else:   # a loop variable: every literal of the loop must be a read tool
                        self.assertIsInstance(tool, ast.Name, f"{path.name}:{node.lineno}")

    def test_loop_tools_are_read_tools(self):
        # read_member's loop: for tool in ("inventory", ...)
        for path, src in self.sources().items():
            for node in ast.walk(ast.parse(src)):
                if isinstance(node, ast.For) and isinstance(node.target, ast.Name) and node.target.id == "tool":
                    self.assertIsInstance(node.iter, ast.Tuple)
                    for el in node.iter.elts:
                        self.assertIn(el.value, core.ALLOWED_TOOLS, f"{path.name}:{node.lineno}")

    def test_no_state_changing_tool_name_in_source(self):
        for path, src in self.sources().items():
            for node in ast.walk(ast.parse(src)):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    self.assertNotIn(node.value, self.FORBIDDEN, f"{path.name}:{node.lineno}")

    def test_call_guard_refuses_other_tools(self):
        c = FakeClient({})
        with self.assertRaises(ValueError):
            core._call(c, "equip", item=1)
        self.assertEqual(c.calls, [])

    @staticmethod
    def _enclosing(src, target):
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.FunctionDef):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Call) and sub.lineno == target.lineno \
                            and sub.col_offset == target.col_offset:
                        return node.name
        return None


if __name__ == "__main__":
    unittest.main()
