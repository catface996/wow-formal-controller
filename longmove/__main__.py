"""python -m longmove [serve] [--port N] [--parent-pid N] [--quiet]     the API and page on 127.0.0.1
   python -m longmove plan --to "<map>:x,y,z" | "node:<name>"         print the plan (JSON), nothing moves

Run from the project root, next to the collector and module 2 (the walker reads their snapshot and /api/party).
Stop: Ctrl+C, or New-Item logs\\longmove.stop (a move that runs is stopped first: the main stops where it stands)."""
import argparse
import json
import os
import sys
import threading
import time

from collector.runner import ParentWatch, running_pid

from . import config
from .engine import Walker
from .live import Live, utc


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m longmove", description="Long move: plan a route and walk the five.")
    ap.add_argument("cmd", nargs="?", default="serve", choices=("serve", "plan"))
    ap.add_argument("--to", help="plan: the destination")
    ap.add_argument("--port", type=int, default=0, help="serve: port (default longmove/config.json, 8772)")
    ap.add_argument("--parent-pid", type=int, default=0, help="exit once this process (the app) is gone")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    cfg, bad = config.load()
    for b in bad:
        print(f"longmove: config: {b} (default kept)", file=sys.stderr)
    live = Live(cfg)
    walker = Walker(live, cfg)
    if args.cmd == "plan":
        if not args.to:
            print("plan: --to is required", file=sys.stderr)
            return 2
        print(json.dumps(walker.make_plan(args.to), ensure_ascii=False, indent=1))
        return 0
    from .http import make_server, serve_in_thread
    logs = config.ROOT / "logs"
    pid_file, stop_file = logs / "longmove.pid", logs / "longmove.stop"
    other = running_pid(pid_file)
    if other:
        print(f"longmove: already running (pid {other})", file=sys.stderr)
        return 2
    logs.mkdir(parents=True, exist_ok=True)
    port = args.port or int(cfg["port"])
    try:
        srv = make_server(walker, lock := threading.Lock(), port)
    except OSError as e:
        print(f"longmove: cannot listen on 127.0.0.1:{port}: {e}", file=sys.stderr)
        return 2
    pid_file.write_text(f"{os.getpid()} {utc()}", encoding="utf-8")
    parent = ParentWatch(args.parent_pid)
    serve_in_thread(srv)
    live.log({"event": "serve", "port": port, "pid": os.getpid(), "parent_pid": args.parent_pid or None})
    if not args.quiet:
        print(f"longmove: http://127.0.0.1:{port}/  (Ctrl+C to stop)")
    why = "stopped"
    try:
        while True:
            t0 = time.time()
            with lock:
                walker.tick()
            if stop_file.exists():
                why = "stop_file"
                break
            if parent.check():
                why = "parent_gone"
                break
            time.sleep(max(0.05, cfg["tick_s"] - (time.time() - t0)))
    except KeyboardInterrupt:
        why = "ctrl_c"
    finally:
        with lock:
            walker.stop(f"长途移动程序退出（{why}）")
        srv.shutdown()
        live.log({"event": "exit", "why": why})
        live.close()
        for p in (stop_file, pid_file):
            try:
                if p == stop_file or p.read_text(encoding="utf-8").split()[0] == str(os.getpid()):
                    p.unlink()
            except (OSError, IndexError):
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
