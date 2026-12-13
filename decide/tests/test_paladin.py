"""Scenario tests of Owenlight's v1 tree (decide/trees/paladin.py, after 决策树/Owenlight-圣骑士-决策树.md part two).
Each round goes the real way: a collector-shaped record -> module 2's pipeline -> the guard -> its executor, whose
game is a fake that answers OK (or a chosen error) and has the paladin's real spellbook (read 2026-12-04).
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from common import config as common_config
from common.pipeline import Pipeline
from decide import marks, runner, skills
from decide.execute import Executor
from decide.tests.spellbooks import PALADIN
from decide.tests.test_decide import FakeGame
from decide.trees import paladin

IDS = {"Owentank": "2136", "Owenlight": "2135", "Owenheal": "2137", "Owenfrost": "2138", "Owenblade": "2139"}
LOH, BOP, HOJ, JUDGE = 633, 1022, 853, 20271
MIGHT, WISDOM, DEVOTION, SEAL = 19834, 19742, 10290, 20288
HOLY_LIGHT, FLASH = 647, 19750   # Holy Light rank 3 (the book's top); Flash of Light rank 1 is not learnt yet (classic id)
WITH_FLASH = {"spells": PALADIN["spells"] + [
    {"id": 19750, "name": "Flash of Light", "rank": "Rank 1", "cost": 35, "range": 40, "cooldown_ms": 0}]}


def aura(name, sec=300.0):
    return {"name": name, "type": "buff", "remaining_sec": sec}


def full_buffs():
    """Every member's paladin buff on, 300 s left (Devotion Aura: no end)."""
    return {"Owentank": [aura("Blessing of Might")], "Owenheal": [aura("Blessing of Wisdom")],
            "Owenlight": [aura("Devotion Aura", None), aura("Blessing of Might")],
            "Owenfrost": [aura("Blessing of Wisdom")], "Owenblade": [aura("Blessing of Might")]}


def mem(name, hp=100, pos=(0.0, 0.0, 0.0), combat=False, attackers=(), target=None, alive=True, auras=(),
        mana=89, status_age=0.2):
    return {"server": "x", "id": IDS[name], "ok": True, "error": None, "level": 22, "map": 0, "zone": "Z",
            "pos": [float(v) for v in pos], "hp": {"cur": hp * 4, "max": 400, "pct": hp},
            "power": {"type": "mana", "cur": mana * 9, "max": 900, "pct": mana}, "alive": alive,
            "life": "alive" if alive else "dead", "combat": combat, "attacked": bool(attackers),
            "attackers": [{"id": a, "name": "Mob", "seen": True} for a in attackers],
            "auras": None if auras is None else [dict(a) for a in auras],
            "status_age_s": None if auras is None else status_age,
            "target": {"id": target, "name": "Mob " + target} if target else None,
            "seen_by": None, "hostile_aoe": []}


def mob(mid, pos, attacking=None, hp=100, reaction="hostile"):
    t = {"id": IDS[attacking], "name": attacking} if attacking else None
    return {"id": mid, "name": "Mob " + mid, "level": 22, "rank": "normal", "reaction": reaction,
            "pos": [float(v) for v in pos], "hp_pct": hp, "target": t, "attacking": attacking, "cast": None,
            "distance": 10.0, "nearest": "Owentank", "seen_by": {"Owentank": 2.0, "Owenlight": 5.0}}


class Sim:
    def __init__(self, buffs=True, book=None):
        self.tmp = Path(tempfile.mkdtemp())
        self.now = [1000.0]
        self.seq = 0
        # the trees' tests lay their trail points out exactly (walked(), walk-ins 5 yd a round): every point counts here,
        # also one that comes back near an older one; how module 2 spaces the points it records (10 yd, 5 yd up / down)
        # and drops an out-and-back is tested in common/tests/test_common.py
        self.pipe = Pipeline({**common_config.defaults(), "trail_same_yd": 2.0, "trail_return_yd": 0.0})
        self.game = FakeGame(book=book or PALADIN)
        self.ex = Executor("wow_owenza", client_factory=self.game.client, clock=lambda: self.now[0])
        self.ex.load_spellbook()
        self.guard = runner.Guard("Owenlight", paladin.TREE, self.ex, in_path=self.tmp / "in.json",
                                  out_path=self.tmp / "out.json", log_dir=self.tmp / "logs", clock=lambda: self.now[0],
                                  sleep=lambda s: None, out=lambda s: None, skills=skills.load("Owenlight")[0])
        b = full_buffs() if buffs else {n: [] for n in IDS}
        self.party = {n: mem(n, auras=b[n]) for n in IDS}
        self.party["Owenheal"] = mem("Owenheal", pos=(-10, 5, 0), auras=b["Owenheal"])
        self.status_t = {}   # member -> when its status was read (status_age_s follows the clock); none: fresh
        self.mobs = []
        self.sent = []

    def set(self, name, **kw):
        cur = self.party[name]
        base = {"hp": cur["hp"]["pct"], "pos": cur["pos"], "combat": cur["combat"],
                "attackers": [a["id"] for a in cur["attackers"]], "alive": cur["alive"],
                "target": (cur["target"] or {}).get("id"), "auras": cur["auras"], "mana": cur["power"]["pct"]}
        base.update(kw)
        self.party[name] = mem(name, **base)

    def round(self, dt=1.0):
        self.seq += 1
        members = {}
        for n, m in self.party.items():
            m = dict(m)
            if n in self.status_t and m["auras"] is not None:
                m["status_age_s"] = round(self.now[0] - self.status_t[n], 1)
            members[n] = m
        rec = {"schema": 1, "seq": self.seq, "ts": self.now[0], "pid": 1, "poll_s": 1,
               "members": members, "mobs": list(self.mobs)}
        info = self.pipe.process(rec, self.now[0])["outputs"]["Owenlight"]
        before = len(self.game.acts())
        with mock.patch("decide.runner.settings.of", lambda name: {}):
            d = self.guard.step(info)
        assert not d["errors"], d["errors"]   # a rule that raised is skipped by the engine: never silently here
        self.sent = self.game.acts()[before:]
        self.now[0] += dt
        return d

    def marks(self):
        return marks.read_all(self.now[0], self.guard.marks_dir)


def act(d):
    return d["action"] or {}


def fb(d):
    return [(f["spell"], f.get("target")) for f in act(d).get("fallback") or []]


