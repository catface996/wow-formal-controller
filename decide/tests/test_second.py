"""A second action in the same round (decide/pairing.py, user 2026-12-06: "如果来的及做两个，可以考虑做两个";
"不是所有角色在1s内都可以做两个动作"; "所以要根据角色，以及决策出的技能，来判断要不要做两个"), with the fixes of
reviews/review-second-action-20261206.md. Run from the project root:
    python -m unittest discover -s decide/tests -t ."""
import copy
import json
import unittest
from unittest import mock

from decide import pairing
from decide.tests.party import IDS, Party, mob
from decide.tests.test_travel import Walk

BOOK = {"Heal": {"name": "Heal", "id": 2054}, "Renew": {"name": "Renew", "id": 6074},
        "Taunt": {"name": "Taunt", "id": 355}, "Sinister Strike": {"name": "Sinister Strike", "id": 1758},
        "Seal of Righteousness": {"name": "Seal of Righteousness", "id": 20287},
        "Judgement": {"name": "Judgement", "id": 20271},
        "Frost Nova": {"name": "Frost Nova", "id": 122}, "Mystery Bolt": {"name": "Mystery Bolt", "id": 9}}
CAST_S = {"Mystery Bolt": 2.0}
ON = {n: {"second_action": True} for n in IDS}


def book(spell):
    return BOOK.get(spell) or next((e for e in BOOK.values() if e["id"] == spell), None)


def cast_time(c, e):
    return CAST_S.get(e["name"], 0.0)


def ok(**kw):
    return {"ok": True, **kw}


def allowed(first, second, result=None, gcd_s=1.5):
    return pairing.allowed(first, ok() if result is None else result, second, None, book=book, cast_time=cast_time,
                           gcd_s=gcd_s)


ATTACK = {"do": "attack", "target": "A", "why": "lock A"}
MOVE = {"do": "move", "pos": [1.0, 2.0, 0.0], "why": "safe spot"}
FOLLOW = {"do": "follow", "target": "2136"}


def cast(spell, **kw):
    return {"do": "cast", "spell": spell, "target": "A", **kw}


