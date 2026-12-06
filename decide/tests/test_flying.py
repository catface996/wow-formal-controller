"""On a flight path the guard does not decide (user 2026-12-04: "在飞行模式，就不要做决策了"; live 16:01:45-16:02:05:
Owenheal and Owenfrost sent follow / move_to every round, all refused "you're on a flight path"). Aboard a ship,
zeppelin, tram or elevator neither (user 2026-12-04: "坐船，坐电梯等都不需要决策"; status.transport.on). A crowd-
controlled character still decides ("被控制也可以做决策"). Run from the project root:
python -m unittest discover -s decide/tests -t ."""
import tempfile
import unittest
from pathlib import Path

from collector import record as record_mod, runner as collector_runner, snapshot
from common import indicators
from common.tests.test_common import member
from decide import runner
from decide.context import Context
from decide.execute import Executor
from decide.tests.test_decide import FakeGame, guard_info
from decide.tree import Group, Rule

FLIGHT = "follow: {'error': \"you're on a flight path — you can't follow until you land (poll status.flying)\", 'ok': False}"


def flying_member(name, **kw):
    m = member(name, **kw)
    m["flying"] = True
    return m


def aboard_member(name, **kw):
    m = member(name, **kw)
    m["transport"] = True
    return m


class Guard(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.now = [1000.5]
        self.tree = Group("T", Rule("go", lambda c: True, lambda c: {"do": "follow", "target": "2136"}))
        self.game = FakeGame()
        self.g = runner.Guard("Owenheal", self.tree,
                              Executor("wow_owenzc", client_factory=self.game.client, clock=lambda: self.now[0]),
                              in_path=self.tmp / "Owenheal.json", out_path=self.tmp / "out.json", log_dir=self.tmp / "logs",
                              clock=lambda: self.now[0], sleep=lambda s: None, out=lambda s: None)

    def step(self, **over):
        info = guard_info(**over)
        info["ts"] = self.now[0]                             # fresh: the gate's first check skips stale rounds
        info.setdefault("source", {})["ts"] = self.now[0]
        return self.g.step(info)

    def test_flying_only_watches_and_keeps_memory(self):
        self.g.memory["kept"] = 1
        d = self.step(Owenheal=flying_member("Owenheal"))
        self.assertEqual((d["action"], d["by"], d["observe"]), (None, "observe", "flying"))
        self.assertEqual([c for c in self.game.calls if c[0] == "follow"], [])
        self.now[0] += 30.0                                   # a long flight: memory is not forgotten
        self.step(Owenheal=flying_member("Owenheal"))
        self.assertEqual(self.g.memory.get("kept"), 1)
        d = self.step(Owenheal=member("Owenheal"))           # landed
        self.assertEqual((d["observe"], d["action"]["do"]), (None, "follow"))
        log = (self.tmp / "logs" / "decide_Owenheal.jsonl").read_text(encoding="utf-8")
        self.assertIn('"observe": "flying"', log)
        self.assertIn('"was": "flying"', log)

    def test_a_flight_path_refusal_watches_for_a_while(self):
        self.game.fail["follow"] = FLIGHT
        d = self.step()
        self.assertFalse(d["result"]["ok"])
        for _ in range(4):                                    # within FLYING_PROBE_S: watch, send nothing
            self.now[0] += 1.0
            d = self.step()
            self.assertEqual(d["observe"], "flying")
        sent = len([c for c in self.game.calls if c[0] == "follow"])
        self.assertEqual(sent, 1)
        self.now[0] += 1.5                                    # 5 s on: try again
        self.game.fail.clear()
        d = self.step()
        self.assertEqual((d["observe"], d["result"]["ok"]), (None, True))


    def test_aboard_a_transport_only_watches_and_keeps_memory(self):
        self.g.memory["kept"] = 1
        d = self.step(Owenheal=aboard_member("Owenheal"))
        self.assertEqual((d["action"], d["by"], d["observe"]), (None, "observe", "transport"))
        self.now[0] += 60.0                                   # a long boat ride: memory is not forgotten
        self.step(Owenheal=aboard_member("Owenheal"))
        self.assertEqual(self.g.memory.get("kept"), 1)
        self.assertEqual([c for c in self.game.calls if c[0] == "follow"], [])
        d = self.step(Owenheal=member("Owenheal"))           # off the boat
        self.assertEqual((d["observe"], d["action"]["do"]), (None, "follow"))
        log = (self.tmp / "logs" / "decide_Owenheal.jsonl").read_text(encoding="utf-8")
        self.assertIn('"observe": "transport"', log)
        self.assertIn('"was": "transport"', log)

    def test_crowd_controlled_still_decides(self):
        stunned = member("Owenheal")
        stunned["auras"] = [{"name": "Hammer of Justice", "type": "debuff"}, {"name": "Fear", "type": "debuff"}]
        d = self.step(Owenheal=stunned)
        self.assertEqual((d["observe"], d["action"]["do"]), (None, "follow"))


class Data(unittest.TestCase):
    def test_collector_and_indicators_carry_the_flag(self):
        m = indicators.member(dict(member("Owenheal"), flying=True))
        self.assertTrue(m["flying"])
        self.assertIn("flying", record_mod.MEMBER_KEYS)

    def test_collector_reads_transport_on(self):
        self.assertIn("transport", record_mod.MEMBER_KEYS)
        self.assertIn("transport", collector_runner.STATUS_FIELDS)
        self.assertIs(record_mod._aboard({"transport": {"on": True, "name": "The Bravery"}}), True)
        self.assertIs(record_mod._aboard({"transport": {"on": False}}), False)
        self.assertIsNone(record_mod._aboard({"map": 0}))
        self.assertIsNone(record_mod._aboard(None))
        self.assertTrue(indicators.member(dict(member("Owenheal"), transport=True))["transport"])
        self.assertFalse(indicators.member(member("Owenheal"))["transport"])

    def test_a_member_aboard_is_away_for_the_others(self):
        info = guard_info(Owentank=aboard_member("Owentank"))
        c = Context(info, now=1000.5)
        self.assertIn("Owentank", c.away)
        self.assertNotEqual((c.main or {}).get("name"), "Owentank", "the main on a boat is no main here")

    def test_a_flying_member_is_away_for_the_others(self):
        info = guard_info(Owentank=flying_member("Owentank"))
        c = Context(info, now=1000.5)
        self.assertIn("Owentank", c.away)
        self.assertNotEqual((c.main or {}).get("name"), "Owentank", "the main on a flight path is no main here")


if __name__ == "__main__":
    unittest.main()
