"""python -m stillwatch [--parent-pid N] [--once]: the stillness watch's loop (read-only). One tick every TICK_S
(5 s: the user's no-sleep-over-5s rule): read data/snapshot.json, GET 127.0.0.1:8772 /api/longmove and /api/loot,
data/party_items.json, data/decisions/<member>.json, the intentional waits (run/maintenance.json, data/manual/<member>.json);
Watch.judge; each alarm -> one logs/stillwatch.jsonl line and
one Orca status to stillwatch/config.json's notify_to (at most one message every min_gap_s; alarms meanwhile go into
the next one). Stops on logs/stillwatch.stop or when the parent process is gone."""
import argparse
import calendar
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from collector import logfile
from collector.runner import ParentWatch

from . import core

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path(__file__).with_name("config.json")
LOGS = ROOT / "logs"
DATA = ROOT / "data"
RUN = ROOT / "run"
SUBJECT = "[stillwatch] 静止检测："   # the commander tells the automatic alarm from the agent's own messages
LONGMOVE = "http://127.0.0.1:8772"
TICK_S = 5.0
SHIM = "/home/catface/.config/orca/linux-orca-cli-shim/orca"


def load_cfg(path=CONFIG):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return d if isinstance(d, dict) else {}


def read_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def get_json(url, timeout=1.5):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except (OSError, ValueError):
        return None


GRIND_LOG = LOGS / "grind.jsonl"
GRIND_TAIL = 16384        # bytes of grind.jsonl read from its end


def grind_alive():
    """A `python3 -m grind` process runs (Linux /proc; any user's we can read)."""
    for d in Path("/proc").iterdir() if Path("/proc").is_dir() else []:
        if not d.name.isdigit():
            continue
        try:
            argv = (d / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if b"-m" in argv and b"grind" in argv:
            i = argv.index(b"-m")
            if i + 1 < len(argv) and argv[i + 1] == b"grind":
                return True
    return False


def grind_last(path=GRIND_LOG):
    """The time of grind's last log line (epoch s), None when it ended (its last line says stopped) or no log."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - GRIND_TAIL))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        if "stopped" in d:
            return None
        try:
            return float(calendar.timegm(time.strptime(str(d.get("t"))[:19], "%Y-%m-%dT%H:%M:%S")))
        except ValueError:
            continue
    return None


def orca_exe(cfg):
    for x in (cfg.get("orca_exe"), os.environ.get("ORCA_CLI"), shutil.which("orca"), SHIM):
        if x and Path(x).is_file():
            return x
    return None


class Runner:
    def __init__(self, cfg=None, clock=time.time, read=read_json, http=get_json, send=None, log_path=None,
                 data=DATA, run=RUN, grind=None):
        self.cfg = dict({"min_gap_s": 300.0, "notify_to": None, "notify_from": None}, **(cfg or load_cfg()))
        self.watch = core.Watch({k: v for k, v in self.cfg.items() if k in core.DEFAULTS})
        self.clock, self.read, self.http, self.data, self.run = clock, read, http, Path(data), Path(run)
        self.send = send or self._send
        self.grind = grind or (lambda: {"alive": grind_alive(), "last_t": grind_last()})
        self.log_path = log_path or LOGS / "stillwatch.jsonl"
        self.pending, self.sent_t = [], -1e18

    def log(self, **rec):
        rec = dict({"t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.clock()))}, **rec)
        logfile.append(self.log_path, json.dumps(rec, ensure_ascii=False))

    def _send(self, subject, body):
        exe, to = orca_exe(self.cfg), self.cfg.get("notify_to")
        if not exe or not to:
            return False
        args = [exe, "orchestration", "send", "--to", to, "--type", "status", "--subject", subject, "--body-file", "-"]
        if self.cfg.get("notify_from"):
            args[5:5] = ["--from", self.cfg["notify_from"]]
        try:
            p = subprocess.run(args, input=body.encode("utf-8"), capture_output=True, timeout=10)
            return p.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def tick(self):
        now = self.clock()
        snap = self.read(self.data / "snapshot.json")
        lm = self.http(f"{LONGMOVE}/api/longmove")
        loot = self.http(f"{LONGMOVE}/api/loot")
        items = (self.read(self.data / "party_items.json") or {}).get("members") or {}
        quests = {n: (v or {}).get("quests") for n, v in items.items()}
        decisions = {n: self.read(self.data / "decisions" / f"{n}.json") for n in core.MEMBERS}
        waits = {"maintenance": self.read(self.run / "maintenance.json"),
                 "manual": {n: self.read(self.data / "manual" / f"{n}.json") for n in core.MEMBERS}}
        alarms = self.watch.judge(now, snap, lm, loot, quests, decisions, waits, self.grind())
        for a in alarms:
            body = core.text(a, lm)
            self.log(alarm=a["kind"], members=a.get("members"), body=body)
            self.pending.append(body)
        if self.pending and now - self.sent_t >= self.cfg["min_gap_s"]:
            body = "\n\n".join(self.pending)
            ok = self.send(SUBJECT + body.split("\n")[0][:60], body)
            self.log(notify="sent" if ok else "failed", alarms=len(self.pending))
            if ok:
                self.pending, self.sent_t = [], now
        return alarms


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m stillwatch")
    ap.add_argument("--parent-pid", type=int, default=0)
    ap.add_argument("--once", action="store_true", help="one tick, print its alarms, send nothing")
    a = ap.parse_args(argv)
    if a.once:
        r = Runner(send=lambda s, b: False)
        print(json.dumps(r.tick(), ensure_ascii=False, indent=1))
        return 0
    r, parent = Runner(), ParentWatch(a.parent_pid)
    r.log(started=True, pid=os.getpid(), cfg={k: r.cfg.get(k) for k in ("still_min", "longmove_stopped_min", "move_yd",
                                                                       "min_gap_s", "notify_to")})
    (LOGS / "stillwatch.pid").write_text(f"{os.getpid()}\n", encoding="utf-8")
    while True:
        if (LOGS / "stillwatch.stop").exists():
            r.log(stopped="停止文件")
            return 0
        if parent.check():
            r.log(stopped="父进程已退出")
            return 0
        try:
            r.tick()
        except Exception as e:  # noqa: BLE001  one bad tick never ends the watch
            r.log(error=f"{type(e).__name__}: {str(e)[:200]}")
        time.sleep(TICK_S)


if __name__ == "__main__":
    sys.exit(main())
