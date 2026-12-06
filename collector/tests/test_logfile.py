"""Module logs are cleaned up as they go (collector/logfile.py, user 2026-12-06 "日志文件要定期清理"). Run from the
project root: python -m unittest discover -s collector/tests -t ."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from collector import logfile

DAY = 86400.0


class Rotate(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.log = self.dir / "decide_Owenheal.jsonl"
        logfile._pruned.clear()

    def test_a_new_day_starts_a_new_file(self):
        logfile.append(self.log, '{"a": 1}')
        old = time.time() - DAY
        os.utime(self.log, (old, old))                   # last written yesterday
        logfile.append(self.log, '{"b": 2}')
        self.assertEqual(self.log.read_text(encoding="utf-8"), '{"b": 2}\n')
        (arch,) = list((self.dir / "archive").glob("*.jsonl"))
        self.assertTrue(arch.name.startswith("decide_Owenheal-" + logfile._day(old)), arch.name)
        self.assertEqual(arch.read_text(encoding="utf-8"), '{"a": 1}\n')

    def test_too_big_starts_a_new_file_the_same_day(self):
        for i in range(30):
            logfile.append(self.log, json.dumps({"i": i, "pad": "x" * 100}))
        self.assertIsNotNone(logfile.rotate_if_due(self.log, max_bytes=1000))
        self.assertFalse(self.log.exists())
        self.assertIsNone(logfile.rotate_if_due(self.log, max_bytes=1000), "nothing there: nothing to do")
        logfile.append(self.log, '{"after": 1}')
        self.assertEqual(self.log.read_text(encoding="utf-8"), '{"after": 1}\n')

    def test_the_same_day_and_small_stays(self):
        logfile.append(self.log, '{"a": 1}')
        logfile.append(self.log, '{"b": 2}')
        self.assertEqual(len(self.log.read_text(encoding="utf-8").splitlines()), 2)
        self.assertFalse((self.dir / "archive").exists())

    def test_archives_older_than_30_days_go(self):
        arch = self.dir / "archive"
        arch.mkdir()
        for name, age in (("old.jsonl", 31), ("new.jsonl", 29)):
            p = arch / name
            p.write_text("{}\n", encoding="utf-8")
            t = time.time() - age * DAY
            os.utime(p, (t, t))
        logfile.append(self.log, '{"a": 1}')
        self.assertEqual(sorted(p.name for p in arch.iterdir()), ["new.jsonl"])

    def test_every_module_writes_through_it(self):
        """The three runners' log() go through logfile.append (an archived day shows in logs/archive)."""
        from collector import runner as crunner
        from common import runner as mrunner
        from decide import runner as drunner
        for mod in (crunner, mrunner, drunner):
            self.assertIn("logfile.append", open(mod.__file__, encoding="utf-8").read(), mod.__name__)


if __name__ == "__main__":
    unittest.main()
