"""lootplus.config: defaults, bad values, the off < dryrun < live composition, the irreversible-ops cap
(Supervisor msg_3df0b54b540b) and the clearing's part and keys gone (loot+ never destroys an item: Supervisor
msg_6391c15f140f). python -m unittest discover -s lootplus/tests -t ."""
import json
import tempfile
import unittest
from pathlib import Path

from lootplus import config


class Defaults(unittest.TestCase):
    def test_defaults_are_appendix_b(self):
        c, bad = config.parse({})
        self.assertEqual(bad, [])
        self.assertEqual(c["mode"], "off")
        self.assertEqual(c["parts"], {"loot": "live", "gear": "dryrun"})
        self.assertFalse(c["auto"] or c["longmove_delegate"] or c["set_loot_method"] or c["roll_answer"])
        for k, v in {"calm_s": 5, "loot_yd": 30, "walk_yd": 30, "max_dz_yd": 5, "enemy_yd": 20,
                     "enemy_retreat_yd": 40, "line_yd": 12, "reach_yd": 4, "resend_s": 3, "corpse_s": 12,
                     "run_max_s": 60, "min_free": 2, "drink_wait_s": 20, "yield_s": 30, "hand_yield_s": 120,
                     "hold_max_s": 900, "min_gain": 0.5, "escort_yd": 4, "tie_pct": 10, "escort_step_yd": 10,
                     "tick_budget_s": 1.5, "corpse_wait_s": 5, "quests_max_age_s": 1200,
                     "bags_max_age_s": 300}.items():
            self.assertEqual(c[k], v, k)
        for old in ("valuable_copper", "clear_inputs_max_age_s"):   # 12.4: appendix B's names
            self.assertNotIn(old, c)
        self.assertIn("unknown key valuable_copper", config.parse({"valuable_copper": 100})[1])
        for gone in config.REMOVED_KEYS:             # msg_6391c15f140f: the clearing's keys
            self.assertNotIn(gone, c)
        self.assertNotIn("min_gain_bop", c)          # review item 8: bind on pickup is > 0, min_gain is not for it
        self.assertTrue(c["stat_profiles"].endswith("stat_profiles.json"))

    def test_package_config_json_is_never_live(self):
        """The shipped lootplus/config.json: off, or dryrun once phase 1a runs on the live party (Supervisor
        msg_2aae0b91473f: zero calls); never live, nothing automatic, no hand-off from longmove, no loot method or
        roll answers, until the Supervisor turns them on for phase 1b and later. The file alone: a machine turns live on
        in its own git-ignored config.local.json (wow commander 2026-12-12), which is not shipped."""
        import json as _json
        c, bad = config.parse(_json.loads(config.CONFIG.read_text(encoding="utf-8")))
        self.assertEqual(bad, [])
        self.assertIn(c["mode"], ("off", "dryrun"))
        self.assertEqual((c["auto"], c["longmove_delegate"], c["set_loot_method"], c["roll_answer"]),
                         (False, False, False, False))
        self.assertEqual(c["loot_method"], {"continent": "free_for_all", "instance": "master"},
                         "12.6: FFA in the open world, master loot in instances (wow-loot-method-free-for-all)")
        self.assertEqual(c["master_looter"], "Owentank", "review-lootplus-1b item 2: master loot's first looter")

    def test_master_looter(self):
        """review-lootplus-1b item 2: master loot's first looter from the config, default Owentank; a name that is
        no non-empty string keeps the default and is reported."""
        c, bad = config.parse({})
        self.assertEqual((c["master_looter"], bad), ("Owentank", []))
        c, bad = config.parse({"master_looter": " Owenlight "})
        self.assertEqual((c["master_looter"], bad), ("Owenlight", []))
        for raw in ("", "  ", None, 3, ["Owenlight"]):
            c, bad = config.parse({"master_looter": raw})
            self.assertEqual((c["master_looter"], bad), ("Owentank", [f"bad value for master_looter: {raw!r}"]), raw)

    def test_loot_method(self):
        """12.6 (Supervisor msg_bba252347100): the party's loot method from the config, by the main's map."""
        c, bad = config.parse({})
        self.assertEqual((c["loot_method"], bad), ({"continent": "free_for_all", "instance": "master"}, []))
        c, bad = config.parse({"loot_method": {"continent": "round_robin"}})
        self.assertEqual((c["loot_method"], bad), ({"continent": "round_robin", "instance": "master"}, []))
        for raw in ("master", {"continent": "ffa"}, {"instance": None}, {"city": "master"}):
            c, bad = config.parse({"loot_method": raw})
            self.assertEqual(c["loot_method"], {"continent": "free_for_all", "instance": "master"}, raw)
            self.assertEqual(len(bad), 1, raw)
        c = config.parse({"loot_method": {"continent": "group", "instance": "need_before_greed"}})[0]
        self.assertEqual([config.loot_method(c, m) for m in (0, 1, 36, None, True)],
                         [("group", "continent"), ("group", "continent"), ("need_before_greed", "instance"),
                          ("need_before_greed", "instance"), ("need_before_greed", "instance")])
        a = config.parse({})[0]
        a["loot_method"]["continent"] = "master"
        self.assertEqual(config.parse({})[0]["loot_method"]["continent"], "free_for_all", "defaults not shared")

    def test_defaults_not_shared(self):
        a, _ = config.parse({})
        a["parts"]["gear"] = "live"
        b, _ = config.parse({})
        self.assertEqual(b["parts"]["gear"], "dryrun")


