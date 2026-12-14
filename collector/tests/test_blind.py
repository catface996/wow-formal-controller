"""How long the collector has not seen the party (wow commander 2026-12-14 msg_0e06f5859ea9): collector/blind.py and
its wiring in collector/runner.py. 2026-12-14 02:42-02:49 the collector saw none of the five for 35-40 s a minute
while the guards' "stale" stayed 0. python -m unittest discover -s collector/tests -t ."""
import json
import unittest

from collector import blind, orca
from collector.tests.test_orca import H1, registry

NAMES = ["Owentank", "Owenheal"]
OK = {"ok": True, "error": None}
BUSY = {"ok": False, "error": "look: {'code': 'server_busy', 'error': 'server busy: ...'}"}
OFF = {"ok": False, "error": "look: not in world — enter_world first"}
BAD = {"ok": False, "error": "connect: HTTPError: HTTP Error 502: Bad Gateway"}


def feed(w, t, a, b=None):
    return w.feed({"Owentank": a, "Owenheal": a if b is None else b}, float(t))


class Fields(unittest.TestCase):
    def test_last_ok_and_blind_s(self):
        w = blind.BlindWatch(NAMES)
        f, ev = feed(w, 0, OK)
        self.assertEqual(f, {"blind_s": 0.0, "last_ok_s": {"Owentank": 0.0, "Owenheal": 0.0}})
        f, _ = feed(w, 1, BUSY, OK)
        self.assertEqual((f["blind_s"], f["last_ok_s"]["Owentank"]), (0.0, 1.0), "one seen: the party is not blind")
        f, _ = feed(w, 2, BUSY)
        self.assertEqual(f["blind_s"], 1.0, "the last good read of anyone was at 1")
        self.assertEqual(f["last_ok_s"], {"Owentank": 2.0, "Owenheal": 1.0})

    def test_never_read(self):
        """review-detach-blind 1: a collector restarted during an outage (502 / not in world) reads nobody from its
        first round: blind_s is the spell's age (a number the guards count), not null."""
        w = blind.BlindWatch(NAMES)
        f, _ = feed(w, 0, OFF)
        self.assertEqual(f, {"blind_s": 0.0, "last_ok_s": {"Owentank": None, "Owenheal": None}})
        f, ev = feed(w, 4, OFF)
        self.assertEqual(f["blind_s"], 4.0)
        self.assertEqual([e["blind"] for e in ev], ["begin"])

    def test_causes(self):
        self.assertEqual([blind.cause_of(x["error"]) for x in (BUSY, OFF, BAD)], ["busy", "not_in_world", "502"])
        self.assertEqual(blind.cause_of("timed out"), "timeout")
        self.assertEqual(blind.cause_of("x"), "other")


class Spells(unittest.TestCase):
    def test_a_short_gap_is_nothing_three_seconds_begins(self):
        """A spell counts from the last good read: under START_S (3) nothing, at 3 s one begin."""
        w = blind.BlindWatch(NAMES)
        feed(w, 0, OK)
        self.assertEqual(feed(w, 1, BUSY)[1] + feed(w, 2, BUSY)[1], [])
        _, ev = feed(w, 3, OK)
        self.assertEqual(ev, [], "seen again before 3 s: no end either (no begin)")
        w = blind.BlindWatch(NAMES)
        feed(w, 0, OK)
        feed(w, 1, BUSY)
        feed(w, 2, BUSY)
        self.assertEqual(feed(w, 2.9, BUSY)[1], [])
        self.assertEqual(feed(w, 3.0, BUSY)[1][0]["blind"], "begin")

    def test_begin_tell_end_once_each(self):
        w = blind.BlindWatch(NAMES)
        feed(w, 0, OK)
        evs = []
        for t in range(1, 16):
            evs += feed(w, t, BUSY if t < 13 else OFF)[1]
        self.assertEqual([e["blind"] for e in evs], ["begin", "tell"], "one begin, one tell, no repeats")
        self.assertEqual(evs[0]["after_s"], 3.0)
        self.assertEqual(evs[1]["after_s"], 10.0)
        _, end = feed(w, 16, OK)
        self.assertEqual([e["blind"] for e in end], ["end"])
        self.assertEqual(end[0]["after_s"], 16.0)
        self.assertEqual(end[0]["causes"], {"busy": 24, "not_in_world": 6})
        self.assertTrue(end[0]["told"])
        self.assertEqual(feed(w, 17, OK)[1], [], "seen again: nothing more")

    def test_a_spell_under_ten_seconds_is_not_told(self):
        w = blind.BlindWatch(NAMES)
        feed(w, 0, OK)
        evs = []
        for t in range(1, 8):
            evs += feed(w, t, BUSY)[1]
        evs += feed(w, 8, OK)[1]
        self.assertEqual([e["blind"] for e in evs], ["begin", "end"])
        self.assertFalse(evs[-1]["told"])

    def test_the_02_52_log_out(self):
        """02:51:43 502, 02:52:41 on not in world: one spell, both causes, told once."""
        w = blind.BlindWatch(NAMES)
        feed(w, 0, OK)
        evs = []
        for t in range(1, 60):
            evs += feed(w, t, BAD if t < 30 else OFF)[1]
        tell = [e for e in evs if e["blind"] == "tell"]
        self.assertEqual(len(tell), 1)
        text = blind.BlindWatch.text(tell[0])
        self.assertTrue(text.startswith("【守护看不到人】采集已经连续 10.0 秒一个人都读不到"))
        self.assertIn("游戏接口 502", text)
        self.assertIn("停 grind", text)


class Wiring(unittest.TestCase):
    def test_blind_event_and_all(self):
        self.assertIn("blind", orca.EVENTS)
        r, _, _ = registry()
        r.register(H1, "commander")
        self.assertEqual(r.targets("blind"), [H1], "all takes blind")

    def test_the_runner_puts_it_in_the_record_and_tells_once(self):
        from collector.tests import test_runner
        b = test_runner.Base("setUp")
        b.setUp()
        try:
            c = b.c
            sent = []
            c.orca.notify = lambda ev, text, subject=None, role=None: sent.append((ev, subject, text)) or {
                "ok": True, "to": [H1]}
            members = {n: dict(OK) for n in c.members}
            rec = {"members": members}
            c.blind_round(rec, 100.0)
            self.assertEqual(rec["blind_s"], 0.0)
            self.assertTrue(all(m["last_ok_s"] == 0.0 for m in rec["members"].values()))
            for t in range(101, 115):
                rec = {"members": {n: dict(BUSY) for n in c.members}}
                c.blind_round(rec, float(t))
            self.assertEqual(rec["blind_s"], 14.0)
            self.assertEqual([(e, s) for e, s, _ in sent], [("blind", "守护看不到人")], "told once")
            lines = [json.loads(x) for x in (b.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8").splitlines()
                     if '"blind"' in x]
            self.assertEqual([x["blind"] for x in lines], ["begin", "tell"])
            self.assertEqual(lines[1]["sent_to"], [H1])
            c.blind_round({"members": {n: dict(OK) for n in c.members}}, 115.0)
            lines = [json.loads(x) for x in (b.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8").splitlines()
                     if '"blind"' in x]
            self.assertEqual(lines[-1]["blind"], "end")
            c.blind_round({"members": "broken"}, 116.0)      # never breaks the round
        finally:
            b.tearDown()


if __name__ == "__main__":
    unittest.main()
