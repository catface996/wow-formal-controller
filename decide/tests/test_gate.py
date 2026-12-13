"""The no-action gate (decide/gate.py; user 2026-12-06: "应该是先根据数据判断是否不需要动作 ... 封装到一个方法中或者责任链中";
"不需要做动作的判断，是熔断逻辑，只要有一种情况满足，就不需要再判断其他不需要做动作的场景了，比如死亡，就不需要再判断是否在飞行").
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from decide import gate, runner
from decide.execute import Executor
from decide.tests.test_decide import FakeGame, guard_info, member
from decide.tree import Group, Rule


class Chain(unittest.TestCase):
    def guard(self):
        class G:
            name, last = "Owenheal", None

            def legacy_running(self, now):
                return None
        return G()

    def info(self, **over):
        info = guard_info(**over)
        info["ts"] = info["source"]["ts"] = 1000.0
        return info

    def test_the_order(self):
        self.assertEqual([c.__name__ for c in gate.CHAIN],
                         ["stale", "paused_legacy", "dead", "unreadable", "flying", "transport", "no_position"])

    def test_the_first_stop_ends_the_judging(self):
        """Dead on a flight path: "dead", and the flying check is never asked."""
        asked = []

        def spy(name, stop=None):
            def check(g, info, now):
                asked.append(name)
                return stop
            return check
        chain = (spy("a"), spy("b", gate.Stop("b", "keep", {})), spy("c"))
        self.assertEqual(gate.first_stop(self.guard(), {}, 0.0, chain).why, "b")
        self.assertEqual(asked, ["a", "b"])
        m = member("Owenheal", alive=False)
        m["flying"] = True
        stop = gate.first_stop(self.guard(), self.info(Owenheal=m), 1000.0)
        self.assertEqual((stop.why, stop.memory), ("dead", "now"))

    def test_each_case(self):
        g = self.guard()
        self.assertIsNone(gate.first_stop(g, self.info(), 1000.0), "alive, fresh, on foot, where it is: the tree runs")
        self.assertEqual(gate.first_stop(g, self.info(), 1010.0).why, "stale")
        cases = {"ghost": member("Owenheal", alive=False, life="ghost"), "unreadable": member("Owenheal", ok=False)}
        for why, m in cases.items():
            self.assertEqual(gate.first_stop(g, self.info(Owenheal=m), 1000.0).why, why)
        for flag in ("flying", "transport"):
            m = member("Owenheal")
            m[flag] = True
            self.assertEqual(gate.first_stop(g, self.info(Owenheal=m), 1000.0).why, flag)
        m = member("Owenheal")
        m["pos"] = None
        self.assertEqual(gate.first_stop(g, self.info(Owenheal=m), 1000.0).why, "no_position")
        g.last = {"result": {"ok": False, "error": "move: ERR you're on a flight path"}, "t": 998.0}
        self.assertEqual(gate.first_stop(g, self.info(), 1000.0).why, "flying", "refused for a flight path 2 s ago")
        g.legacy_running = lambda now: [{"file": "heal_guard.pid", "pid": 42}]
        stop = gate.first_stop(g, self.info(), 1000.0)
        self.assertEqual((stop.why, stop.extra["legacy"][0]["pid"]), ("paused_legacy", 42))

    @staticmethod
    def aboard(bar=None, age=0.5, swimming=True, transport=True):
        m = member("Owenheal")
        m["transport"], m["swimming"], m["status_age_s"], m["breath"] = transport, swimming, age, bar
        return m

    def test_the_transport_stop_lets_a_draining_bar_through(self):
        """small-3 item 3 kept a draining bar aboard to a note; since 2026-12-13 (wow commander msg_368187ba1c48 /
        msg_617efcead327: Owenfrost off the ship into the water at Menethil, the flag on again, the stop held every
        round, drowned) a draining bar (a fresh status) is no stop: the tree runs, only its A_breath may act
        (guard.aboard_drain holds the note, the seconds left counted down by the status's age)."""
        g = self.guard()
        drain = {"remaining_sec": 40.0, "max_sec": 60, "state": "draining"}
        self.assertIsNone(gate.first_stop(g, self.info(Owenheal=self.aboard(drain)), 1001.0))
        n = g.aboard_drain
        self.assertEqual((n["breath"], n["gate"], n["left_s"], n["max_s"], n["age_s"], n["swimming"], n["stage"], n["level"]),
                         ("aboard", "transport", 38.5, 60, 1.5, True, 1, "提示"))
        self.assertEqual(n["at"], [0.0, 0.0, 0.0])
        self.assertIsNone(gate.first_stop(g, self.info(Owenheal=self.aboard(dict(drain, remaining_sec=21.0))), 1001.0))
        self.assertEqual((g.aboard_drain["left_s"], g.aboard_drain["stage"], g.aboard_drain["level"]), (19.5, 3, "警告"))
        for bar, age in (({"remaining_sec": 40.0, "max_sec": 60, "state": "recovering"}, 0.5), (None, 0.5),
                         (drain, 9.5)):
            stop = gate.first_stop(g, self.info(Owenheal=self.aboard(bar, age=age)), 1001.0)
            self.assertEqual((stop.why, stop.note), ("transport", None), (bar, age))
        self.assertIsNone(gate.first_stop(g, self.info(Owenheal=self.aboard(drain, transport=False)), 1001.0),
                          "under water on foot: the tree runs (breath.py), no gate stop")
        self.assertIsNone(gate.Stop("x", "keep", {}).note, "the other stops carry no note")
        with mock.patch.object(gate.breath, "bar", side_effect=ValueError("bad bar")):
            stop = gate.first_stop(g, self.info(Owenheal=self.aboard(drain)), 1001.0)
        self.assertEqual((stop.why, stop.memory, stop.note["breath"], stop.note["error"]),
                         ("transport", "keep", "log_error", "ValueError: bad bar"), "a note that fails is a log_error")


class InTheGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.now = [1000.0]
        tree = Group("T", Rule("go", lambda c: True, lambda c: {"do": "follow", "target": "2136"}))
        self.g = runner.Guard("Owenheal", tree, Executor("wow_owenzc", client_factory=FakeGame().client,
                                                         clock=lambda: self.now[0]),
                              in_path=self.tmp / "Owenheal.json", out_path=self.tmp / "out.json",
                              log_dir=self.tmp / "logs", clock=lambda: self.now[0], sleep=lambda s: None,
                              out=lambda s: None)

    def step(self, **over):
        info = guard_info(**over)
        info["ts"] = info["source"]["ts"] = self.now[0]
        d = self.g.step(info)
        self.now[0] += 1.0
        return d

    def test_no_position_is_a_gate_stop_now(self):
        """Was each tree's A_no_pos node: now the gate's last check, logged once, memory kept."""
        m = member("Owenheal")
        m["pos"] = None
        self.g.memory["kept"] = 1
        for _ in range(3):
            d = self.step(Owenheal=dict(m))
            self.assertEqual((d["action"], d["by"], d["observe"]), (None, "observe", "no_position"))
        self.assertEqual(self.g.memory.get("kept"), 1)
        d = self.step()
        self.assertEqual((d["observe"], d["action"]["do"]), (None, "follow"))
        log = [json.loads(x) for x in (self.tmp / "logs" / "decide_Owenheal.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([x["observe"] for x in log if "observe" in x], ["no_position", "end"])

    def test_the_memory_as_each_stop_says(self):
        self.g.memory["kept"] = 1
        self.step(Owenheal=member("Owenheal", ok=False))
        self.assertEqual(self.g.memory.get("kept"), 1, "unreadable one round: kept")
        for _ in range(6):
            self.step(Owenheal=member("Owenheal", ok=False))
        self.assertNotIn("kept", self.g.memory, "unreadable 6 s: forgotten")
        self.g.memory["kept"] = 1
        self.step(Owenheal=member("Owenheal", alive=False))
        self.assertNotIn("kept", self.g.memory, "dead: forgotten at once")

    def test_aboard_a_draining_bar_leaves_the_transport_a_recovering_one_is_the_stop(self):
        """2026-12-13 (wow commander msg_368187ba1c48 / msg_617efcead327): aboard with the bar draining the tree runs
        and its A_breath leaves the transport first; aboard with the bar recovering (or none): the stop, nothing done,
        memory kept."""
        drain = {"remaining_sec": 49.0, "max_sec": 60, "state": "draining"}
        rec = {"remaining_sec": 50.0, "max_sec": 60, "state": "recovering"}
        self.g.memory["kept"] = 1
        d = self.step(Owenheal=Chain.aboard(rec))
        self.assertEqual((d["observe"], d["action"]), ("transport", None))
        self.assertEqual(self.g.memory.get("kept"), 1)
        d = self.step(Owenheal=Chain.aboard(drain))
        # this test's tree (T/go) has no A_breath: its follow is held, nothing else may act aboard (the real trees'
        # A_breath leaves the transport: test_breath.AboardDrowning)
        self.assertEqual((d["observe"], d["action"], d["by"]), (None, None, "Owenheal/aboard_drain"))
        log = [json.loads(x) for x in (self.tmp / "logs" / "decide_Owenheal.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(x["by"], x["do"]) for x in log if x.get("aboard_drain") == "held"], [("T/go", "follow")])

    def test_a_note_that_failed_then_the_breath_line_are_two_lines(self):
        """review-small3-20261210 item 7 r15: the note's key carries its kind: in one transport episode a note that
        failed (its log_error line, twice the same: one line) and then the bar's aboard line are two lines."""
        drain = {"remaining_sec": 49.0, "max_sec": 60, "state": "draining"}
        with mock.patch.object(gate.breath, "bar", side_effect=ValueError("bad bar")):
            self.step(Owenheal=Chain.aboard(drain))
            self.step(Owenheal=Chain.aboard(drain))
        self.step(Owenheal=Chain.aboard(drain))
        self.step(Owenheal=Chain.aboard(drain))
        log = [json.loads(x) for x in (self.tmp / "logs" / "decide_Owenheal.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([x["breath"] for x in log if "breath" in x][0], "log_error", "one log_error line")
        self.assertEqual([x["breath"] for x in log if "breath" in x].count("log_error"), 1)
        self.assertTrue([x for x in log if x.get("aboard_drain") == "held"], "then the bar: the tree runs, held")
        self.assertEqual([x["observe"] for x in log if "observe" in x], ["transport", "end"])


if __name__ == "__main__":
    unittest.main()