class BadValues(unittest.TestCase):
    def test_bad_values_fall_back(self):
        c, bad = config.parse({"loot_yd": 999, "min_free": 1.5, "auto": "yes", "stat_profiles": "", "nope": 1,
                               "_comment": "ignored"})
        self.assertEqual(c["loot_yd"], 30)
        self.assertEqual(c["min_free"], 2)
        self.assertFalse(c["auto"])
        self.assertIn("unknown key nope", bad)
        self.assertEqual(len(bad), 5)

    def test_good_values(self):
        c, bad = config.parse({"loot_yd": 25, "min_free": 3, "auto": True, "mode": "live"})
        self.assertEqual(bad, [])
        self.assertEqual((c["loot_yd"], c["min_free"], c["auto"], c["mode"]), (25.0, 3, True, "live"))
        self.assertIsInstance(c["min_free"], int)

    def test_unknown_levels_read_as_off(self):
        c, bad = config.parse({"mode": "on", "parts": {"loot": "maybe", "gear": "live", "other": "live"}})
        self.assertEqual(c["mode"], "off")
        self.assertEqual(c["parts"]["loot"], "off")
        self.assertEqual(c["parts"]["gear"], "live")
        self.assertEqual(len(bad), 3)

    def test_not_an_object(self):
        c, bad = config.parse([1])
        self.assertEqual(c["mode"], "off")
        self.assertTrue(bad)

    def test_load_missing_and_broken(self):
        with tempfile.TemporaryDirectory() as d:
            c, bad = config.load(Path(d) / "none.json")
            self.assertEqual((c["mode"], bad), ("off", []))
            p = Path(d) / "bad.json"
            p.write_text("{", encoding="utf-8")
            c, bad = config.load(p)
            self.assertEqual(c["mode"], "off")
            self.assertEqual(len(bad), 1)
            p.write_text(json.dumps({"mode": "dryrun"}), encoding="utf-8")
            self.assertEqual(config.load(p)[0]["mode"], "dryrun")

    def test_read_tells_an_unreadable_file_from_a_missing_one(self):
        """3.5 (review-lootplus-code-20261209 item 4): read() gives None for a file that cannot be read or is no JSON
        object, so the runner keeps its last good values; a missing file is the defaults."""
        with tempfile.TemporaryDirectory() as d:
            c, bad = config.read(Path(d) / "none.json")
            self.assertEqual((c["mode"], bad), ("off", []))
            p = Path(d) / "bad.json"
            for text in ('{"mode": "li', "[1, 2]", "7"):
                p.write_text(text, encoding="utf-8")
                c, bad = config.read(p)
                self.assertEqual((c, len(bad)), (None, 1), text)
            p.write_text(json.dumps({"mode": "live"}), encoding="utf-8")
            self.assertEqual(config.read(p)[0]["mode"], "live")


