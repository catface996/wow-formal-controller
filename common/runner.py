"""Module 2 loop: on every new collector record (data/snapshot.json) run the pipeline (pipeline.py) and write one
file per guard, data/guards/<member>.json. It never calls the game; with no fresh record it waits and writes
nothing.

Log: logs/common.jsonl: start / stop, config changes, every change of main, round errors, a failed stage (stage_error,
stage_ok: pipeline.py). No line per round."""
import json
import os
import time
from pathlib import Path

from collector import logfile, snapshot
from collector.runner import ParentWatch, stopping, utc, where
from . import config
from .pipeline import Pipeline

GUARDS_DIR = snapshot.ROOT / "data" / "guards"
LOGS = snapshot.ROOT / "logs"
CHECK_S = 0.02  # how often the snapshot file is checked for a new record (a stat call: cheap, keeps latency low)


def guard_file(name, out_dir=GUARDS_DIR):
    """The file the guard of this member reads."""
    return Path(out_dir) / f"{name}.json"


class Common:
    def __init__(self, config_path=config.CONFIG, snapshot_path=snapshot.SNAPSHOT, out_dir=GUARDS_DIR, log_dir=LOGS,
                 clock=time.time, sleep=time.sleep, out=print, longmove_config=None):
        self.config_path = Path(config_path)
        cfg = config.load(self.config_path)
        # 撤退 a's danger lines: longmove's effective values, once at start-up (config.longmove_lines; the start line
        # says where they came from)
        lines, self.danger_from = config.longmove_lines(longmove_config)
        self.pipe = Pipeline({**cfg, **lines})
        self._cfg_key = self._file_key()
        self.snapshot_path, self.out_dir = Path(snapshot_path), Path(out_dir)
        self.log_dir = Path(log_dir)
        self.log_path = self.log_dir / "common.jsonl"
        self.pid_file = self.log_dir / "common.pid"
        self.stop_file = self.log_dir / "common.stop"
        self.clock, self.sleep, self.out = clock, sleep, out
        self.last_src = None    # (pid, seq) of the last record used
        self._snap_key = None
        self.write_failed = 0
        self.parent = ParentWatch()   # __main__ sets the app's pid (--parent-pid)

    @property
    def cfg(self):
        return self.pipe.cfg

    # ---- config, log ------------------------------------------------------------------------------------------
    def _file_key(self, path=None):
        try:
            st = Path(path or self.config_path).stat()
            return st.st_mtime_ns, st.st_size
        except OSError:
            return None

    def reload_config(self):
        key = self._file_key()
        if key is None or key == self._cfg_key:
            return
        self._cfg_key = key
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("not a JSON object")
        except (OSError, ValueError) as e:
            self._cfg_key = None
            self.log({"config_error": f"{type(e).__name__}: {str(e)[:120]}"})
            return
        new = config.parse(raw, self.cfg)
        if new != self.cfg:
            self.log({"config": new, "was": self.cfg})
            self.pipe.cfg = new

    def log(self, rec):
        try:   # archived at a day change or past 20 MB, archives kept 30 days (collector/logfile.py)
            logfile.append(self.log_path, json.dumps({"t": utc(), **rec}, ensure_ascii=False, default=str))
        except OSError:
            pass

    # ---- one step -----------------------------------------------------------------------------------------------
    def new_record(self):
        """The collector's record when a new, fresh one is there, else None."""
        key = self._file_key(self.snapshot_path)
        if key is None or key == self._snap_key:
            return None
        rec = snapshot.read(self.snapshot_path)
        if not isinstance(rec, dict) or not isinstance(rec.get("members"), dict):
            return None  # caught mid-replace: read again on the next check
        self._snap_key = key
        src = (rec.get("pid"), rec.get("seq"))
        if src == self.last_src or snapshot.is_stale(rec, self.clock()):
            return None
        self.last_src = src
        return rec

    def step(self, rec):
        """Run the pipeline on one record and write the five guard files. -> {member: what its guard got}. A stage that
        raises is switched off for the round and logged (pipeline.py); an error in stage 1 or 2, or in putting the
        outputs together, still raises: run() logs a round_error and that round writes no file."""
        self.reload_config()
        try:
            res = self.pipe.process(rec, self.clock())
        except Exception:
            for line in self.pipe.stage_lines:   # stages that failed (or came back) before the round broke off
                self.log(line)
            raise
        if res["main_change"]:
            self.log(res["main_change"])
        for line in (res.get("stage_lines") or []) + (res.get("travel_changes") or []) + (res.get("trail_cuts") or []) \
                + (res.get("flip_lines") or []) + (res.get("retreat_lines") or []):
            self.log(line)
        for name, data in res["outputs"].items():
            if not snapshot.write(data, guard_file(name, self.out_dir)):
                self.write_failed += 1
        return res["outputs"]

    # ---- the loop ----------------------------------------------------------------------------------------------
    def run(self, rounds=0, quiet=False):
        """Run until the stop file appears, the parent (--parent-pid) is gone, Ctrl+C, or `rounds` records
        (0 = no limit)."""
        self.stop_file.unlink(missing_ok=True)
        self.log({"started": True, **self.cfg, "retreat_danger_from": self.danger_from,
                  "snapshot": str(self.snapshot_path), "out_dir": str(self.out_dir),
                  "pid": os.getpid(), "parent_pid": self.parent.pid or None})
        n, errors = 0, 0
        try:
            while not stopping(self):
                rec = self.new_record()
                if rec is None:
                    self.sleep(CHECK_S)
                    continue
                try:
                    outputs = self.step(rec)
                    if not quiet:
                        self._print(line(outputs))
                except Exception as e:  # noqa: BLE001  one bad record must not stop the module
                    errors += 1
                    if errors in (1, 10) or errors % 60 == 0:
                        self.log({"round_error": f"{type(e).__name__}: {str(e)[:200]}", "count": errors, "at": where(e)})
                n += 1
                if rounds and n >= rounds:
                    break
        except KeyboardInterrupt:
            self.log({"interrupted": True})
        finally:
            self.log({"stopped": True, "records": n, "errors": errors, "write_failed": self.write_failed})
        return 0

    def _print(self, text):
        try:
            self.out(text)
        except (UnicodeEncodeError, OSError):
            pass


def line(outputs):
    """One console line per record: main, fight, who is attacked, trail lengths."""
    any_ = next(iter(outputs.values()))
    party = any_["indicators"]["party"]
    lead = " ".join(f"{s['name']}:{s['state']}" for s in any_["lead"])
    main = any_["main"]["name"] if any_["main"] else "-"
    tr = ", ".join(f"{n} {len(o['trail']['points'])}" for n, o in outputs.items())
    return (f"#{any_['seq']} src#{any_['source']['seq']} | main: {main} ({lead}) | combat: {'yes' if party['combat'] else 'no'}"
            f" | attacked: {', '.join(party['attacked']) or '-'} | trails: {tr}")
