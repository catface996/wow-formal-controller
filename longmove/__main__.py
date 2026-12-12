"""python -m longmove [serve] [--port N] [--parent-pid N] [--quiet]     the API and page on 127.0.0.1
   python -m longmove plan --to "<map>:x,y,z" | "node:<name>" [--from ...]   print the plan (JSON), nothing moves
   python -m longmove outbox    send the notify messages a crash / kill left in data/longmove/notify_outbox.json
                                (the console runs it at quit after it ended the service; a running service does it
                                itself at its start, so this does nothing while one runs)

Run from the project root, next to the collector and module 2 (the walker reads their snapshot and /api/party).
Stop: Ctrl+C, or New-Item logs\\longmove.stop (a move that runs is stopped first: the main stops where it stands)."""
import argparse
import json
import os
import sys
import threading
import time
import traceback

from collector.runner import ParentWatch, running_pid

from . import config, guards
from .engine import Walker
from .live import Live, utc


WATCHDOG_S = 5.0      # the watchdog looks at the last tick this often
LOCK_WAIT_S = 45.0    # a service start waits this long at most for an outbox command still sending
LOCK_STALE_S = 120.0  # an outbox lock older than this is stale whatever its pid (the command takes < 40 s; a pid
                      # can be reused after a reboot)


def lock_holder(path):
    """The live pid holding the outbox lock, or None (no lock, its process gone, or older than LOCK_STALE_S)."""
    try:
        if time.time() - path.stat().st_mtime > LOCK_STALE_S:
            return None
    except OSError:
        return None
    return running_pid(path)


def take_lock(path):
    """The outbox command's lock file ("<pid> <utc>", created exclusively); a stale one (its process gone) is
    taken over. -> True when this process holds it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if lock_holder(path):
                return False
            try:
                path.unlink()
            except OSError:
                return False
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(f"{os.getpid()} {utc()}")
        return True
    return False


def release_lock(path):
    try:
        if path.read_text(encoding="utf-8").split()[0] == str(os.getpid()):
            path.unlink()
    except (OSError, IndexError):
        pass


def make_looter(live, walker, log):
    """loot+ (lootplus/runner.py, docs/design-loot-plus-20261209.md 2.2) in this service, sharing its Live: one
    MCP session a member, one pace, one backoff. It never stops the long move: a failure to build it leaves it out
    (None, logged)."""
    try:
        from lootplus.runner import Looter
        looter = Looter(live, walker, root=config.ROOT)   # logs/, data/ of this service (a test's temp root)
    except Exception as e:  # noqa: BLE001
        log({"event": "error", "error": f"lootplus: {type(e).__name__}: {str(e)[:200]}",
             "trace": traceback.format_exc()[-1500:]})
        return None
    walker.looter = looter
    return looter


def tick_both(walker, looter, log):
    """One tick of the service (under its lock): the walker's, then loot+'s, each in its own try / except."""
    try:
        walker.tick()
    except Exception as e:  # noqa: BLE001  one bad tick stops the move, never the service
        log({"event": "error", "error": f"{type(e).__name__}: {str(e)[:200]}", "trace": traceback.format_exc()[-1500:]})
        stop_or_abort(walker, f"长途移动出错：{type(e).__name__}: {str(e)[:120]}")
    if looter is not None:
        try:
            looter.tick()               # it never raises itself (3.5); this is the last guard
        except Exception as e:  # noqa: BLE001
            log({"event": "error", "error": f"lootplus tick: {type(e).__name__}: {str(e)[:200]}"})


def shutdown(walker, looter, why):
    """The exit, in this order (main's finally; Supervisor msg_50a4f69a2f1f, design 3.3: the service's exit is B):
    loot+'s stop with halt first (B: the members it sent walking, never the main, each stopped once with
    Live.call_now_once, nothing sent again, 1 s in all, the rest given up; best effort), then the move's stop (the
    main stops; loot+ has no run left, so the walker's own stop is A for it as always), then the flushes."""
    if looter is not None:
        try:
            looter.stop("exit", halt=True)
        except Exception:  # noqa: BLE001
            pass
    stop_or_abort(walker, why)
    walker.flush_danger()     # what the high-level mob memory learnt since its last write (first: quick)
    walker.flush_notify()     # a move's notify still goes out (bounded: 3 orca calls x notify_timeout_s + 5 s);
                              # what is not sent stays in the outbox for the next start