class Pairs(unittest.TestCase):
    """What the role and the spells allow (pairing.allowed)."""

    def test_allowed(self):
        for first, second in [(cast("Renew"), MOVE), (cast("Frost Nova"), MOVE), (cast("Renew"), FOLLOW),
                              (cast("Seal of Righteousness"), ATTACK), (cast("Taunt"), ATTACK),
                              (ATTACK, cast("Judgement")), (MOVE, cast("Renew")), (FOLLOW, cast("Renew"))]:
            self.assertEqual(allowed(first, second), (True, None), (first, second))

    def test_refused(self):
        for first, second, why in [
                (ATTACK, None, "nothing"),
                (cast("Taunt"), cast("Sinister Strike"), "two_spells"),          # one global cooldown
                (cast("Heal"), MOVE, "cast_bar"),                                  # a move breaks the bar
                (cast("Mystery Bolt"), ATTACK, "cast_bar"),                        # the tree's own cast time
                (MOVE, cast("Heal"), "moving_breaks_cast_bar"),
                (MOVE, cast("Renew", fallback=[{"spell": "Heal"}]), "moving_breaks_cast_bar"),   # its fallback too
                (FOLLOW, cast("Mystery Bolt"), "moving_breaks_cast_bar"),
                ({"do": "stop_follow"}, cast("Heal"), "moving_breaks_cast_bar"),   # review item 3: not verified
                (ATTACK, cast("Heal"), "moving_breaks_cast_bar"),                  # review item 9
                (MOVE, cast("Ice Lance"), "moving_breaks_cast_bar"),               # review item 8: not in the book
                (ATTACK, {"do": "stop_follow"}, "two_movements"),
                (FOLLOW, {"do": "stop_follow"}, "two_movements"),
                (MOVE, dict(MOVE, why="again"), "repeat"),
                ({"do": "use_item", "item": "Water"}, MOVE, "other")]:
            self.assertEqual(allowed(first, second), (False, why), (first, second))

    def test_a_one_round_global_cooldown_casts_nothing_second(self):
        """Review item 1: tank / rogue (shared.gcd_s 0.8): a spell in the second slot pushed the next round's Taunt /
        Kick; an instant first and a move / attack second still go."""
        self.assertEqual(allowed(ATTACK, cast("Sinister Strike"), gcd_s=0.8), (False, "short_gcd"))
        self.assertEqual(allowed(ATTACK, cast("Taunt"), gcd_s=0.8), (False, "short_gcd"))
        self.assertEqual(allowed(cast("Taunt"), ATTACK, gcd_s=0.8), (True, None))
        self.assertEqual(allowed(ATTACK, cast("Judgement"), gcd_s=1.5), (True, None))

    def test_the_batch_1_chains_pair_as_before(self):
        """Supervisor msg_01d4ec619ba4 batch 1: the tank's Taunt -> Sunder Armor -> Heroic Strike and the rogue's
        Kick -> Kidney Shot -> Gouge are instants: never in the second slot (short_gcd), and a move / attack after one
        that went still pairs; a fallback list that gains a cast-bar spell after a move is still refused."""
        bk = dict(BOOK, **{n: {"name": n, "id": i} for n, i in (("Sunder Armor", 8380), ("Heroic Strike", 11564),
                                                                ("Kick", 1767), ("Kidney Shot", 408), ("Gouge", 8629))})

        def pair(first, second, result=None, gcd_s=0.8):
            return pairing.allowed(first, ok() if result is None else result, second, None,
                                   book=lambda s: bk.get(s) or next((e for e in bk.values() if e["id"] == s), None),
                                   cast_time=cast_time, gcd_s=gcd_s)
        taunt = cast("Taunt", fallback=[{"spell": "Sunder Armor", "target": "A"}, {"spell": "Heroic Strike", "target": "A"}])
        kick = cast("Kick", fallback=[{"spell": "Kidney Shot", "target": "A"}, {"spell": "Gouge", "target": "A"}])
        self.assertEqual(pair(ATTACK, taunt), (False, "short_gcd"))
        self.assertEqual(pair(ATTACK, kick), (False, "short_gcd"))
        self.assertEqual(pair(taunt, ATTACK, result=ok(spell_id=8380)), (True, None), "Sunder Armor went: an instant")
        self.assertEqual(pair(kick, MOVE, result=ok(spell_id=408)), (True, None), "Kidney Shot went: an instant")
        self.assertEqual(pair(MOVE, cast("Renew", fallback=[{"spell": "Kidney Shot"}, {"spell": "Heal"}]), gcd_s=1.5),
                         (False, "moving_breaks_cast_bar"))

    def test_the_first_must_be_accepted(self):
        self.assertEqual(allowed(ATTACK, cast("Judgement"), result={"ok": False, "error": "x"}), (False, "first_failed"))
        self.assertEqual(allowed(ATTACK, cast("Judgement"), result={"ok": None, "dry_run": True}), (True, None))

    def test_the_cast_that_was_taken_counts_not_the_one_asked_for(self):
        # Renew asked, Heal (its fallback) taken: a cast bar runs now; also in a dry run (review item 7)
        self.assertEqual(allowed(cast("Renew", fallback=[{"spell": "Heal"}]), MOVE, result=ok(spell_id=2054)),
                         (False, "cast_bar"))
        self.assertEqual(allowed(cast("Renew", fallback=[{"spell": "Heal"}]), MOVE,
                                 result={"ok": None, "dry_run": True, "args": {"spell": 2054}}), (False, "cast_bar"))

    def test_role_switch(self):
        self.assertFalse(pairing.enabled({}))
        self.assertFalse(pairing.enabled(None))
        self.assertTrue(pairing.enabled({"second_action": True}))


def paladin_assists(on):
    """The tank holds A; the paladin, 3 yd behind, joins in. -> the party, the paladin's decisions of 4 rounds."""
    p = Party(gcd_s=1.5, call_dt=0.09)
    if on:
        p.settings = ON
    for n in p.guards:
        p.set(n, pos=(-15, 0, 0) if n in ("Owenheal", "Owenfrost") else (-3, 0, 0))
    p.set("Owentank", pos=(0, 0, 0), combat=True, attackers=["A"], target="A")
    p.mobs = [mob("A", (1.5, 0, 0), "Owentank")]
    out = []
    for _ in range(4):
        out.append(p.round()["Owenlight"])
        for n, g in p.guards.items():
            if g.memory.get("attacking"):
                p.set(n, target=g.memory["attacking"], combat=True)
    return p, out


