"""Infra review 2026-12-04, item 1: module 2 hands the collector round's time down to the guards (source.ts is when
the collector sent its reads), so a guard can tell how old the data really is. Run from the project root:
    python -m unittest discover -s common/tests -t ."""
import json
import tempfile
import unittest
from pathlib import Path

from collector import snapshot
from common import config, runner
from common.pipeline import Pipeline
from common.tests.test_common import record


class Source(unittest.TestCase):
    def test_source_time_and_period_reach_every_guard(self):
        rec = {**record(7, 1000.0, poll_s=2), "time": "2026-12-04T10:00:00.00Z", "failed": ["Owenblade"]}
        outs = Pipeline(config.defaults()).process(rec, 1001.5)["outputs"]
        for name, o in outs.items():
            self.assertEqual(o["source"], {"seq": 7, "ts": 1000.0, "time": "2026-12-04T10:00:00.00Z", "pid": 1,
                                           "poll_s": 2, "failed": ["Owenblade"]}, name)
            self.assertEqual(o["ts"], 1001.5)   # the guard file's own time stays the write time

    def test_a_stale_or_future_record_is_not_processed(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = tmp / "config.json"
        cfg.write_text(json.dumps({}), encoding="utf-8")
        now = [1000.0]
        c = runner.Common(cfg, tmp / "snapshot.json", tmp / "guards", tmp / "logs", clock=lambda: now[0],
                          sleep=lambda s: None, out=lambda s: None)
        snapshot.write(record(1, 1003.0, poll_s=1), tmp / "snapshot.json")   # 3 s in the future: clock went back
        self.assertIsNone(c.new_record())
        snapshot.write(record(2, 999.5, poll_s=1), tmp / "snapshot.json")
        self.assertEqual(c.new_record()["seq"], 2)


if __name__ == "__main__":
    unittest.main()