class Rescue(unittest.TestCase):
    def sim(self, healer_hp, me=(-8, 4, 0), healer_auras=None):
        s = Sim()
        s.mobs = [mob("W", (-11, 5, 0), "Owenheal")]
        s.set("Owenheal", hp=healer_hp, combat=True, attackers=["W"],
              auras=healer_auras if healer_auras is not None else [aura("Blessing of Wisdom")])
        s.set("Owenlight", pos=me)
        return s

    def test_lay_on_hands_first_then_protection_then_the_stun(self):
        s = self.sim(10)
        d = s.round()
        self.assertEqual(d["by"], "Owenlight/rescue/save_healer")
        self.assertEqual((act(d)["spell"], act(d)["target"]), (LOH, "2137"))
        self.assertEqual(fb(d), [(BOP, "2137"), (HOJ, "W")], "one action: the saves, then the stun as fallbacks")

    def test_a_save_on_cooldown_falls_back_in_the_same_round(self):
        s = self.sim(10)
        s.game.fail[("cast", LOH)] = "spell not ready (cooldown)"
        s.round()
        self.assertEqual([c[1]["spell"] for c in s.sent], [LOH, BOP])

    def test_protection_below_25_not_under_forbearance(self):
        s = self.sim(20)
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"], fb(d)), (BOP, "2137", [(HOJ, "W")]), "20 %: no Lay on Hands")
        s = self.sim(20, healer_auras=[aura("Forbearance", 50)])
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), ("Owenlight/rescue/hammer_of_justice", HOJ, "W"))

    def test_save_ranges(self):
        s = self.sim(10, me=(25, 5, 0))                    # 35 yd from Owenheal: Lay on Hands (40) but no BoP (30)
        d = s.round()
        self.assertEqual((act(d)["spell"], fb(d)), (LOH, []), "and W is 36 yd off: no stun")
        s = self.sim(10, me=(35, 5, 0))                    # 45 yd: no save at all
        self.assertEqual(s.round()["by"], "Owenlight/rescue/attack")

    def test_stun_marked_3_s_then_attack_then_hold(self):
        s = self.sim(80)
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), ("Owenlight/rescue/hammer_of_justice", HOJ, "W"))
        t = s.now[0] - 1
        d = s.round()                                     # the global cooldown: attack W meanwhile
        self.assertEqual((d["by"], act(d)), ("Owenlight/rescue/attack", {"do": "attack", "target": "W",
                                                                         "why": "rescue Owenheal from Mob W"}))
        self.assertAlmostEqual(s.marks()["stun"]["W"], t + 3.0 - paladin.STUN_MARGIN_S, places=1,
                               msg="short rather than long")
        d = s.round()
        self.assertEqual((d["by"], d["action"]), ("Owenlight/rescue/hold", None), "attacking, W stunned, nothing else")

    def test_a_stun_that_did_not_hold_is_withdrawn(self):
        s = self.sim(80)
        s.round()                                         # Hammer of Justice on W
        s.round()                                         # learnt: stun mark
        self.assertIn("W", s.marks().get("stun", {}))
        s.mobs = [mob("W", (-16, 5, 0), "Owenheal")]      # 5 yd from where it was stunned: it was not
        s.round()
        self.assertNotIn("W", s.marks().get("stun", {}))

    def test_attack_again_when_the_chase_stopped(self):
        s = self.sim(80, me=(-30, 5, 0))                  # 19 yd from W, no stun in reach
        got = [act(s.round()).get("do") for _ in range(6)]
        self.assertEqual(got, ["attack", None, None, None, "attack", None], "still > 5 yd 4 s later: attack again")

    def test_no_stun_on_a_stunned_or_far_mob(self):
        s = self.sim(80)
        marks.write("Owenblade", {"stun": {"W": 9e9}}, s.now[0], s.guard.marks_dir)
        self.assertEqual(s.round()["by"], "Owenlight/rescue/attack")
        s = self.sim(80, me=(5, 0, 0))                     # 16 yd from W
        self.assertEqual(s.round()["by"], "Owenlight/rescue/attack")

    def test_judgement_backs_the_stun_while_the_seal_is_on(self):
        s = self.sim(80)
        s.set("Owenlight", auras=full_buffs()["Owenlight"] + [aura("Seal of Righteousness", 25)])
        d = s.round()
        self.assertEqual((act(d)["spell"], fb(d)), (HOJ, [(JUDGE, "W")]))

    def test_rescue_the_mob_nearest_owenheal_never_a_sheep(self):
        s = self.sim(80)
        s.mobs = [mob("W", (-11, 5, 0), "Owenheal"), mob("V", (-14, 5, 0), "Owenheal")]
        s.set("Owenlight", pos=(-30, 5, 0))               # far from both: attack
        self.assertEqual(act(s.round())["target"], "W")
        s = self.sim(80)
        s.mobs = [mob("W", (-11, 5, 0), "Owenheal"), mob("V", (-14, 5, 0), "Owenheal")]
        s.set("Owenlight", pos=(-30, 5, 0))
        marks.write("Owenfrost", {"sheep": {"W": 9e9}}, s.now[0], s.guard.marks_dir)
        self.assertEqual(act(s.round())["target"], "V")

    def test_rescue_comes_before_buffs(self):
        s = Sim(buffs=False)
        s.mobs = [mob("W", (-11, 5, 0), "Owenheal")]
        s.set("Owenlight", pos=(-30, 5, 0))
        self.assertEqual(s.round()["by"], "Owenlight/rescue/attack")


class Controlled(unittest.TestCase):
    def test_stop_attack_on_a_sheep(self):
        s = Sim()
        s.mobs = [mob("A", (1, 0, 0), "Owentank")]
        s.set("Owentank", combat=True, target="A")
        s.guard.memory["threat_held"] = {"A": (900.0, 999.0)}
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["target"]), ("attack", "A"))
        marks.write("Owenfrost", {"sheep": {"A": 9e9}}, s.now[0], s.guard.marks_dir)
        d = s.round()
        self.assertEqual((d["by"], act(d)["do"]), ("Owenlight/drop_controlled", "stop_attack"))
        d = s.round()
        self.assertEqual(d["by"], "Owenlight/assist/idle", "the tank's target is a sheep: no target")
        self.assertIsNone(d["action"])


class Buffs(unittest.TestCase):
    def test_order_and_the_spell_for_each_member(self):
        s = Sim(buffs=False)
        d = s.round()
        self.assertEqual(d["by"], "Owenlight/buffs")
        self.assertEqual((act(d)["spell"], act(d)["target"]), (MIGHT, "2136"))
        self.assertEqual(fb(d), [(WISDOM, "2137"), (DEVOTION, None), (MIGHT, "2135"), (WISDOM, "2138"),
                                 (MIGHT, "2139")])

    def test_skip_rules(self):
        s = Sim(buffs=False)
        s.set("Owentank", auras=[aura("Blessing of Might", 200)])          # more than 30 s left
        s.set("Owenheal", auras=[aura("Blessing of Wisdom", 20)])          # about to run out: refresh
        s.set("Owenlight", auras=None)                                     # its status never read
        s.set("Owenfrost", alive=False, hp=0)                              # dead
        s.set("Owenblade", pos=(40, 0, 0))                                 # out of 30 yd
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"], fb(d)), (WISDOM, "2137", []))
        self.assertIn("expiring", act(d)["why"])
        s = Sim()
        s.set("Owentank", auras=[aura("Blessing of Might", None)])         # no end
        self.assertNotEqual(s.round()["by"], "Owenlight/buffs")

    def test_no_buffs_below_15_percent_mana(self):
        s = Sim(buffs=False)
        s.set("Owenlight", mana=10)
        self.assertEqual(s.round()["by"], "Owenlight/assist/idle")

    def test_buffs_in_combat_before_assist(self):
        s = Sim()
        s.mobs = [mob("A", (1, 0, 0), "Owentank")]
        s.set("Owentank", combat=True, target="A", auras=[])
        s.guard.memory["threat_held"] = {"A": (900.0, 999.0)}
        d = s.round()
        self.assertEqual((d["by"], act(d)["target"]), ("Owenlight/buffs", "2136"))
        d = s.round()                                     # the global cooldown: no spell, the assist attacks
        self.assertEqual((d["by"], act(d)["do"]), ("Owenlight/assist/attack", "attack"))

    def might_rounds(self, s, n):
        out = []
        for _ in range(n):
            t = s.now[0]
            d = s.round()
            if act(d).get("spell") == MIGHT and act(d).get("target") == "2136":
                out.append(t - 1000)
        return out

    def test_not_again_for_10_s_while_the_status_is_older_than_the_cast(self):
        s = Sim()
        s.set("Owentank", auras=[])
        s.status_t["Owentank"] = 999.0                    # its last status was read before the cast
        self.assertEqual(self.might_rounds(s, 12), [0.0, 10.0], "no read since: again after 10 s (v1)")
        s = Sim()
        s.set("Owentank", auras=[])
        s.status_t["Owentank"] = 999.0
        self.assertEqual(self.might_rounds(s, 3), [0.0])
        s.set("Owentank", auras=[aura("Blessing of Might", 299)])
        s.status_t["Owentank"] = 1003.0                   # the next read shows it: landed
        self.assertEqual(self.might_rounds(s, 15), [])
        self.assertNotIn("Owentank|Blessing of Might", s.guard.memory.get("buff_misses", {}))
        self.assertFalse(s.guard.memory.get("buff_not_landed"))

    def test_back_off_when_it_did_not_land(self):
        s = Sim()
        s.set("Owentank", auras=[])                       # every status read (fresh) still lacks it
        self.assertEqual(self.might_rounds(s, 74), [0.0, 11.0, 32.0, 73.0], "wait 10, 20, 40 s after each miss")
        notes = s.guard.memory["buff_not_landed"]
        self.assertEqual([(n["target"], n["spell"], n["misses"], n["retry_in_s"]) for n in notes],
                         [("Owentank", "Blessing of Might", 1, 10.0), ("Owentank", "Blessing of Might", 2, 20.0),
                          ("Owentank", "Blessing of Might", 3, 40.0)])
        s = Sim()
        s.set("Owentank", auras=[])
        s.guard.memory["buff_misses"] = {"Owentank|Blessing of Might": 5}
        s.round()
        s.round()                                         # 1001: the read after the cast lacks it -> miss 6
        self.assertEqual(s.guard.memory["buff_wait"]["Owentank|Blessing of Might"], 1001.0 + 60.0, "60 s at most")
        s = Sim()
        s.set("Owentank", auras=[])
        s.guard.memory["buff_misses"] = {"Owentank|Blessing of Might": 2}
        self.assertIn("did not land 2x", act(s.round())["why"])

    def test_a_buff_that_cannot_reach_its_target_skips_it_10_s(self):
        s = Sim()
        s.set("Owentank", auras=[])
        s.game.fail[("cast", MIGHT)] = "target not in line of sight"
        self.assertEqual(self.might_rounds(s, 12), [0.0, 10.0])

    def test_each_refusal_in_a_row_waits_twice_as_long_up_to_60_s(self):
        """Supervisor 2026-12-08 (Blessing of Wisdom refused for sight 15 times in 20 min in Shadowfang Keep):
        "按人退避，和 buff 没生效那条一样，10 秒起，翻倍到 60 秒"."""
        s = Sim()
        s.set("Owentank", auras=[])
        s.game.fail[("cast", MIGHT)] = "target not in line of sight"
        self.assertEqual(self.might_rounds(s, 200), [0.0, 10.0, 30.0, 70.0, 130.0, 190.0])

    def test_reaching_him_again_starts_the_wait_from_10_s_again(self):
        s = Sim()
        s.set("Owentank", auras=[])
        s.game.fail[("cast", MIGHT)] = "target not in line of sight"
        self.assertEqual(self.might_rounds(s, 12), [0.0, 10.0])          # two in a row: the next one at 30
        self.assertEqual(s.guard.memory["buff_skip_n"], {"2136": 2})
        del s.game.fail[("cast", MIGHT)]
        self.assertEqual(self.might_rounds(s, 20), [30.0], "accepted at 30")
        self.assertNotIn("2136", s.guard.memory["buff_skip_n"])
        s.game.fail[("cast", MIGHT)] = "target not in line of sight"
        for _ in range(60):                                               # did not land: tried again, refused
            t = s.now[0]
            if self.might_rounds(s, 1):
                break
        s.round()                                                         # the next round learns the refusal
        self.assertEqual(s.guard.memory["buff_skip_n"], {"2136": 1})
        self.assertEqual(s.guard.memory["buff_skip"]["2136"], t + 10.0, "10 s again, not 40")

    def test_a_fallback_accepted_on_another_member_clears_only_his_count(self):
        """Review 1: Might on the tank refused for sight, the next option (Wisdom on Owenheal) accepted in the same
        cast: the tank's count goes up, Owenheal's is cleared, Owenfrost's stays."""
        s = Sim(buffs=False)
        s.game.fail[("cast", MIGHT)] = "target not in line of sight"
        s.guard.memory["buff_skip_n"] = {"2137": 3, "2138": 2}
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (MIGHT, "2136"))
        self.assertEqual(d["result"]["args"], {"spell": WISDOM, "target": "2137"}, "the fallback was accepted")
        s.round()
        self.assertEqual(s.guard.memory["buff_skip_n"], {"2136": 1, "2138": 2})

    def test_a_range_refusal_waits_twice_as_long_too(self):
        """Review 4: any refusal for the target (sight, range, facing, invalid) is the target's problem."""
        s = Sim()
        s.set("Owentank", auras=[])
        s.game.fail[("cast", MIGHT)] = "out of range"
        self.assertEqual(self.might_rounds(s, 40), [0.0, 10.0, 30.0])

    def test_the_count_stops_at_its_cap(self):
        """Review 2: a member out of sight for hours: 2 ** n must not overflow."""
        s = Sim()
        s.set("Owentank", auras=[])
        s.game.fail[("cast", MIGHT)] = "target not in line of sight"
        s.guard.memory["buff_skip_n"] = {"2136": 5000}
        s.round()
        s.round()
        self.assertEqual(s.guard.memory["buff_skip_n"]["2136"], paladin.BUFF_LOS_N_MAX)
        self.assertEqual(s.guard.memory["buff_skip"]["2136"], 1000.0 + 60.0)

    def test_the_other_members_still_get_theirs_while_one_waits(self):
        s = Sim(buffs=False)
        d = s.round()
        self.assertEqual(act(d)["target"], "2136")
        s.round()                                         # the global cooldown
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (WISDOM, "2137"), "the tank's Might waits for its check")


