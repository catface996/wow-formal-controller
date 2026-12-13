"""Orca sessions the controller tells things to (wow commander 2026-12-13 msg_67bb4cbac3b0 / msg_de7aeecb0fca: the
controller knows which Orca sessions to message, no handle written into code or arguments any more).

Kept by the collector process (its 127.0.0.1 HTTP server, collector/sightings_http.py):
  POST   /api/orca/register {handle, role, events?}   register (the same handle again: replaced, one entry a handle)
  DELETE /api/orca/register/<handle>                   unregister
  GET    /api/orca/sessions                            the registered sessions, their last send and backoff
  POST   /api/orca/notify {event, text, role?, subject?}   the one way out for the other modules (grind --notify-role)
Persisted in data/orca_sessions.json (written atomically; read back at the collector's start; a broken file counts as
empty and is logged). No handle is preset anywhere: the sessions register themselves (python3 -m collector.orca).

notify(event, text): every session whose events hold the event (or "all"), and the role when one is given, gets
`orca orchestration send --to <handle> --type status --subject <subject> --body-file <temp file>` from a background
thread (an argument list, no shell; the text only in the file, so a word starting with "--" in it is no option: on
2026-12-13 the CLI took "--level-below" in a --body for one). A failure (exit code, timeout, no orca) is logged and
that handle backs off BACKOFF_S, doubled each failure up to BACKOFF_MAX_S; what is meant for it meanwhile is dropped
and counted, never queued up or retried.

python3 -m collector.orca register <handle> <role> [--events idle,grind] | unregister <handle> | list |
notify <event> <text> [--role R] [--subject S]   (the HTTP API of a running collector, 127.0.0.1:<sightings_port>)"""
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SESSIONS = ROOT / "data" / "orca_sessions.json"
HANDLE = re.compile(r"^term_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
ROLES = ("commander", "navigator", "lizard", "supervisor")
EVENTS = ("idle", "grind", "longmove", "bags", "all")
MAX_SESSIONS = 16
MAX_TEXT = 4000
MAX_SUBJECT = 80
SEND_TIMEOUT_S = 10.0
BACKOFF_S, BACKOFF_MAX_S = 60.0, 900.0
QUEUE_MAX = 64
MSG_ID = re.compile(r"msg_[0-9a-f]+")


def orca_exe():
    """The Orca CLI: ORCA_CLI, else orca on PATH, else None."""
    exe = os.environ.get("ORCA_CLI") or shutil.which("orca")
    return exe if exe else None


def valid(handle, role, events=None):
    """-> (the normalised {handle, role, events}, None) or (None, why not)."""
    if not isinstance(handle, str) or not HANDLE.match(handle):
        return None, "handle 必须是 term_<uuid>（term_ 加 8-4-4-4-12 位小写十六进制）"
    if role not in ROLES:
        return None, f"role 只能是 {'、'.join(ROLES)}"
    if events is None:
        events = ["all"]
    if isinstance(events, str):
        events = [e.strip() for e in events.split(",") if e.strip()]
    if not isinstance(events, list) or not events or any(e not in EVENTS for e in events):
        return None, f"events 只能是 {'、'.join(EVENTS)} 中的几个"
    return {"handle": handle, "role": role, "events": sorted(set(events))}, None


def subject_of(text):
    """A subject for the command line: one line, at most MAX_SUBJECT, a leading "-" made full-width (it is an
    argument; the body never is)."""
    s = " ".join(str(text or "").split())[:MAX_SUBJECT] or "controller"
    return "－" + s[1:] if s.startswith("-") else s


def send_once(handle, subject, body, exe=None, timeout=SEND_TIMEOUT_S, popen=subprocess.Popen):
    """One `orca orchestration send`: an argument list, no shell, the body in a temporary file (--body-file), stdin /
    stdout / stderr not pipes a grandchild could hold (output to temporary files), at most timeout s (then killed).
    -> {ok: True, message_id} or {ok: False, error, kind: "timeout" / "error"}. Exit code 0 counts as sent."""
    exe = exe or orca_exe()
    if not exe:
        return {"ok": False, "kind": "error", "error": "orca CLI not found (ORCA_CLI or orca on PATH)"}
    fd, path = tempfile.mkstemp(prefix="collector-orca-", suffix=".txt")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(str(body).encode("utf-8"))
        argv = [exe, "orchestration", "send", "--to", handle, "--type", "status", "--subject", subject_of(subject),
                "--body-file", path]
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            p = popen(argv, stdin=subprocess.DEVNULL, stdout=out, stderr=err, shell=False)
            try:
                rc = p.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                p.kill()
                return {"ok": False, "kind": "timeout", "error": f"orca did not answer in {timeout:g} s"}
            out.seek(0)
            err.seek(0)
            o = out.read().decode("utf-8", "replace")
            e = err.read().decode("utf-8", "replace")
        if rc == 0:
            m = MSG_ID.search(o)
            return {"ok": True, "message_id": m.group(0) if m else None}
        return {"ok": False, "kind": "error", "error": f"exit {rc}: {(e or o).strip()[:200]}"}
    except OSError as e:
        return {"ok": False, "kind": "error", "error": f"orca: {e}"[:200]}
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


class Registry:
    """The sessions (handle -> {handle, role, events, registered_t}) and their send state (handle -> {last, fails,
    until, dropped}); thread-safe; notify() queues for the sender thread (start()). send: send_once (tests: a fake).
    log(dict): one line in the collector's log."""

    def __init__(self, path=SESSIONS, send=send_once, clock=time.time, log=lambda rec: None):
        self.path = Path(path)
        self.send, self.clock, self.log = send, clock, log
        self.lock = threading.Lock()
        self.sessions, self.state = {}, {}
        self.q = queue.Queue(maxsize=QUEUE_MAX)
        self.thread = None
        self.load()

    # ---- the sessions
    def load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            ss = d.get("sessions") if isinstance(d, dict) else None
            out = {}
            for s in ss or []:
                ok, _ = valid(s.get("handle"), s.get("role"), s.get("events"))
                if ok:
                    out[ok["handle"]] = dict(ok, registered_t=s.get("registered_t"))
            self.sessions = out
        except FileNotFoundError:
            self.sessions = {}
        except (OSError, ValueError, AttributeError) as e:
            self.sessions = {}
            self.log({"orca_error": f"{self.path.name} 读不了，当作没有会话：{type(e).__name__}: {str(e)[:120]}"})

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"schema": 1, "sessions": sorted(self.sessions.values(), key=lambda s: s["handle"])},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def register(self, handle, role, events=None):
        """-> {ok, session, updated} or {ok: False, error}."""
        s, why = valid(handle, role, events)
        if s is None:
            return {"ok": False, "error": why}
        with self.lock:
            updated = s["handle"] in self.sessions
            if not updated and len(self.sessions) >= MAX_SESSIONS:
                return {"ok": False, "error": f"最多 {MAX_SESSIONS} 个会话"}
            self.sessions[s["handle"]] = dict(s, registered_t=round(self.clock(), 3))
            self.save()
        self.log({"orca": "register", **s, "updated": updated})
        return {"ok": True, "session": self.sessions[s["handle"]], "updated": updated}

    def unregister(self, handle):
        with self.lock:
            removed = self.sessions.pop(handle, None) is not None
            self.state.pop(handle, None)
            if removed:
                self.save()
        if removed:
            self.log({"orca": "unregister", "handle": handle})
        return {"ok": True, "removed": removed}

    def list(self):
        with self.lock:
            return {"sessions": [dict(s, send=dict(self.state.get(h) or {})) for h, s in sorted(self.sessions.items())]}

    def targets(self, event, role=None):
        """The handles that get `event`: its events hold it or "all", and role when given."""
        with self.lock:
            return [h for h, s in sorted(self.sessions.items())
                    if (event in s["events"] or "all" in s["events"]) and (role is None or s["role"] == role)]

    # ---- sending
    def notify(self, event, text, subject=None, role=None):
        """Queue `text` for every target of `event` (and role). -> {ok, to: [handles queued], dropped: [handles in
        backoff], error?}. The event must be one of EVENTS but "all"; the text at most MAX_TEXT."""
        if event not in EVENTS or event == "all":
            return {"ok": False, "error": f"event 只能是 {'、'.join(e for e in EVENTS if e != 'all')}"}
        if role is not None and role not in ROLES:
            return {"ok": False, "error": f"role 只能是 {'、'.join(ROLES)}"}
        if not isinstance(text, str) or not text.strip():
            return {"ok": False, "error": "text 不能为空"}
        text = text[:MAX_TEXT]
        now, to, dropped = self.clock(), [], []
        for h in self.targets(event, role):
            st = self.state.setdefault(h, {"fails": 0, "until": 0.0, "dropped": 0, "last": None})
            if now < st["until"]:
                st["dropped"] += 1
                dropped.append(h)
                continue
            try:
                self.q.put_nowait((h, subject or f"controller：{event}", text, event))
                to.append(h)
            except queue.Full:
                st["dropped"] += 1
                dropped.append(h)
        if dropped:
            self.log({"orca_send": "dropped", "event": event, "handles": dropped})
        return {"ok": True, "to": to, "dropped": dropped}

    def send_now(self, h, subject, text, event):
        """One send and its bookkeeping (the sender thread; tests call it directly)."""
        r = self.send(h, subject, text)
        now = self.clock()
        st = self.state.setdefault(h, {"fails": 0, "until": 0.0, "dropped": 0, "last": None})
        if r.get("ok"):
            st.update(fails=0, until=0.0, last={"t": round(now, 1), "ok": True, "message_id": r.get("message_id")})
            self.log({"orca_send": "ok", "event": event, "handle": h, "message_id": r.get("message_id")})
        else:
            st["fails"] += 1
            wait = min(BACKOFF_MAX_S, BACKOFF_S * 2 ** (st["fails"] - 1))
            st.update(until=now + wait, last={"t": round(now, 1), "ok": False, "error": r.get("error")})
            self.log({"orca_send": "failed", "event": event, "handle": h, "error": r.get("error"),
                      "kind": r.get("kind"), "fails": st["fails"], "backoff_s": wait})
        return r

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, name="orca-send", daemon=True)
            self.thread.start()
        return self

    def _run(self):
        while True:
            item = self.q.get()
            if item is None:
                return
            try:
                self.send_now(*item)
            except Exception as e:  # noqa: BLE001  the sender never dies
                self.log({"orca_error": f"send: {type(e).__name__}: {str(e)[:160]}"})

    def close(self):
        if self.thread is not None:
            try:
                self.q.put_nowait(None)
            except queue.Full:
                pass