def tank_takes_back(on, dt=1.05):
    """A hits the healer next to the tank (review item 1): the tank attacks it, then taunts it."""
    p = Party(who=("Owentank",), gcd_s=1.0, call_dt=0.09)
    if on:
        p.settings = ON
    p.set("Owentank", pos=(0, 0, 0), combat=True)
    p.set("Owenheal", pos=(2, 0, 0), combat=True, attackers=["A"])
    p.mobs = [mob("A", (1.5, 1.0, 0), "Owenheal")]
    out = []
    for _ in range(3):
        out.append(p.round(dt=dt)["Owentank"])
        if p.guards["Owentank"].memory.get("attacking"):
            p.set("Owentank", target="A")
    return out


class Live(unittest.TestCase):
    def test_attack_and_judgement_in_one_round(self):
        p, out = paladin_assists(on=True)
        pairs = [d for d in out if d["second"]]
        self.assertTrue(pairs, [(d["action"], d["by"]) for d in out])
        d = pairs[0]
        self.assertEqual((d["action"]["do"], d["second"]["action"]["do"]), ("attack", "cast"))
        self.assertEqual([c[1] for c in d["sent"]], ["attack", "cast"], "both sent, the attack first")
        self.assertTrue(d["second"]["result"]["ok"])

    def test_off_one_action_as_before(self):
        p, out = paladin_assists(on=False)
        self.assertTrue(all(d["second"] is None and len(d["sent"]) <= 1 for d in out))

    def test_the_tanks_taunt_is_not_pushed_back(self):
        """Review item 1, the clock moving 0.09 s a call: with the old pairing the second slot took Sunder Armor and the
        next round's Taunt met the server's 1 s cooldown (refused); now the tank's rounds are those without it."""
        for dt in (0.95, 1.05):
            got = {on: [((d["action"] or {}).get("spell"), (d["result"] or {}).get("ok"), d["second"])
                        for d in tank_takes_back(on, dt)] for on in (False, True)}
            self.assertEqual(got[True], got[False], dt)
            self.assertEqual(got[True][1][:2], ("Taunt", True), dt)

    def test_a_dead_mob_stays_dead_in_the_second_pass(self):
        """Review item 2: B at 1 yd, which the server called dead (memory["dead"]: a mob read with hp 0 is alive since
        Supervisor msg_a988fd77cfd8 F1), is still among the healer's attackers; the first pass leaves it out (and edits
        its data doing so); the second pass gets the data as it came, leaves it out too: no walk to a safe spot for a
        dead mob."""
        p = Party(who=("Owenheal",), gcd_s=1.5, call_dt=0.09)
        p.settings = ON
        p.walked("Owenheal", [(-8, 0, 0), (-4, 0, 0)])
        p.set("Owentank", pos=(5, 0, 0), combat=True, hp=85, target="A")
        p.set("Owenheal", pos=(0, 0, 0), combat=True, attackers=["B"])
        p.mobs = [mob("A", (6, 0, 0), "Owentank"), mob("B", (1, 0, 0), "Owenheal")]
        p.guards["Owenheal"].memory["dead"] = {"B": p.now[0] - 1.0}   # "ERR target is already dead" a second ago
        d = p.round()["Owenheal"]
        self.assertEqual(d["action"]["spell"], 6074)
        self.assertIsNone(d["second"], d["second"])

    def test_one_reading_a_round_for_the_walk_tracker(self):
        """Review item 4: the second pass has the round's decision time, so walk_state keeps one reading a round (two
        made "stuck" one round early)."""
        w = Walk()
        w.p.settings = ON
        w.p.guards["Owenheal"].memory["follow"] = None
        seconds = 0
        for _ in range(4):
            res = w.chased(hp=60, Owenlight={"hp": 70}, Owenfrost={"hp": 70}, Owenblade={"hp": 70})
            seconds += res["Owenheal"]["second"] is not None
            times = [t for t, _ in w.p.guards["Owenheal"].memory["walk_track"]]
            self.assertEqual(times, sorted(set(times)))
        self.assertGreater(seconds, 0, "a Shield / Renew and a follow in one round")

    def test_the_next_round_learns_the_second_action(self):
        """Every tree learns an action once, by its time: the second gets a later one than the first, so its global
        cooldown is known next round (without it the paladin's memory would show only the attack)."""
        p = Party(gcd_s=1.5, call_dt=0.09)
        p.settings = ON
        for n in p.guards:
            p.set(n, pos=(-15, 0, 0) if n in ("Owenheal", "Owenfrost") else (-3, 0, 0))
        p.set("Owentank", pos=(0, 0, 0), combat=True, attackers=["A"], target="A")
        p.mobs = [mob("A", (1.5, 0, 0), "Owentank")]
        g = p.guards["Owenlight"]
        for _ in range(6):
            d = p.round()["Owenlight"]
            if d["second"]:
                break
        self.assertTrue(d["second"] and d["second"]["action"]["do"] == "cast", d)
        t2 = g.last["t"]
        self.assertGreater(t2, d["ts"])
        p.round()
        self.assertAlmostEqual(g.memory["gcd_until"], t2 + 1.5, places=3)

    def test_a_second_decision_not_sent_leaves_no_trace(self):
        """The healer starts a cast bar (Heal on the tank at 40 %): nothing more this round, and its memory is what it
        would be without the second pass."""
        mem = {}
        for on in (False, True):
            p = Party(who=("Owenheal",), gcd_s=1.5)
            if on:
                p.settings = ON
            p.set("Owentank", pos=(5, 0, 0), combat=True, hp=40, target="A", attackers=["A"])
            p.set("Owenheal", pos=(-10, 0, 0), combat=True)
            p.mobs = [mob("A", (6, 0, 0), "Owentank")]
            d = p.round()["Owenheal"]
            self.assertEqual(d["action"]["do"], "cast")
            self.assertIsNone(d["second"])
            g = p.guards["Owenheal"]
            mem[on] = copy.deepcopy(g.memory)
            if on:   # the second pass ran (the tree learned the cast bar and held), and was dropped
                self.assertEqual(g.stats["second_skip"], {"nothing": 1})
        self.assertEqual(mem[True], mem[False])

    def test_a_second_pass_that_raises_leaves_the_first_action(self):
        """Review item 11: the round's record and the first action's line stay, the memory is put back."""
        mem = {}
        for on in (False, True):
            p = Party(who=("Owenheal",), gcd_s=1.5)
            if on:
                p.settings = ON
            p.set("Owentank", pos=(5, 0, 0), combat=True, hp=40, target="A", attackers=["A"])
            p.set("Owenheal", pos=(-10, 0, 0), combat=True)
            p.mobs = [mob("A", (6, 0, 0), "Owentank")]
            with mock.patch("decide.runner.pairing.allowed", side_effect=RuntimeError("boom")):
                d = p.round()["Owenheal"]
            self.assertEqual((d["action"]["do"], d["second"]), ("cast", None))
            g = p.guards["Owenheal"]
            mem[on] = copy.deepcopy(g.memory)
            if on:
                self.assertEqual(g.stats["second_skip"], {"error": 1})
                self.assertTrue(any(e.get("node") == "second_pass" for e in d["errors"]), d["errors"])
                lines = [json.loads(x) for x in g.log_path.read_text(encoding="utf-8").splitlines()]
                self.assertTrue(any("action" in x for x in lines))
        self.assertEqual(mem[True], mem[False])

    def test_logged_as_its_own_action_line(self):
        p, out = paladin_assists(on=True)
        g = p.guards["Owenlight"]
        g.summary(force=True)
        lines = [json.loads(x) for x in g.log_path.read_text(encoding="utf-8").splitlines()]
        acts = [x for x in lines if "action" in x]
        k = next(i for i, x in enumerate(acts) if x.get("second"))
        self.assertEqual((acts[k - 1]["action"]["do"], acts[k]["action"]["do"]), ("attack", "cast"))
        self.assertEqual(acts[k]["after"], acts[k - 1]["by"])
        summ = [x["summary"] for x in lines if "summary" in x][-1]
        self.assertGreaterEqual(summ["second"], 1)


if __name__ == "__main__":
    unittest.main()
