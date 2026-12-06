"""A second action in the same round (decide/pairing.py, user 2026-12-06: "如果来的及做两个，可以考虑做两个";
"不是所有角色在1s内都可以做两个动作"; "所以要根据角色，以及决策出的技能，来判断要不要做两个"). Run from the project root:
    python -m unittest discover -s decide/tests -t ."""
import copy
import json
import unittest

from decide import pairing
from decide.tests.party import Party, mob

BOOK = {"Heal": {"name": "Heal", "id": 2054}, "Renew": {"name": "Renew", "id": 6074},
        "Taunt": {"name": "Taunt", "id": 355}, "Sinister Strike": {"name": "Sinister Strike", "id": 1758},
        "Seal of Righteousness": {"name": "Seal of Righteousness", "id": 20287},
        "Frost Nova": {"name": "Frost Nova", "id": 122}, "Mystery Bolt": {"name": "Mystery Bolt", "id": 9}}
CAST_S = {"Mystery Bolt": 2.0}


def book(spell):
    return BOOK.get(spell) or next((e for e in BOOK.values() if e["id"] == spell), None)


def cast_time(c, e):
    return CAST_S.get(e["name"], 0.0)


def ok(**kw):
    return {"ok": True, **kw}


def allowed(first, second, result=None):
    return pairing.allowed(first, ok() if result is None else result, second, None, book=book, cast_time=cast_time)


ATTACK = {"do": "attack", "target": "A", "why": "lock A"}
MOVE = {"do": "move", "pos": [1.0, 2.0, 0.0], "why": "safe spot"}


def cast(spell, **kw):
    return {"do": "cast", "spell": spell, "target": "A", **kw}


class Pairs(unittest.TestCase):
    """What the role's spells allow (pairing.allowed)."""

    def test_allowed(self):
        for first, second in [(ATTACK, cast("Taunt")), (ATTACK, cast("Sinister Strike")),
                              (ATTACK, cast("Seal of Righteousness")), ({"do": "stop_follow"}, cast("Heal")),
                              (MOVE, cast("Renew")), (MOVE, cast("Frost Nova")), (cast("Renew"), MOVE),
                              (cast("Taunt"), ATTACK), ({"do": "follow", "target": "2136"}, cast("Renew"))]:
            self.assertEqual(allowed(first, second), (True, None), (first, second))

    def test_refused(self):
        for first, second, why in [
                (ATTACK, None, "nothing"),
                (cast("Taunt"), cast("Sinister Strike"), "two_spells"),          # one global cooldown
                (cast("Heal"), MOVE, "cast_bar"),                                  # a move breaks the bar
                (cast("Mystery Bolt"), ATTACK, "cast_bar"),                        # the tree's own cast time
                (MOVE, cast("Heal"), "moving_breaks_cast_bar"),
                (MOVE, cast("Renew", fallback=[{"spell": "Heal"}]), "moving_breaks_cast_bar"),   # its fallback too
                ({"do": "follow", "target": "2136"}, cast("Mystery Bolt"), "moving_breaks_cast_bar"),
                (ATTACK, {"do": "stop_follow"}, "two_movements"),
                ({"do": "follow", "target": "2136"}, {"do": "stop_follow"}, "two_movements"),
                (MOVE, dict(MOVE, why="again"), "repeat"),
                ({"do": "use_item", "item": "Water"}, MOVE, "other")]:
            self.assertEqual(allowed(first, second), (False, why), (first, second))

    def test_the_first_must_be_accepted(self):
        self.assertEqual(allowed(ATTACK, cast("Taunt"), result={"ok": False, "error": "x"}), (False, "first_failed"))
        self.assertEqual(allowed(ATTACK, cast("Taunt"), result={"ok": None, "dry_run": True}), (True, None))

    def test_the_cast_that_was_taken_counts_not_the_one_asked_for(self):
        # Renew asked, Heal (its fallback) taken: a cast bar runs now
        self.assertEqual(allowed(cast("Renew", fallback=[{"spell": "Heal"}]), MOVE, result=ok(spell_id=2054)),
                         (False, "cast_bar"))

    def test_role_switch(self):
        self.assertFalse(pairing.enabled({}))
        self.assertFalse(pairing.enabled(None))
        self.assertTrue(pairing.enabled({"second_action": True}))


def fight_start(on):
    """The tank is hit by A next to it; the others stand back. -> the party, round 1's decisions."""
    p = Party(gcd_s=1.5)
    if on:
        p.settings = {n: {"second_action": True} for n in p.guards}
    for n in p.guards:
        p.set(n, pos=(-15, 0, 0) if n in ("Owenheal", "Owenfrost") else (-3, 0, 0))
    p.set("Owentank", pos=(0, 0, 0), combat=True, attackers=["A"])
    p.mobs = [mob("A", (1.5, 0, 0), "Owentank")]
    return p, p.round()


class Live(unittest.TestCase):
    def test_attack_and_an_instant_in_one_round(self):
        p, res = fight_start(on=True)
        d = res["Owentank"]
        self.assertEqual(d["action"]["do"], "attack")
        self.assertEqual(d["second"]["action"]["do"], "cast", d["second"])
        self.assertEqual([c[1] for c in d["sent"]], ["attack", "cast"], "both sent, the attack first")
        self.assertTrue(d["second"]["result"]["ok"])

    def test_off_one_action_as_before(self):
        p, res = fight_start(on=False)
        d = res["Owentank"]
        self.assertEqual(([c[1] for c in d["sent"]], d["second"]), (["attack"], None))

    def test_the_next_round_learns_the_second_action(self):
        """Every tree learns an action once, by its time: the second gets a later one than the first, so its global
        cooldown is known next round (without it the tank's memory would show only the attack)."""
        p, res = fight_start(on=True)
        g = p.guards["Owentank"]
        first_t = res["Owentank"]["ts"]
        self.assertEqual(g.last["action"]["do"], "cast")
        self.assertGreater(g.last["t"], first_t)
        p.round()
        self.assertAlmostEqual(g.memory["gcd_until"], g.last["t"] + 0.8, places=3)

    def test_a_second_decision_not_sent_leaves_no_trace(self):
        """The healer starts a cast bar (Heal on the tank at 40 %): nothing more this round, and its memory is what it
        would be without the second pass."""
        mem = {}
        for on in (False, True):
            p = Party(who=("Owenheal",), gcd_s=1.5)
            if on:
                p.settings = {"Owenheal": {"second_action": True}}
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

    def test_logged_as_its_own_action_line(self):
        p, res = fight_start(on=True)
        g = p.guards["Owentank"]
        g.summary(force=True)
        lines = [json.loads(x) for x in g.log_path.read_text(encoding="utf-8").splitlines()]
        acts = [x for x in lines if "action" in x]
        self.assertEqual([(x["action"]["do"], x.get("second")) for x in acts], [("attack", None), ("cast", True)])
        self.assertEqual(acts[1]["after"], res["Owentank"]["by"])
        summ = [x["summary"] for x in lines if "summary" in x][-1]
        self.assertEqual((summ["actions"], summ["second"]), (2, 1))


if __name__ == "__main__":
    unittest.main()