# ---- the command line (a running collector's HTTP API) ----------------------------------------------------------
def _port():
    try:
        from . import config
        return int(config.load().get("sightings_port") or 8771)
    except Exception:  # noqa: BLE001
        return 8771


def _call(method, path, body=None, port=None):
    port = port or _port()
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method,
                                 headers={"Content-Type": "application/json", "Host": f"127.0.0.1:{port}"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8"))
        except ValueError:
            return {"ok": False, "error": f"HTTP {e.code}"}
    except (urllib.error.URLError, OSError) as e:
        return {"ok": False, "error": f"采集的 HTTP 服务连不上（127.0.0.1:{port}）：{e}"}


def notify_http(event, text, role=None, subject=None, port=None):
    """POST /api/orca/notify of a running collector (grind --notify-role)."""
    body = {"event": event, "text": text, **({"role": role} if role else {}), **({"subject": subject} if subject else {})}
    return _call("POST", "/api/orca/notify", body, port)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="python3 -m collector.orca", description="Orca 会话注册（采集的 HTTP 接口）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("register")
    r.add_argument("handle")
    r.add_argument("role", choices=ROLES)
    r.add_argument("--events", default="all", help="逗号分开：idle,grind,longmove,bags 或 all（默认）")
    u = sub.add_parser("unregister")
    u.add_argument("handle")
    sub.add_parser("list")
    n = sub.add_parser("notify")
    n.add_argument("event", choices=[e for e in EVENTS if e != "all"])
    n.add_argument("text")
    n.add_argument("--role", choices=ROLES)
    n.add_argument("--subject")
    a = ap.parse_args(argv)
    if a.cmd == "register":
        out = _call("POST", "/api/orca/register", {"handle": a.handle, "role": a.role,
                                                   "events": [e for e in a.events.split(",") if e]})
    elif a.cmd == "unregister":
        out = _call("DELETE", f"/api/orca/register/{a.handle}")
    elif a.cmd == "list":
        out = _call("GET", "/api/orca/sessions")
    else:
        out = notify_http(a.event, a.text, a.role, a.subject)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