class Assist(unittest.TestCase):
    def fight(self, s, attacking="Owentank", me=(2, 0, 0)):
        s.mobs = [mob("A", (1, 0, 0), attacking)]
        s.set("Owentank", combat=True, target="A")
        s.set("Owenlight", pos=me)

    def test_waits_for_the_tanks_threat_2_s_once_per_mob(self):
        s = Sim()
        self.fight(s)
        self.assertEqual([s.round()["by"] for _ in range(2)], ["Owenlight/assist/wait_threat"] * 2)
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["target"]), ("attack", "A"))
        s.mobs.append(mob("B", (0, 2, 0), "Owentank"))
        s.set("Owentank", target="B")
        self.assertEqual([s.round()["by"] for _ in range(2)], ["Owenlight/assist/wait_threat"] * 2)
        self.assertEqual(act(s.round())["target"], "B")
        s.set("Owentank", target="A")
        self.assertEqual(act(s.round())["target"], "A", "A was held once already: no second wait")

    def test_no_second_wait_when_the_held_mob_turns_to_the_mage(self):
        # live 15:26-15:27, Rhahk'Zor: the boss turned to the mage twice and the paladin stopped for 4 + 2 rounds
        s = Sim()
        self.fight(s)
        for _ in range(3):
            s.round()                                                     # held 2 s by the tank, then attacked
        s.mobs = [mob("A", (1, 0, 0), "Owenfrost")]                      # the boss turns to the mage
        bys = [s.round()["by"] for _ in range(3)]
        self.assertNotIn("Owenlight/assist/wait_threat", bys, bys)

    def test_waits_while_the_mob_is_not_on_the_tank(self):
        s = Sim()
        self.fight(s, attacking="Owenfrost")
        self.assertEqual([s.round()["by"] for _ in range(4)], ["Owenlight/assist/wait_threat"] * 4)
        s.mobs = [mob("A", (1, 0, 0), "Owentank")]
        self.assertEqual(act(s.round())["target"], "A", "held 4 s already: at once")

    def test_tank_dead_own_pick_at_once(self):
        s = Sim()
        s.set("Owentank", alive=False, hp=0)
        s.mobs = [mob("A", (3, 0, 0), "Owenfrost"), mob("C", (8, 0, 0), "Owenblade")]
        d = s.round()
        self.assertEqual((d["by"], act(d)["target"]), ("Owenlight/assist/attack", "A"), "the nearest fighting")
        s.mobs = [mob("A", (9, 0, 0), "Owenfrost"), mob("C", (1, 0, 0), "Owenblade")]
        d = s.round()
        self.assertNotEqual(act(d).get("do"), "attack", "keeps its current target while it fights")

    def test_seal_then_judgement(self):
        s = Sim()
        self.fight(s)
        s.guard.memory["threat_held"] = {"A": (900.0, 999.0)}
        self.assertEqual(act(s.round())["do"], "attack")
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d).get("target")), ("Owenlight/assist/seal", SEAL, None))
        s.set("Owenlight", auras=full_buffs()["Owenlight"] + [aura("Seal of Righteousness", 29)])   # the next read
        d = s.round()
        self.assertEqual((d["by"], d["action"]), ("Owenlight/assist/hold", None), "global cooldown")
        self.assertNotIn("Owenlight|Seal of Righteousness", s.guard.memory["buff_misses"], "the seal landed")
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), ("Owenlight/assist/judgement", JUDGE, "A"))
        s.round()                                         # the global cooldown
        s.set("Owenlight", auras=full_buffs()["Owenlight"])   # Judgement used the seal up
        d = s.round()
        self.assertEqual(act(d).get("spell"), SEAL)

    def test_a_judgement_refused_for_sight_is_no_buff_refusal(self):
        """Review 6: only a buff action counts a refusal for the member backoff."""
        s = Sim()
        self.fight(s)
        s.guard.memory["threat_held"] = {"A": (900.0, 999.0)}
        s.game.fail[("cast", JUDGE)] = "target not in line of sight"
        s.round()                                         # attack
        s.round()                                         # the seal
        s.set("Owenlight", auras=full_buffs()["Owenlight"] + [aura("Seal of Righteousness", 29)])
        bys = [s.round()["by"] for _ in range(4)]         # the global cooldown, Judgement refused, then learnt
        self.assertIn("Owenlight/assist/judgement", bys)
        self.assertEqual(s.guard.memory.get("buff_skip_n") or {}, {})
        self.assertEqual(s.guard.memory.get("buff_skip") or {}, {})

    def test_no_seal_again_while_it_waits_for_its_status(self):
        s = Sim()
        self.fight(s)
        s.guard.memory["threat_held"] = {"A": (900.0, 999.0)}
        s.status_t["Owenlight"] = 999.0
        spells = [act(s.round()).get("spell") for _ in range(8)]
        self.assertEqual(spells.count(SEAL), 1, spells)

    def test_a_stale_seal_read_before_the_judgement_is_not_used(self):
        s = Sim()
        self.fight(s)
        s.guard.memory["threat_held"] = {"A": (900.0, 999.0)}
        s.guard.memory["attacking"] = "A"
        s.set("Owenlight", auras=full_buffs()["Owenlight"] + [aura("Seal of Righteousness", 29)])
        s.status_t["Owenlight"] = 999.5
        self.assertEqual(act(s.round())["spell"], JUDGE)
        s.round()
        self.assertEqual(act(s.round()).get("spell"), SEAL, "the status still lists the seal, read before Judgement")

    def test_judgement_again_only_half_a_second_after_its_cooldown(self):
        """Live 2026-12-06 13:45:18 / 13:45:30: Judgement 10.0-10.05 s after the last one was refused "not ready" (the
        server's 10 s runs a little longer); user "可以加": 0.5 s more."""
        s = Sim()
        self.fight(s)
        s.guard.memory["threat_held"] = {"A": (900.0, 999.0)}
        s.guard.memory.update(attacking="A", attack_t=s.now[0] - 5, judged_t=s.now[0] - 10.2)
        s.set("Owenlight", auras=full_buffs()["Owenlight"] + [aura("Seal of Righteousness", 29)])
        d = s.round()
        self.assertNotEqual(act(d).get("spell"), JUDGE, "10.2 s after the last one: not yet")
        s.now[0] += 0.4                                   # 10.2 + 1 + 0.4 = 11.6 s
        d = s.round()
        self.assertEqual(act(d).get("spell"), JUDGE, d["by"])

    def test_judgement_only_within_10_yd(self):
        s = Sim()
        self.fight(s, me=(13, 0, 0))
        s.guard.memory["threat_held"] = {"A": (900.0, 999.0)}
        s.guard.memory.update(attacking="A", attack_t=s.now[0] - 0.5)   # attacking it, the chase on its way
        s.set("Owenlight", pos=(13, 0, 0), auras=full_buffs()["Owenlight"] + [aura("Seal of Righteousness", 29)])
        self.assertEqual(s.round()["by"], "Owenlight/assist/hold")

    def test_never_a_mob_that_does_not_fight_the_party(self):
        s = Sim()
        self.fight(s, attacking=None)
        self.assertEqual(s.round()["by"], "Owenlight/assist/idle")

    def test_out_of_combat_follows_nobody(self):
        # within farfollow.FAR_YD (40) of the main: no follow and no walk (v1). Beyond it the far follow walks back
        # (0de8832, commander msg_89a4076ab030; decide/tests/test_far_follow.py): 50 yd here judged by the real
        # data/lootplus and data/snapshot.json files whether loot+ had something waiting
        s = Sim()
        s.set("Owentank", pos=(30, 0, 0))
        for _ in range(3):
            d = s.round()
            self.assertEqual((d["by"], d["action"]), ("Owenlight/assist/idle", None))


