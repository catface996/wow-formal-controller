"""The executor's calls on collector/mcp.py's kept connection (keep-alive, Supervisor msg_e81509ec6635), against the
local fake MCP server of collector/tests/test_mcp.py (never the game's), and the guard summary's mcp_conn. Run from
the project root:
    python -m unittest discover -s decide/tests -t ."""
import json
import tempfile
import time
import unittest
from pathlib import Path

from collector import mcp
from collector.tests.test_mcp import Base as FakeServerCase
from decide import runner
from decide.execute import Executor
from decide.tree import Group


class ExecutorOnKeptConnection(FakeServerCase):
    def executor(self):
        return Executor("wow_test", client_factory=lambda server: self.client())

    def test_the_guards_calls_share_one_connection(self):
        ex = self.executor()
        for t in ("7", "8", "9"):
            self.assertTrue(ex.execute({"do": "attack", "target": t})["ok"])
        self.assertEqual(ex.client.counts.get("connects"), 1)
        self.assertEqual((self.srv.connections, self.srv.sessions), (1, 1))

    def test_an_events_timeout_keeps_the_session_and_the_next_call_reads_its_own_answer(self):
        """read_events' 1 s timeout (here 0.3 s) applies to the kept socket; the late answer dies with the closed
        connection; the cast after it goes out on the same session, on a new connection, and reads its own answer."""
        self.srv.tools["events"] = ("slow", 1.0)
        ex = self.executor()
        self.assertTrue(ex.execute({"do": "stop_attack"})["ok"])
        client = ex.client
        t0 = time.monotonic()
        ok, err = ex.read_events(timeout=0.3)
        self.assertLess(time.monotonic() - t0, 0.9)
        self.assertEqual((ok, err.startswith("transport: TimeoutError")), (False, True), err)
        self.assertIs(ex.client, client, "the session is kept")
        self.assertEqual(client.timeout, mcp.TIMEOUT_S, "the call's timeout was only for that call")
        res = ex.execute({"do": "attack", "target": "9"})
        self.assertTrue(res["ok"])
        self.assertIn("'target': '9'", res["reply"])
        self.assertEqual((self.srv.connections, self.srv.sessions, client.counts.get("error")), (2, 1, 1))

    def test_a_move_whose_answer_was_lost_is_not_sent_twice(self):
        self.srv.tools["move_to"] = "drop"
        ex = self.executor()
        res = ex.execute({"do": "move", "pos": [1, 2, 3]})
        self.assertEqual((res["ok"], res["why"]), (False, "transport"))
        self.assertEqual(len(self.srv.calls("move_to")), 1)
        self.assertIsNone(ex.client, "dropped: a new session next call, as before")

    def test_stop_follow_at_exit_uses_its_short_timeout(self):
        self.srv.tools["stop_follow"] = ("slow", 2.0)
        ex = self.executor()
        ex.execute({"do": "stop_attack"})
        t0 = time.monotonic()
        res = ex.stop_follow_now(timeout=0.3)
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertEqual((res["ok"], res["why"]), (False, "transport"))


class Summary(unittest.TestCase):
    def test_the_minute_summary_counts_this_guards_connections(self):
        tmp = Path(tempfile.mkdtemp())
        g = runner.Guard("Owenheal", Group("T"), None, in_path=tmp / "in.json", out_path=tmp / "out.json",
                         log_dir=tmp / "logs", clock=lambda: 1000.0, sleep=lambda s: None, out=lambda s: None)
        g.stats.update(passes=1, ms=[0.1])
        for k in ("requests", "requests", "connects", "idle"):
            mcp.COUNTS.add(k)
        g.summary(force=True)
        g.stats.update(passes=1, ms=[0.1])
        g.summary(force=True)
        sums = [json.loads(x)["summary"] for x in (tmp / "logs" / "decide_Owenheal.jsonl").read_text(
            encoding="utf-8").splitlines() if '"summary"' in x]
        self.assertEqual(sums[0]["mcp_conn"], {"requests": 2, "connects": 1, "reconnects": 1, "why": {"idle": 1}})
        self.assertNotIn("mcp_conn", sums[1], "nothing sent in the second minute")


if __name__ == "__main__":
    unittest.main()