class Levels(unittest.TestCase):
    def test_lower(self):
        self.assertEqual(config.lower("live", "dryrun"), "dryrun")
        self.assertEqual(config.lower("dryrun", "live"), "dryrun")
        self.assertEqual(config.lower("live", "live"), "live")
        self.assertEqual(config.lower("off", "live"), "off")
        self.assertEqual(config.lower("live", "bogus"), "off")

    def test_part_level_is_the_lower_of_mode_and_part(self):
        for mode, part, want in (("off", "live", "off"), ("dryrun", "live", "dryrun"), ("live", "live", "live"),
                                 ("live", "dryrun", "dryrun"), ("live", "off", "off")):
            c, _ = config.parse({"mode": mode, "parts": {"loot": part}})
            self.assertEqual(config.part_level(c, "loot"), want, (mode, part))
            self.assertEqual(config.effective(c, "loot"), (want, None))


class NoClearing(unittest.TestCase):
    """Supervisor msg_6391c15f140f (rule wow:team:owen-five:rule:loot-never-destroy:v1): no part, key or level turns
    a clearing on. A file that still has parts.clear or a clearing key is read as before (the other values kept),
    one problem line each says it is gone; nothing of it is used."""

    def test_the_part_and_its_keys_are_gone(self):
        self.assertEqual(config.PARTS, ("loot", "gear"))
        self.assertNotIn("clear", config.DEFAULTS["parts"])
        self.assertFalse(hasattr(config, "IRREVERSIBLE_PARTS"))
        self.assertEqual(config.NEVER_DESTROY_RULE, "wow:team:owen-five:rule:loot-never-destroy:v1")

    def test_an_old_file_reads_with_a_problem_line_each(self):
        old = {"mode": "live", "parts": {"loot": "live", "clear": "live", "gear": "dryrun"}, "destroy_max_run": 4,
               "destroy_max_day": 30, "cheap_copper": 100, "quest_fresh_s": 120, "dryrun_fresh_s": 600,
               "recheck_max_s": 1.5, "keep_ids": [1080]}
        c, bad = config.parse(old)
        self.assertEqual((c["mode"], c["parts"]), ("live", {"loot": "live", "gear": "dryrun"}))
        self.assertEqual(bad, [f"parts.clear {config.REMOVED_WHY}"] + [f"{k} {config.REMOVED_WHY}" for k in
                                                                      ("destroy_max_run", "destroy_max_day",
                                                                       "cheap_copper", "quest_fresh_s",
                                                                       "dryrun_fresh_s", "recheck_max_s", "keep_ids")])
        self.assertIn("loot 永远不销毁物品（msg_6391c15f140f）", config.REMOVED_WHY)
        self.assertFalse(any(k in c for k in config.REMOVED_KEYS))
        self.assertEqual(config.effective(c, "clear"), ("off", None), "an unknown part is off")


class IrreversibleCap(unittest.TestCase):
    """Supervisor msg_3df0b54b540b: the assignment of bind-on-pickup rare+ items stays dryrun until the iron rule
    wow:rule:irreversible-ops-human-approval:v1 changes, whatever the config says."""

    def setUp(self):
        self.live, bad = config.parse({"mode": "live", "parts": {"loot": "live", "gear": "live"}})
        self.assertEqual(bad, [])

    def test_bop_rare_assignment_live_runs_dryrun(self):
        lv, why = config.assign_level(self.live, {"irreversible": True})
        self.assertEqual((lv, why), ("dryrun", config.IRREVERSIBLE_REASON))
        self.assertEqual(config.effective(self.live, "gear", irreversible=True), ("dryrun", config.IRREVERSIBLE_REASON))

    def test_green_assignment_and_loot_are_not_capped(self):
        self.assertEqual(config.assign_level(self.live, {"irreversible": False}), ("live", None))
        self.assertEqual(config.assign_level(self.live, {}), ("live", None))
        self.assertEqual(config.effective(self.live, "loot"), ("live", None))
        self.assertEqual(config.effective(self.live, "gear"), ("live", None))

    def test_cap_only_lowers(self):
        c, _ = config.parse({"mode": "dryrun", "parts": {"gear": "live"}})
        self.assertEqual(config.effective(c, "gear", irreversible=True), ("dryrun", None))
        c, _ = config.parse({"mode": "off", "parts": {"gear": "live"}})
        self.assertEqual(config.effective(c, "gear", irreversible=True), ("off", None))

    def test_cap_is_not_a_config_key(self):
        c, bad = config.parse({"irreversible_cap": "live"})
        self.assertIn("unknown key irreversible_cap", bad)
        self.assertEqual(config.effective(self.live, "gear", irreversible=True)[0], "dryrun")


if __name__ == "__main__":
    unittest.main()