class EmergencyHeal(unittest.TestCase):
    """Supervisor for the user 2026-12-08 (skills audit L1): someone in danger whom Owenheal cannot help (dead / away,
    mana < 15 %, or he is > 40 yd from Owenheal), within 40 yd, the paladin standing -> Flash of Light if learnt, else
    Holy Light, on his id; HOLD while its cast bar runs."""

    def sim(self, book=None, **healer):
        s = Sim(book=book)
        s.round()                                         # it has stood one round (not moving)
        if healer:
            s.set("Owenheal", **healer)
        return s

    def test_holy_light_on_him_when_the_healer_is_dead(self):
        s = self.sim(alive=False)
        s.set("Owenblade", hp=15, pos=(5, 0, 0))
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"], fb(d)),
                         ("Owenlight/emergency_heal/heal", HOLY_LIGHT, "2139", []), "no Flash of Light learnt")
        self.assertEqual(s.sent, [("cast", {"spell": HOLY_LIGHT, "target": "2139"})])
        self.assertIn("Owenheal dead", act(d)["why"])

    def test_holds_while_the_cast_bar_runs_then_goes_on(self):
        s = self.sim(alive=False)
        s.set("Owenblade", hp=15, pos=(5, 0, 0))
        s.set("Owenfrost", auras=[])                      # a buff missing: it must wait for the cast bar
        t = s.now[0]
        self.assertEqual(act(s.round())["spell"], HOLY_LIGHT)
        s.set("Owenblade", hp=100)                         # healed: still nothing until the bar is over
        for _ in range(2):
            d = s.round()
            self.assertEqual((d["by"], d["action"]), ("Owenlight/emergency_heal/casting", None))
        self.assertAlmostEqual(s.guard.memory["busy_until"] - t, 2.5, places=2, msg="the skill file's cast_s")
        d = s.round()                                     # 3 s after: the bar is over, the buffs go on
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), ("Owenlight/buffs", WISDOM, "2138"))

    def test_healer_fine_no_heal(self):
        s = self.sim()
        s.set("Owenblade", hp=15, pos=(5, 0, 0))          # 16 yd from Owenheal, its mana 89 %
        for _ in range(3):
            d = s.round()
            self.assertNotIn("emergency_heal", d["by"])
            self.assertNotEqual(act(d).get("spell"), HOLY_LIGHT)

    def test_healer_away(self):
        s = self.sim(pos=(-150, 5, 0))                    # more than 100 yd off: "away" for this guard (context.AREA_YD)
        s.set("Owenblade", hp=15, pos=(5, 0, 0))
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), ("Owenlight/emergency_heal/heal", HOLY_LIGHT, "2139"))
        self.assertIn("Owenheal away", act(d)["why"])

    def test_healer_out_of_mana(self):
        s = self.sim(mana=15)
        s.set("Owenblade", hp=15, pos=(5, 0, 0))
        self.assertNotIn("emergency_heal", s.round()["by"], "15 %: the healer can still help")
        s.set("Owenheal", mana=14)
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (HOLY_LIGHT, "2139"))
        self.assertIn("Owenheal mana 14%", act(d)["why"])

    def test_he_is_too_far_from_the_healer(self):
        s = self.sim()
        s.set("Owenblade", hp=15, pos=(35, 0, 0))         # 45 yd from Owenheal, 35 yd from the paladin
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), ("Owenlight/emergency_heal/heal", HOLY_LIGHT, "2139"))

    def test_out_of_the_paladins_range_no_heal(self):
        s = self.sim(alive=False)
        s.set("Owenblade", hp=15, pos=(41, 0, 0))
        for _ in range(2):
            self.assertNotIn("emergency_heal", s.round()["by"])

    def test_projected_below_20_in_3_s(self):
        s = self.sim(alive=False)
        s.set("Owenblade", pos=(5, 0, 0))
        for _ in range(4):                                # full hp over module 2's 4 s loss window
            s.round()
        for hp in (90, 80, 70, 60, 50):                   # 10 % a second: at 50 %, 20 % in 3 s (not below)
            s.set("Owenblade", hp=hp)
            self.assertNotIn("emergency_heal", s.round()["by"], hp)
        s.set("Owenblade", hp=40)                         # 40 % now, 10 % in 3 s
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), ("Owenlight/emergency_heal/heal", HOLY_LIGHT, "2139"))

    def test_on_itself_by_its_own_id(self):
        s = self.sim(alive=False)
        s.set("Owenlight", hp=15)
        s.now[0] += 3                                     # the fall was 3 s ago, nothing on it: no self_save
        s.round()
        self.assertEqual(s.sent, [("cast", {"spell": HOLY_LIGHT, "target": "2135"})])

    def test_flash_of_light_first_once_learnt(self):
        s = self.sim(book=WITH_FLASH, alive=False)
        s.set("Owenblade", hp=15, pos=(5, 0, 0))
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"], fb(d)), (FLASH, "2139", [(HOLY_LIGHT, "2139")]))
        t = s.now[0] - 1
        s.round()                                         # learnt on the next pass
        self.assertAlmostEqual(s.guard.memory["busy_until"] - t, 1.5, places=2, msg="Flash of Light: 1.5 s")

    def test_not_while_moving(self):
        s = self.sim(alive=False)
        s.set("Owenblade", hp=15, pos=(5, 0, 0))
        s.set("Owenlight", pos=(2, 0, 0))                 # moved 2 yd since the last round
        s.round()
        self.assertNotIn(HOLY_LIGHT, [c[1].get("spell") for c in s.sent], "moving: no cast bar")
        d = s.round()                                     # stood a round
        self.assertEqual((d["by"], act(d)["spell"]), ("Owenlight/emergency_heal/heal", HOLY_LIGHT))

    def test_not_while_its_attack_walks_it_to_a_mob(self):
        s = self.sim(alive=False)
        s.mobs = [mob("A", (12, 0, 0), "Owentank")]
        s.guard.memory.update(attacking="A", attack_t=s.now[0] - 0.5)   # its attack order, the mob 12 yd off
        s.set("Owenblade", hp=15, pos=(5, 0, 0))
        self.assertNotEqual(act(s.round()).get("spell"), HOLY_LIGHT)

    def test_an_old_attack_order_on_a_far_mob_does_not_stop_the_heal(self):
        """Review item 3: the attack order sent ATTACK_RESEND_S or more ago on a mob 8 yd off that does not move, the
        paladin standing: it is not walking (the server's chase stopped), the heal goes out."""
        s = self.sim(alive=False)
        s.mobs = [mob("A", (10, 0, 0), "Owentank")]       # 8 yd from the paladin at (2, 0, 0)
        s.guard.memory.update(attacking="A", attack_t=s.now[0] - paladin.ATTACK_RESEND_S)
        s.set("Owenblade", hp=15, pos=(5, 0, 0))
        d = s.round()
        self.assertEqual((d["by"], act(d).get("spell")), ("Owenlight/emergency_heal/heal", HOLY_LIGHT))

    def test_in_the_global_cooldown_it_holds(self):
        s = self.sim(alive=False)
        s.set("Owenblade", hp=15, pos=(5, 0, 0))
        s.guard.memory["gcd_until"] = s.now[0] + 1.0
        d = s.round()
        self.assertEqual((d["by"], d["action"]), ("Owenlight/emergency_heal/heal", None))
        self.assertEqual(act(s.round())["spell"], HOLY_LIGHT)

    def test_the_healers_rescue_comes_first(self):
        s = self.sim(mana=10)                             # Owenheal out of mana: it cannot help
        s.mobs = [mob("W", (-11, 5, 0), "Owenheal")]
        s.set("Owenheal", combat=True, attackers=["W"])
        s.set("Owenblade", hp=15, pos=(5, 0, 0))
        d = s.round()
        self.assertTrue(d["by"].startswith("Owenlight/rescue/"), d["by"])

    def test_tree_order(self):
        names = [n.name for n in paladin.TREE.children]
        self.assertEqual(names[names.index("rescue"):],
                         ["rescue", "emergency_heal", "W_handoff", "far_follow", "buffs", "assist"],
                         "the water hand-off (2026-12-08) before the buffs; the far follow (2026-12-13) before them too")
        g = next(n for n in paladin.TREE.children if n.name == "emergency_heal")
        self.assertEqual([n.name for n in g.children], ["casting", "heal"])
        t = next(n for n in paladin.TREE.children if n.name == "T_travel")
        self.assertEqual([n.name for n in t.children], ["stop_attack", "casting", "buffs", "hold"])

    def test_cast_time_for_the_second_action(self):
        from decide.trees import CAST_TIME
        ctx = mock.Mock(skill=lambda name: {})            # no skill file: the built-in times
        self.assertEqual(CAST_TIME["Owenlight"](ctx, {"name": "Holy Light", "rank": "Rank 3"}), 2.5)
        self.assertEqual(CAST_TIME["Owenlight"](ctx, {"name": "Flash of Light", "rank": "Rank 1"}), 1.5)
        self.assertEqual(CAST_TIME["Owenlight"](ctx, {"name": "Blessing of Might", "rank": "Rank 2"}), 0.0)