def stop_or_abort(walker, why):
    """Stop the move; when the stop itself fails, abort it (the move ends there and its notify still goes out)."""
    try:
        walker.stop(why)
    except Exception:  # noqa: BLE001
        try:
            walker.abort(why)
        except Exception:  # noqa: BLE001  the outbox entry stays armed: the next start reports it
            pass


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m longmove", description="Long move: plan a route and walk the five.")
    ap.add_argument("cmd", nargs="?", default="serve", choices=("serve", "plan", "outbox"))
    ap.add_argument("--to", help="plan: the destination")
    ap.add_argument("--from", dest="frm", help="plan: the start (default the main where it stands)")
    ap.add_argument("--avoid", help="plan: flight points to leave out, comma separated (ids or name fragments)")
    ap.add_argument("--walk-only", action="store_true", help="plan: one walk from the main, no flights")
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
        avoid = [int(a) if a.strip().isdigit() else a.strip() for a in (args.avoid or "").split(",") if a.strip()]
        print(json.dumps(walker.make_plan(args.to, args.frm, avoid=avoid or None, walk_only=args.walk_only), ensure_ascii=False, indent=1))
        return 0
    from .http import make_server, serve_in_thread
    logs = config.ROOT / "logs"
    pid_file, stop_file = logs / "longmove.pid", logs / "longmove.stop"
    outbox_lock = config.ROOT / "data" / "longmove" / "notify_outbox.lock"
    other = running_pid(pid_file)
    if args.cmd == "outbox":          # the console at quit, after it ended the service: send what is left
        if other:
            live.log({"event": "outbox_command", "skipped": f"the service runs (pid {other}) and sends its own outbox"})
            print(f"longmove: the service runs (pid {other}) and sends its own outbox", file=sys.stderr)
            return 0
        if not take_lock(outbox_lock):
            live.log({"event": "outbox_command", "skipped": "another outbox command runs"})
            print("longmove: another outbox command runs", file=sys.stderr)
            return 0
        try:
            walker.reload_outbox()    # read after the lock: what the file holds now
            sent = walker.recover_outbox()
            walker.flush_notify()
            live.log({"event": "outbox_command", "sent": len(sent),
                      "left": [{k: e.get(k) for k in ("to", "nid", "state", "tries")} for e in walker.outbox]})
            if not args.quiet:
                print(json.dumps({"sent": len(sent), "left": len(walker.outbox)}, ensure_ascii=False))
        except Exception as e:  # noqa: BLE001  its stderr goes nowhere (started detached): the log keeps it
            live.log({"event": "error", "error": f"outbox command: {type(e).__name__}: {str(e)[:200]}",
                      "trace": traceback.format_exc()[-1500:]})
        finally:
            release_lock(outbox_lock)
            live.close()
        return 0
    if other:
        print(f"longmove: already running (pid {other})", file=sys.stderr)
        return 2
    logs.mkdir(parents=True, exist_ok=True)
    port = args.port or int(cfg["port"])
    cfg["port"] = port                # the walker's notify text names this server's address
    looter = make_looter(live, walker, live.log)
    try:
        srv = make_server(walker, lock := threading.Lock(), port,
                          info={"pid": os.getpid(), "parent_pid": args.parent_pid or None}, looter=looter,
                          guard_check=guards.check)
    except OSError as e:
        print(f"longmove: cannot listen on 127.0.0.1:{port}: {e}", file=sys.stderr)
        return 2
    pid_file.write_text(f"{os.getpid()} {utc()}", encoding="utf-8")
    parent = ParentWatch(args.parent_pid)
    # before anyone can start a move: wait for an outbox command still sending (the console's quit), then send what
    # the last run left (a crash / kill); a broken outbox never keeps the service from starting
    t_wait = time.time() + LOCK_WAIT_S
    while lock_holder(outbox_lock) and time.time() < t_wait:
        time.sleep(0.5)
    try:
        walker.reload_outbox()
        with lock:
            walker.recover_outbox()
    except Exception as e:  # noqa: BLE001
        live.log({"event": "error", "error": f"outbox recover: {type(e).__name__}: {str(e)[:200]}",
                  "trace": traceback.format_exc()[-1500:]})
    serve_in_thread(srv)
    live.log({"event": "serve", "port": port, "pid": os.getpid(), "parent_pid": args.parent_pid or None})
    stop_evt = threading.Event()

    def watchdog():                   # a tick that hangs during a move: one stall notice (check_stall)
        while not stop_evt.wait(WATCHDOG_S):
            try:
                walker.check_stall(time.time())
            except Exception:  # noqa: BLE001
                pass
    threading.Thread(target=watchdog, name="longmove-watchdog", daemon=True).start()
    if not args.quiet:
        print(f"longmove: http://127.0.0.1:{port}/  (Ctrl+C to stop)")
    why = "stopped"
    try:
        while True:
            t0 = time.time()
            with lock:
                tick_both(walker, looter, live.log)
            if stop_file.exists():
                why = "stop_file"
                break
            if parent.check():
                why = "parent_gone"
                break
            time.sleep(max(0.05, cfg["tick_s"] - (time.time() - t0)))
    except KeyboardInterrupt:
        why = "ctrl_c"
    except Exception as e:  # noqa: BLE001
        why = f"crash: {type(e).__name__}: {str(e)[:160]}"
        live.log({"event": "error", "error": why, "trace": traceback.format_exc()[-1500:]})
    finally:
        stop_evt.set()
        walker.closing = True         # a start that planned and waits for the lock is refused
        with lock:
            shutdown(walker, looter, f"长途移动程序退出（{why}）")   # loot+'s B stop, the move's stop, the flushes
        srv.shutdown()
        srv.server_close()            # free the port at once (the console starts the next one there)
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
