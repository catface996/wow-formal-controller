"""The no-target watch (decide/notarget.py, Supervisor msg_a988fd77cfd8 F2): one log line when a guard's own character
is in a fight and its tree has had nothing to hit for 5 s, at most one in 10 s; never an action.
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from decide import notarget, runner
from decide.tests.test_tank import Sim, act, mob
from decide.tree import Group
from decide.trees import TREES

IDS = {"Owentank": "2136", "Owenlight": "2135", "Owenheal": "2137", "Owenfrost": "2138", "Owenblade": "2139"}


def lines(s):
    path = s.tmp / "logs" / "decide_Owentank.jsonl"
    return [d for d in (json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()) if "no_target" in d]


def hit_by_a_dead_mob(s):
    """The tank in combat, hit by A, which the server called dead a second ago: its tree leaves A out (drop_dead) and
    stands in C_fight/no_target, as all five did at Gnomeregan 03:55 (there for the hp 0 rule, F1)."""
    s.set("Owentank", combat=True, attackers=["A"])
    s.mobs = [mob("A", (2, 0, 0), "Owentank")]
    s.guard.memory["dead"] = {"A": s.now[0] - 1.0}


class Tank(unittest.TestCase):
    def test_a_line_after_5_s_then_one_every_10_s(self):
        s = Sim()
        hit_by_a_dead_mob(s)
        got = []
        for _ in range(17):                                   # 1000 .. 1016
            t = s.now[0]
            d = s.round()
            self.assertEqual((d["by"], d["action"]), ("Owentank/C_fight/no_target", None))
            got += [(t, x["no_target"]) for x in lines(s)[len(got):]]
        self.assertEqual([t for t, _ in got], [1005.0, 1015.0], "5 s after the first no-target round, then 10 s")
        line = got[0][1]
        self.assertEqual((line["since_s"], line["node"], line["why"], line["combat"], line["attacked"]),
                         (5.0, "Owentank/C_fight/no_target", None, True, True))
        self.assertEqual(line["attackers"], [{"id": "A", "name": "Mob", "on": "Owentank", "seen": True, "listed": False,
                                              "dead": True}], "what the data says, and that the tree left it out")
        self.assertEqual(got[1][1]["since_s"], 15.0)

    def test_a_round_with_a_target_starts_the_clock_again(self):
        s = Sim()
        hit_by_a_dead_mob(s)
        for _ in range(4):                                    # 1000 .. 1003: no target
            s.round()
        s.guard.memory.pop("dead")
        d = s.round()                                         # 1004: A is back in the list: the lock, attacked
        self.assertEqual((act(d).get("do"), act(d).get("target")), ("attack", "A"))
        s.guard.memory["dead"] = {"A": s.now[0]}              # 1005: the server says dead again
        times = []
        for _ in range(8):                                    # 1005 .. 1012
            t = s.now[0]
            s.round()
            times += [t] * (len(lines(s)) - len(times))
        self.assertEqual(times, [1010.0], "5 s from 1005, not from 1000")

    def test_no_line_out_of_a_fight_or_without_attackers(self):
        s = Sim()
        hit_by_a_dead_mob(s)
        s.set("Owentank", combat=False, attackers=[])         # A listed as on the tank, but nobody's attackers
        for _ in range(8):
            s.round()
        self.assertEqual(lines(s), [])
        s = Sim()
        hit_by_a_dead_mob(s)
        for _ in range(4):
            s.round()
        s.set("Owentank", combat=False, attackers=[])         # the fight is over for a round: the clock is cleared
        s.round()
        s.set("Owentank", combat=True, attackers=["A"])
        times = []
        for _ in range(7):                                    # 1005 .. 1011
            t = s.now[0]
            s.round()
            times += [t] * (len(lines(s)) - len(times))
        self.assertEqual(times, [1010.0])

    def test_a_gate_stop_clears_the_clock(self):
        s = Sim()
        hit_by_a_dead_mob(s)
        for _ in range(4):                                    # 1000 .. 1003: no target
            s.round()
        s.party["Owentank"]["ok"] = False                      # 1004: its read failed: the gate stops the round
        d = s.round()
        self.assertEqual(d["by"], "observe")
        s.party["Owentank"]["ok"] = True
        times = []
        for _ in range(7):                                    # 1005 .. 1011
            t = s.now[0]
            s.round()
            times += [t] * (len(lines(s)) - len(times))
        self.assertEqual(times, [1010.0])

    def test_the_actions_are_the_same_without_the_watch(self):
        """F2 is a log line only: the same rounds with the watch off (no guard in NODES) send the same actions."""
        def run(nodes):
            with mock.patch.object(notarget, "NODES", nodes):
                s = Sim()
            hit_by_a_dead_mob(s)
            out = []
            for i in range(14):
                if i == 7:
                    s.guard.memory.pop("dead")
                if i == 10:
                    s.guard.memory["dead"] = {"A": s.now[0]}
                d = s.round()
                out.append((d["by"], d["action"], s.sent))
            return out, lines(s)
        on, on_lines = run(dict(notarget.NODES))
        off, off_lines = run({})
        self.assertEqual(on, off)
        self.assertEqual((len(on_lines), off_lines), (1, []))


class Ctx:
    """What the watch reads of a pass."""

    def __init__(self, name, combat=True, attackers=(("M", "Owentank", True),), mobs=("M",), flags=None):
        self.name, self.away, self.memory = name, set(), {}
        self.members = {n: {"id": i, "state": "alive", "combat": combat, "attacked": False} for n, i in IDS.items()}
        self.collected = {n: {"ok": True, "attackers": [{"id": a, "name": "Mob " + a, "seen": seen}
                                                         for a, on, seen in attackers if on == n]} for n in IDS}
        self.members[name]["attacked"] = bool(self.collected[name]["attackers"])
        self.my = self.members[name]
        self.mobs = [{"id": m} for m in mobs]
        self.flags = dict(flags or {})


class Unit(unittest.TestCase):
    def test_other_rounds_leave_the_clock_as_it_is(self):
        """The paladin's buff rounds between its assist/idle rounds (03:55:56-03:56:17) neither start nor clear it."""
        w, t = notarget.Watch("Owenlight"), 100.0
        idle = ("Owenlight/assist/idle", [None, None])
        buff = ("Owenlight/buffs", [{"do": "cast", "spell": 1, "target": IDS["Owentank"]}, None])
        got = []
        for by, acts in (idle, idle, buff, idle, buff, idle, idle, idle):
            got.append(w.round(Ctx("Owenlight", flags={"tgt": None, "tgt_hold": "idle"}), by, acts, t))
            t += 1.0
        self.assertEqual([g is not None for g in got], [False] * 5 + [True, False, False])
        self.assertEqual((got[5]["no_target"]["since_s"], got[5]["no_target"]["why"]), (5.0, "idle"))

    def test_with_a_target(self):
        w = notarget.Watch("Owenfrost")
        idle = "Owenfrost/C_fight/C6_nothing"
        w.round(Ctx("Owenfrost", flags={"tgt": None}), idle, [None, None], 100.0)
        self.assertEqual(w.since, 100.0)
        for flags, by, acts, mem in (
                ({"tgt": {"id": "M"}}, idle, [None, None], {}),                                 # its target flag
                ({"tgt": None}, "Owenfrost/C_fight/C3_rescue", [{"do": "cast", "spell": 1, "target": "M"}, None], {}),
                ({"tgt": None}, "Owenfrost/C_fight/x", [None, {"do": "attack", "target": "M"}], {}),   # second action
                ({"tgt": None}, "Owenfrost/C_fight/x", [None, None], {"attacking": "M"})):     # auto-attack on a mob
            w.since = 100.0
            c = Ctx("Owenfrost", flags=flags)
            c.memory.update(mem)
            w.round(c, by, acts, 101.0)
            self.assertIsNone(w.since, (flags, by, acts, mem))
        w.since = 100.0
        c = Ctx("Owenfrost", flags={"tgt": None}, mobs=())
        c.memory["attacking"] = "M"                     # on a mob that is not in the round's list: no target
        w.round(c, "Owenfrost/C_fight/x", [None, None], 101.0)
        self.assertEqual(w.since, 100.0)

    def test_its_own_fight_and_somebody_attacked_are_both_needed(self):
        idle = "Owenblade/C_fight/C5_assist/no_target"
        for c, what in ((Ctx("Owenblade", combat=False), "the tank attacked, the rogue neither in combat nor hit"),
                        (Ctx("Owenblade", attackers=()), "in combat, nobody here has attackers")):
            w = notarget.Watch("Owenblade")
            c.flags["assist"] = None
            got = [w.round(c, idle, [None, None], 100.0 + t) for t in range(12)]
            self.assertEqual((got.count(None), w.since), (12, None), what)
        c = Ctx("Owenblade", combat=False, attackers=(("M", "Owenblade", True),), flags={"assist": None})
        w = notarget.Watch("Owenblade")
        got = [w.round(c, idle, [None, None], 100.0 + t) for t in range(6)]
        self.assertIsNotNone(got[5], "not in combat but hit itself: watched")

    def test_attackers_of_members_here_alive_each_once(self):
        c = Ctx("Owenblade", attackers=(("M", "Owentank", True), ("M", "Owenheal", False), ("W", "Owenheal", False),
                                        ("X", "Owenfrost", True), ("Y", "Owenlight", True)))
        c.away = {"Owenfrost"}
        c.members["Owenlight"]["state"] = "dead"
        c.members["Owenblade"]["combat"] = True
        got = notarget.attackers(c)
        self.assertEqual(sorted((a["id"], a["on"], a["seen"]) for a in got),
                         [("M", "Owentank", True), ("W", "Owenheal", False)])

    def test_dead_also_for_one_only_a_status_lists(self):
        """drop_dead's flags["dead"] holds only listed mobs; the server's word on an unlisted one is in memory."""
        w = notarget.Watch("Owenblade")
        c = Ctx("Owenblade", attackers=(("M", "Owentank", True), ("W", "Owenheal", False)), mobs=(),
                flags={"assist": None, "dead": {"M"}})
        c.memory["dead"] = {"W": 99.0}
        w.round(c, "Owenblade/C_fight/C5_assist/no_target", [None, None], 100.0)
        line = w.round(c, "Owenblade/C_fight/C5_assist/no_target", [None, None], 105.0)["no_target"]
        self.assertEqual([(a["id"], a["listed"], a["dead"]) for a in line["attackers"]],
                         [("M", False, True), ("W", False, True)])

    def test_the_runner_passes_the_second_action(self):
        """decide/runner.py Guard.no_target: the round's second action counts as well (a buff first, then an attack:
        the paladin's pair)."""
        tmp = Path(tempfile.mkdtemp())
        g = runner.Guard("Owenlight", TREES["Owenlight"], None, in_path=tmp / "in.json", out_path=tmp / "out.json",
                         log_dir=tmp / "logs", out=lambda s: None)
        c = Ctx("Owenlight", flags={"tgt": None})
        buff = {"do": "cast", "spell": 1, "target": IDS["Owentank"]}
        g.notarget.since = 100.0
        g.no_target(c, {"by": "Owenlight/buffs", "action": buff}, None, 101.0)
        self.assertEqual(g.notarget.since, 100.0, "a buff alone: left as it is")
        g.no_target(c, {"by": "Owenlight/buffs", "action": buff}, {"action": {"do": "attack", "target": "M"}}, 102.0)
        self.assertIsNone(g.notarget.since, "the second action is an attack: a target")
        g.notarget.since = 100.0
        g.no_target(None, {"by": "observe", "action": None}, None, 103.0)
        self.assertIsNone(g.notarget.since, "a gate stop")

    def test_the_healer_is_not_watched(self):
        w = notarget.Watch("Owenheal")
        for t in range(20):
            self.assertIsNone(w.round(Ctx("Owenheal"), "Owenheal/C_fight/C6_nothing", [None, None], 100.0 + t))

    def test_the_nodes_are_in_the_trees(self):
        def paths(node, path):
            out = {path}
            for ch in getattr(node, "children", ()):
                out |= paths(ch, f"{path}/{ch.name}")
            return out
        for name, (node, _flag, _why) in notarget.NODES.items():
            tree = TREES[name]
            self.assertIsInstance(tree, Group)
            self.assertIn(node, paths(tree, tree.name), name)


if __name__ == "__main__":
    unittest.main()