class RescueHeal(unittest.TestCase):
    """Supervisor for the user 2026-12-08 (review-guards-skills-20261208 item 5): in the rescue, Lay on Hands cooling or
    Forbearance on Owenheal, Owenheal below 50 %, the paladin's mana enough and standing (nothing hitting it in melee
    unless a stun holds it) -> Holy Light on Owenheal (Flash of Light first once learnt); the saves, Hammer of Justice
    and the run-in stay before it. Review fixes (review-paladin-rescue-heal-20261208): the rescue holds only for its bar
    on Owenheal; Owenheal and his attacker must have stood since the last round; a Lay on Hands refused for its cooldown
    starts the cooldown count."""

    def sim(self, hp=40, forbearance=True, book=None, me=(-8, 4, 0), hoj=False, warm=True, mob_at=(-11, 5, 0)):
        s = Sim(book=book)
        s.set("Owenlight", pos=me)
        s.round()                                         # it has stood a round
        s.mobs = [mob("W", mob_at, "Owenheal")]           # on Owenheal (3.2 yd from the paladin by default)
        auras = [aura("Blessing of Wisdom")] + ([aura("Forbearance", 50)] if forbearance else [])
        s.set("Owenheal", hp=hp, combat=True, attackers=["W"], auras=auras)
        s.guard.memory.update(attacking="W", attack_t=s.now[0] - 1)   # on it, in melee: no attack due
        if not hoj:
            s.ex.unavailable["Hammer of Justice"] = s.now[0] + 60      # cooling: nothing before the heal
        if warm:                                          # W and Owenheal seen standing once: the next round may heal
            d = s.round()
            self.assertEqual((d["by"], d["action"]), ("Owenlight/rescue/hold", None), "the first round only looks")
        return s

    def test_forbearance_holy_light_on_the_healer(self):
        s = self.sim()
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"], fb(d)),
                         ("Owenlight/rescue/heal_healer", HOLY_LIGHT, "2137", []))
        self.assertEqual(s.sent, [("cast", {"spell": HOLY_LIGHT, "target": "2137"})])
        self.assertIn("Forbearance on him", act(d)["why"])

    def test_lay_on_hands_ready_and_no_forbearance_no_heal(self):
        s = self.sim(forbearance=False)
        for _ in range(3):
            d = s.round()
            self.assertEqual((d["by"], d["action"]), ("Owenlight/rescue/hold", None), "Lay on Hands is kept for 15 %")

    def test_lay_on_hands_cooling(self):
        s = self.sim(forbearance=False)
        s.guard.memory["loh_t"] = s.now[0] - 600          # cast 10 min ago: its hour-long cooldown runs
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"]), ("Owenlight/rescue/heal_healer", HOLY_LIGHT))
        self.assertIn("Lay on Hands cooling", act(d)["why"])
        s = self.sim(forbearance=False)
        s.ex.unavailable["Lay on Hands"] = s.now[0] + 15  # refused "not ready" a moment ago
        self.assertEqual(act(s.round()).get("spell"), HOLY_LIGHT)
        s = self.sim(forbearance=False)
        s.guard.memory["loh_t"] = s.now[0] - 3601          # its cooldown is over
        self.assertIsNone(s.round()["action"])

    def test_without_a_cooldown_in_the_spellbook_an_hour_is_assumed(self):
        book = {"spells": [dict(x, cooldown_ms=0) if x["name"] == "Lay on Hands" else x for x in PALADIN["spells"]]}
        s = self.sim(forbearance=False, book=book)
        s.guard.memory["loh_t"] = s.now[0] - 600
        self.assertEqual(act(s.round()).get("spell"), HOLY_LIGHT, "LOH_COOLDOWN_DEFAULT_S: 10 min ago is cooling")

    def test_an_accepted_lay_on_hands_starts_its_cooldown(self):
        s = self.sim(hp=10, forbearance=False, warm=False)
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"]), ("Owenlight/rescue/save_healer", LOH))
        s.set("Owenheal", hp=40)
        s.round()                                         # learnt (global cooldown)
        self.assertAlmostEqual(s.guard.memory["loh_t"], s.now[0] - 2, places=1)
        got = [s.round() for _ in range(2)]
        self.assertIn(("Owenlight/rescue/heal_healer", HOLY_LIGHT), [(x["by"], act(x).get("spell")) for x in got])

    def test_lay_on_hands_refused_for_its_cooldown_after_a_restart_starts_the_count(self):
        """Review item 2: cast before a guard restart, nothing in memory; the refusal marks it only 15 s in the
        executor, but loh_t counts its hour from the refusal."""
        s = self.sim(hp=10, forbearance=False, warm=False)
        s.game.fail[("cast", LOH)] = "ERR spell not ready (on cooldown)"
        t = s.now[0]
        s.round()                                         # Lay on Hands refused, Blessing of Protection taken instead
        s.set("Owenheal", hp=40)
        s.round()                                         # learnt
        self.assertAlmostEqual(s.guard.memory["loh_t"], t, places=1)
        s.now[0] += 60                                    # the executor's mark is long gone
        s.ex.unavailable.pop("Lay on Hands", None)
        got = [act(s.round()).get("spell") for _ in range(3)]
        self.assertIn(HOLY_LIGHT, got, "still cooling by loh_t")

    def test_below_50_only(self):
        s = self.sim(hp=50)
        self.assertIsNone(s.round()["action"], "50 %: no heal")
        s = self.sim(hp=49)
        self.assertEqual(act(s.round()).get("spell"), HOLY_LIGHT)

    def test_not_while_moving(self):
        s = self.sim()
        s.set("Owenlight", pos=(-7, 4, 0))                # moved 1 yd since the last round
        d = s.round()
        self.assertNotEqual(act(d).get("spell"), HOLY_LIGHT)
        self.assertEqual(act(s.round()).get("spell"), HOLY_LIGHT, "stood a round")

    def test_not_while_owenheal_or_his_attacker_walks(self):
        """Review item 3: Owenheal walking to a safe spot, the mob after him: the paladin's attack order would walk
        it after them and break the bar."""
        s = self.sim()
        s.set("Owenheal", pos=(-12, 5, 0))                # moved 2 yd
        self.assertNotEqual(act(s.round()).get("spell"), HOLY_LIGHT)
        self.assertEqual(act(s.round()).get("spell"), HOLY_LIGHT, "both stood a round")
        s = self.sim()
        s.mobs = [mob("W", (-9.5, 5, 0), "Owenheal")]     # the mob moved 1.5 yd
        self.assertNotEqual(act(s.round()).get("spell"), HOLY_LIGHT)
        self.assertEqual(act(s.round()).get("spell"), HOLY_LIGHT)

    def test_not_while_a_mob_hits_it_in_melee_unless_stunned(self):
        s = self.sim()
        s.mobs.append(mob("M", (-8, 5, 0), "Owenlight"))   # 1 yd off, on the paladin
        self.assertNotEqual(act(s.round()).get("spell"), HOLY_LIGHT, "its hits would push the bar back")
        marks.write("Owenblade", {"stun": {"M": 9e9}}, s.now[0], s.guard.marks_dir)   # someone stunned it
        self.assertEqual(act(s.round()).get("spell"), HOLY_LIGHT)

    def test_its_own_fresh_stun_holds_the_mob_on_it(self):
        """Its own stun mark in memory (learnt this round, not published yet) counts as holding the mob."""
        s = self.sim()
        s.mobs.append(mob("M", (-8, 5, 0), "Owenlight"))
        s.guard.memory.setdefault("marks", {}).setdefault("stun", {})["M"] = s.now[0] + 4
        s.guard.memory.setdefault("stun_pos", {})["M"] = [-8.0, 5.0, 0.0]
        d = s.round()
        self.assertEqual(act(d).get("spell"), HOLY_LIGHT, (d["by"], act(d)))

    def test_mana_and_flash_of_light_first(self):
        s = self.sim()
        s.set("Owenlight", mana=10)                       # 90 mana: Holy Light (110) not paid
        self.assertNotEqual(act(s.round()).get("spell"), HOLY_LIGHT)
        s = self.sim(book=WITH_FLASH)
        s.set("Owenlight", mana=10)                       # Flash of Light 35: paid
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"], fb(d)), (FLASH, "2137", []))
        s = self.sim(book=WITH_FLASH)
        d = s.round()
        self.assertEqual((act(d)["spell"], fb(d)), (FLASH, [(HOLY_LIGHT, "2137")]), "Flash of Light first")

    def test_out_of_sight_no_heal(self):
        s = self.sim()
        s.guard.memory["los"] = {"2137": [s.now[0] - 1, s.now[0] - 2]}   # 2 sight failures on him in 8 s
        self.assertNotEqual(act(s.round()).get("spell"), HOLY_LIGHT)

    def test_owenheal_beyond_40_yd_no_heal(self):
        """A caster mob next to the paladin hits Owenheal 41 yd away: nothing else stops the heal but the range."""
        s = self.sim(mob_at=(-8, 5, 0), warm=False)
        s.set("Owenheal", pos=(-8, 45, 0))                # 41 yd from the paladin
        s.round()
        for _ in range(2):
            self.assertNotEqual(act(s.round()).get("spell"), HOLY_LIGHT)
        s = self.sim(mob_at=(-8, 5, 0), warm=False)
        s.set("Owenheal", pos=(-8, 43, 0))                # 39 yd
        s.round()
        self.assertEqual(act(s.round()).get("spell"), HOLY_LIGHT)

    def test_hammer_of_justice_and_the_run_in_first(self):
        s = self.sim(hoj=True, warm=False)
        self.assertEqual(s.round()["by"], "Owenlight/rescue/hammer_of_justice")
        s = self.sim()
        s.guard.memory.update(attacking=None)              # not on W yet: the run-in
        self.assertEqual(s.round()["by"], "Owenlight/rescue/attack")

    def test_its_bar_on_owenheal_holds_the_stun_but_not_the_saves(self):
        s = self.sim()
        self.assertEqual(act(s.round())["spell"], HOLY_LIGHT)
        s.ex.unavailable.pop("Hammer of Justice")        # the stun is ready again
        s.round()                                         # t+1: the global cooldown holds it anyway
        d = s.round()                                     # t+2: out of the global cooldown, the bar still runs
        self.assertEqual((d["by"], d["action"]), ("Owenlight/rescue/casting", None), "no stun into its own bar")
        s.set("Owenheal", hp=10, auras=[aura("Blessing of Wisdom")])    # Lay on Hands at 15 % breaks it
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"]), ("Owenlight/rescue/save_healer", LOH))

    def test_an_emergency_bar_on_someone_else_does_not_hold_the_rescue(self):
        """Review item 1: a Holy Light on Owenblade (the emergency heal: Owenheal at 10 % mana) when a mob starts on
        Owenheal: the rescue goes on at once as before (attack, then the stun), it does not wait for that bar."""
        s = Sim()
        s.set("Owenlight", pos=(-8, 4, 0))
        s.round()
        s.set("Owenheal", mana=10)
        s.set("Owenblade", hp=15, pos=(-5, 0, 0))
        self.assertEqual(act(s.round())["spell"], HOLY_LIGHT)          # the emergency heal on Owenblade
        s.mobs = [mob("W", (-11, 5, 0), "Owenheal")]
        s.set("Owenheal", combat=True, attackers=["W"])
        got = [s.round()["by"] for _ in range(2)]
        self.assertEqual(got, ["Owenlight/rescue/attack", "Owenlight/rescue/hammer_of_justice"], got)

    def test_no_heal_on_owenheal_into_a_bar_on_someone_else(self):
        """Its emergency Holy Light on Owenblade still runs: heal_healer starts no second bar (it would be refused or
        cancel the first); once that bar is over it heals Owenheal."""
        s = self.sim()
        s.guard.memory.update(busy_until=s.now[0] + 2.0, bar_on="2139")   # a bar on Owenblade, 2 s left
        d = s.round()
        self.assertEqual((d["by"], d["action"]), ("Owenlight/rescue/hold", None), "no Holy Light into its own bar")
        s.round()
        self.assertEqual(act(s.round()).get("spell"), HOLY_LIGHT, "the bar is over")

    def test_a_new_mob_on_owenheal_is_watched_one_round_first(self):
        """track_rescue compares the same mob: W gone, W2 now on Owenheal where W stood -> one look round again."""
        s = self.sim()
        s.mobs = [mob("W2", (-11, 5, 0), "Owenheal")]
        s.guard.memory.update(attacking="W2", attack_t=s.now[0] - 1)   # already on it: no attack due
        d = s.round()
        self.assertEqual((d["by"], d["action"]), ("Owenlight/rescue/hold", None), "W2 seen once: no heal yet")
        self.assertEqual(act(s.round()).get("spell"), HOLY_LIGHT)

    def test_a_second_pass_compares_with_the_earlier_round(self):
        """The second pass runs prepare again at the same time: it must compare with the earlier round's sample,
        not with the one this round's first pass just took."""
        from types import SimpleNamespace
        c = SimpleNamespace(memory={}, flags={}, members={"Owenheal": {"pos": [0.0, 0.0, 0.0]}}, now=10.0)
        c.flags["rescue"] = {"id": "W", "pos": [1.0, 0.0, 0.0]}
        paladin.track_rescue(c)
        c.now, c.members["Owenheal"]["pos"] = 11.0, [2.0, 0.0, 0.0]          # he walked 2 yd
        paladin.track_rescue(c)
        self.assertFalse(c.flags["rescue_still"])
        paladin.track_rescue(c)                                              # the second pass, same time
        self.assertFalse(c.flags["rescue_still"], "still compared with 10.0, where he stood 2 yd away")
        c.now = 12.0
        paladin.track_rescue(c)
        self.assertTrue(c.flags["rescue_still"], "stood since 11.0")

    def test_a_lay_on_hands_refused_in_the_global_cooldown_starts_nothing(self):
        """Refused "not ready" within the executor's GCD window after another cast (why "gcd"): not its own
        cooldown, loh_t is not set."""
        s = self.sim(hp=10, forbearance=False, warm=False)
        s.game.fail[("cast", LOH)] = "ERR spell not ready (on cooldown)"
        s.ex.cast_ok_t = s.now[0] - 0.5                   # another cast accepted 0.5 s ago
        s.round()
        s.set("Owenheal", hp=40)
        s.round()
        self.assertNotIn("loh_t", s.guard.memory)

    def test_tree_order(self):
        g = next(n for n in paladin.TREE.children if n.name == "rescue")
        self.assertEqual([n.name for n in g.children],
                         ["save_healer", "casting", "hammer_of_justice", "attack", "heal_healer", "hold"])


class SelfSave(unittest.TestCase):
    """Supervisor for the user 2026-12-08 (Owenlight died in the 09:17 retreat at 12 % while it only walked): "撤退中
    （或者任何时候被打），骑士血量低于 20%，先放 Divine Protection；没有或者冷却中，就对自己放 Lay on Hands（有 Forbearance
    时不放）。都是瞬发，不耽误走路。”"""
    DP = 5573

    @staticmethod
    def breath_lines(s):
        import json
        path = s.tmp / "logs" / "decide_Owenlight.jsonl"
        rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
        return [r for r in rows if "breath" in r]

    def sim(self, hp=15, hit=True, auras=None):
        s = Sim()
        s.mobs = [mob("M", (1, 0, 0), "Owenlight")]
        s.set("Owenlight", hp=hp, combat=True, attackers=["M"] if hit else [],
              auras=auras if auras is not None else full_buffs()["Owenlight"])
        return s

    def test_hit_below_20_divine_protection_then_lay_on_hands_on_itself(self):
        s = self.sim()
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], fb(d)), ("Owenlight/self_save", self.DP, [(LOH, "2135")]))
        self.assertNotIn("target", act(d), "Divine Protection: range 0, no target")
        self.assertEqual(s.sent, [("cast", {"spell": self.DP})])

    def test_divine_protection_cooling_lay_on_hands_on_its_own_id(self):
        s = self.sim()
        s.ex.unavailable["Divine Protection"] = s.now[0] + 300
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), ("Owenlight/self_save", LOH, "2135"))

    def test_divine_protection_refused_falls_back_in_the_same_round(self):
        s = self.sim()
        s.game.fail[("cast", self.DP)] = "ERR spell not ready (on cooldown)"
        s.round()
        self.assertEqual([c[1]["spell"] for c in s.sent], [self.DP, LOH])

    def test_never_under_forbearance(self):
        s = self.sim(auras=full_buffs()["Owenlight"] + [aura("Forbearance", 50)])
        for _ in range(2):
            self.assertNotEqual(s.round()["by"], "Owenlight/self_save")

    def test_only_below_20_and_only_when_hit(self):
        s = self.sim(hp=20)
        self.assertNotEqual(s.round()["by"], "Owenlight/self_save", "20 %: not yet")
        s = self.sim(hp=19)
        self.assertEqual(s.round()["by"], "Owenlight/self_save")
        s = self.sim(hit=False)
        s.mobs = []
        s.set("Owenlight", combat=False)
        self.assertNotEqual(s.round()["by"], "Owenlight/self_save", "15 % but nobody hits it, no retreat")

    def test_before_the_rescue(self):
        s = self.sim()
        s.mobs.append(mob("W", (-11, 5, 0), "Owenheal"))
        s.set("Owenheal", combat=True, attackers=["W"])
        self.assertEqual(s.round()["by"], "Owenlight/self_save", "a dying rescuer saves nobody")

    def test_in_the_global_cooldown_the_next_rule_acts(self):
        s = self.sim()
        s.guard.memory["gcd_until"] = s.now[0] + 1.0
        d = s.round()
        self.assertNotEqual(d["by"], "Owenlight/self_save")
        self.assertEqual(act(s.round()).get("spell"), self.DP, "next round")

    def test_both_in_danger_owenheal_gets_lay_on_hands_first(self):
        """Review 2026-12-08 1: the paladin at 15 % and Owenheal at 10 %, both hit: the user's rescue-first rule."""
        s = self.sim()
        s.mobs.append(mob("W", (-11, 5, 0), "Owenheal"))
        s.set("Owenheal", hp=10, combat=True, attackers=["W"])
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), ("Owenlight/rescue/save_healer", LOH, "2137"))
        s.set("Owenheal", hp=60)                          # healed
        got = [s.round() for _ in range(2)]
        self.assertIn(self.DP, [act(x).get("spell") for x in got], "then its own Divine Protection")

    def test_no_lay_on_hands_on_itself_right_after_divine_protection(self):
        """Review 2026-12-08 3: its status may lag; the Forbearance of its own Divine Protection is remembered."""
        s = self.sim()
        self.assertEqual(act(s.round())["spell"], self.DP)
        sent = []
        for _ in range(5):
            s.round()
            sent += [c[1].get("spell") for c in s.sent if c[0] == "cast"]
        self.assertNotIn(LOH, sent, "no Lay on Hands while its Forbearance runs")
        s.now[0] += 60
        s.ex.unavailable.pop("Divine Protection", None)
        s.ex.unavailable["Divine Protection"] = s.now[0] + 200     # still cooling
        self.assertEqual(act(s.round()).get("spell"), LOH, "after 60 s: Lay on Hands on itself")

    def test_owenheal_s_saves_refused_for_sight_its_own_follows_in_the_same_cast(self):
        """Follow-up review 1: Owenheal at 10 % behind a pillar; his saves refused for sight every round must not keep
        its own Divine Protection waiting: it is the tail of the same cast."""
        s = self.sim()
        s.mobs.append(mob("W", (-11, 5, 0), "Owenheal"))
        s.set("Owenheal", hp=10, combat=True, attackers=["W"])
        s.game.fail[("cast", LOH)] = "ERR no line of sight to target"
        s.game.fail[("cast", BOP)] = "ERR no line of sight to target"
        d = s.round()
        self.assertEqual(d["by"], "Owenlight/rescue/save_healer")
        # executor A2 (Supervisor msg_01d4ec619ba4): Blessing of Protection on him is skipped after Lay on Hands was
        # refused for sight on him (no call); its own Divine Protection (no target) still goes
        self.assertEqual([(c[1]["spell"], c[1].get("target")) for c in s.sent][:2], [(LOH, "2137"), (self.DP, None)])
        self.assertEqual([t.get("skip") for t in d["result"]["tried"]][:3], [None, "same_target", None])

    def test_status_attacker_within_10_yd_by_its_own_distance(self):
        """Follow-up review 3: an attacker only in its status (nobody's look sees it) counts by its distance."""
        s = Sim()
        s.set("Owenlight", hp=15, combat=True)
        s.now[0] += 3
        s.party["Owenlight"]["attackers"] = [{"id": "X", "name": "Mob X", "seen": False, "distance": 4.0}]
        self.assertEqual(s.round()["by"], "Owenlight/self_save")
        s = Sim()
        s.set("Owenlight", hp=15, combat=True)
        s.now[0] += 3
        s.party["Owenlight"]["attackers"] = [{"id": "X", "name": "Mob X", "seen": False, "distance": 25.0}]
        self.assertNotEqual(s.round()["by"], "Owenlight/self_save", "25 yd")

    def test_the_fall_window_is_2_s(self):
        """Follow-up review 5: a fall 1.5 s ago counts as hit, 2.5 s ago does not (no attacker near)."""
        for ago, hit in ((1.5, True), (2.5, False)):
            s = Sim()
            s.round()
            s.set("Owenlight", hp=15, combat=True)
            s.guard.memory["hp_seen"] = [[s.now[0] - ago, 30]]
            self.assertEqual(s.round()["by"] == "Owenlight/self_save", hit, ago)

    def test_its_divine_protection_rides_before_the_stun_its_lay_on_hands_never(self):
        """Follow-up review 2 items 1 / 3: in save_healer's cast its Divine Protection comes after Owenheal's saves and
        before Hammer of Justice; with Divine Protection cooling no Lay on Hands on itself rides along."""
        s = self.sim()
        s.mobs.append(mob("W", (-4, 0, 0), "Owenheal"))   # within 10 yd: Hammer of Justice is in the cast
        s.set("Owenheal", hp=10, combat=True, attackers=["W"], pos=(-6, 0, 0))
        d = s.round()
        chain = [(act(d)["spell"], act(d).get("target"))] + fb(d)
        self.assertEqual(d["by"], "Owenlight/rescue/save_healer")
        self.assertLess(chain.index((self.DP, None)), chain.index((HOJ, "W")), chain)
        self.assertNotIn((LOH, "2135"), chain)
        s = self.sim()
        s.ex.unavailable["Divine Protection"] = s.now[0] + 300
        s.mobs.append(mob("W", (-4, 0, 0), "Owenheal"))
        s.set("Owenheal", hp=10, combat=True, attackers=["W"], pos=(-6, 0, 0))
        d = s.round()
        chain = [(act(d)["spell"], act(d).get("target"))] + fb(d)
        self.assertNotIn((LOH, "2135"), chain, "his Lay on Hands is not handed to the paladin")

    def test_surfacing_it_does_not_yield_to_a_rescue_that_cannot_run(self):
        """Follow-up review 2 item 2: 15 s of breath (A_breath acts, the rescue cannot), both in danger: its own save."""
        s = self.sim()
        s.mobs = [mob("M", (1, 0, -10), "Owenlight"), mob("W", (-11, 5, -10), "Owenheal")]
        s.set("Owenheal", hp=10, combat=True, attackers=["W"], pos=(-10, 5, -10))
        s.set("Owenlight", pos=(0, 0, -10))
        s.party["Owenlight"].update(swimming=True, breath={"remaining_sec": 15, "max_sec": 60, "state": "draining"})
        self.assertEqual(s.round()["by"], "Owenlight/self_save")

    def test_breath_above_20_s_or_recovering_it_yields_to_the_rescue(self):
        """Follow-up review 3 item 3: A_breath does not act at 25 s draining or 15 s recovering: the rescue runs and
        Owenheal gets his Lay on Hands first (both in danger; its own Divine Protection only rides behind)."""
        for left, state in ((25, "draining"), (15, "recovering")):
            s = self.sim()
            s.mobs = [mob("M", (1, 0, -10), "Owenlight"), mob("W", (-11, 5, -10), "Owenheal")]
            s.set("Owenheal", hp=10, combat=True, attackers=["W"], pos=(-10, 5, -10))
            s.set("Owenlight", pos=(0, 0, -10))
            s.party["Owenlight"].update(swimming=True, breath={"remaining_sec": left, "max_sec": 60, "state": state})
            d = s.round()
            self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]),
                             ("Owenlight/rescue/save_healer", LOH, "2137"), (left, state))

    def test_stuck_under_water_at_25_s_in_a_fight_it_still_yields_to_the_rescue(self):
        """W3 (Supervisor msg_9405d7109706) surfaces from 30 s on when stuck, but only out of a fight (the fix round of
        review-breath-w1-w5-20261209 item 6: standing still in a fight is no sign of being stuck): here, 10 s still in
        the fight at 25 s, the rescue runs as before W3 (breath_acting follows breath.due)."""
        s = self.sim()
        s.mobs = [mob("M", (1, 0, -10), "Owenlight"), mob("W", (-11, 5, -10), "Owenheal")]
        s.set("Owenheal", hp=10, combat=True, attackers=["W"], pos=(-10, 5, -10))
        s.set("Owenlight", pos=(0, 0, -10))
        s.party["Owenlight"].update(swimming=True, breath={"remaining_sec": 25, "max_sec": 60, "state": "draining"})
        s.guard.memory["breath_track"] = [[s.now[0] - k, [0.0, 0.0, -10.0]] for k in range(10, 0, -1)]   # 10 s still
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"]), ("Owenlight/rescue/save_healer", LOH))
        self.assertNotIn("stuck", [r.get("breath") for r in self.breath_lines(s)])

    def test_surfacing_its_own_save_is_divine_protection_only_while_owenheal_needs_his(self):
        """Follow-up review 3 item 1: 15 s of breath, both in danger: Divine Protection, never its Lay on Hands."""
        s = self.sim()
        s.mobs = [mob("M", (1, 0, -10), "Owenlight"), mob("W", (-11, 5, -10), "Owenheal")]
        s.set("Owenheal", hp=10, combat=True, attackers=["W"], pos=(-10, 5, -10))
        s.set("Owenlight", pos=(0, 0, -10))
        s.party["Owenlight"].update(swimming=True, breath={"remaining_sec": 15, "max_sec": 60, "state": "draining"})
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], fb(d)), ("Owenlight/self_save", self.DP, []))
        s = self.sim()
        s.ex.unavailable["Divine Protection"] = s.now[0] + 300
        s.mobs = [mob("M", (1, 0, -10), "Owenlight"), mob("W", (-11, 5, -10), "Owenheal")]
        s.set("Owenheal", hp=10, combat=True, attackers=["W"], pos=(-10, 5, -10))
        s.set("Owenlight", pos=(0, 0, -10))
        s.party["Owenlight"].update(swimming=True, breath={"remaining_sec": 15, "max_sec": 60, "state": "draining"})
        self.assertNotEqual(act(s.round()).get("target"), "2135", "no Lay on Hands on itself")

    def test_tree_order(self):
        """Supervisor 2026-12-08 (msg_67d193f88234): its own save is the tree's first node, before A_breath."""
        names = [n.name for n in paladin.TREE.children]
        self.assertEqual(names[:2], ["self_save", "A_breath"])
        self.assertEqual(names.count("self_save"), 1)

    def test_an_attacker_beyond_10_yd_is_no_hit_a_falling_hp_is(self):
        """msg_67d193f88234: "有攻击者在 10 码以内，或者最近 2 秒内血量在下降（远程怪在打他）。30 码外只是盯着他的不算"."""
        s = Sim()
        s.mobs = [mob("M", (25, 0, 0), "Owenlight")]       # 25 yd off, on it
        s.set("Owenlight", hp=15, combat=True, attackers=["M"])
        s.now[0] += 3
        for _ in range(2):
            self.assertNotEqual(s.round()["by"], "Owenlight/self_save", "only looking at it from 25 yd")
        s.set("Owenlight", hp=13)                         # a ranged hit
        self.assertEqual(s.round()["by"], "Owenlight/self_save")
        s = Sim()
        s.mobs = [mob("M", (9, 0, 0), "Owenlight")]        # 9 yd: within 10
        s.set("Owenlight", hp=15, combat=True, attackers=["M"])
        s.now[0] += 3
        self.assertEqual(s.round()["by"], "Owenlight/self_save")

    def test_the_line_in_3_s_at_its_loss_rate(self):
        """msg_67d193f88234: "当前低于 20%，或者按掉血速度 3 秒后会低于 20%，就放"."""
        s = Sim()
        s.mobs = [mob("M", (1, 0, 0), "Owenlight")]
        s.set("Owenlight", combat=True, attackers=["M"])
        for _ in range(4):
            s.round()
        for hp in (90, 80, 70, 60, 50):                   # 10 % a second: at 50 %, 20 % in 3 s (not below)
            s.set("Owenlight", hp=hp)
            self.assertNotEqual(s.round()["by"], "Owenlight/self_save", hp)
        s.set("Owenlight", hp=40)                         # 40 % now, 10 % in 3 s
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"]), ("Owenlight/self_save", self.DP))

    def test_under_water_it_saves_itself_unless_surfacing_is_urgent(self):
        """msg_67d193f88234: above 10 s of breath its own save first (the surface move comes with the second action or
        the next round), at 10 s or less surfacing first (its first step the stop_follow, W1 2026-12-09)."""
        for left, first in ((18, "Owenlight/self_save"), (8, "Owenlight/A_breath/unfollow")):
            s = self.sim()
            s.party["Owenlight"].update(swimming=True, breath={"remaining_sec": left, "max_sec": 60,
                                                                "state": "draining"})
            s.set("Owenlight", pos=(0, 0, -10))
            s.mobs = [mob("M", (1, 0, -10), "Owenlight")]
            s.party["Owenlight"].update(swimming=True, breath={"remaining_sec": left, "max_sec": 60,
                                                                "state": "draining"})
            self.assertEqual(s.round()["by"], first, left)


class OneAction(unittest.TestCase):
    def test_one_action_a_round(self):
        s = Sim(buffs=False)
        s.mobs = [mob("A", (1, 0, 0), "Owentank"), mob("W", (-11, 5, 0), "Owenheal")]
        s.set("Owentank", combat=True, target="A")
        s.set("Owenheal", hp=12)
        for i in range(12):
            if i == 6:
                s.mobs = [mob("A", (1, 0, 0), "Owentank")]   # W dead: buffs, then the assist
            s.round()
            self.assertLessEqual(len([c for c in s.sent if c[0] != "cast"]), 1)
            self.assertTrue(all(c[0] == "cast" for c in s.sent) or len(s.sent) == 1, s.sent)


if __name__ == "__main__":
    unittest.main()
