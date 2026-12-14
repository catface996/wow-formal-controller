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
EVENTS = ("idle", "grind", "longmove", "bags", "blind", "all")
MAX_SESSIONS = 16
MAX_TEXT = 4000
MAX_SUBJECT = 80
SEND_TIMEOUT_S = 10.0
BACKOFF_S, BACKOFF_MAX_S = 60.0, 900.0
QUEUE_MAX = 64
MSG_ID = re.compile(r"msg_[0-9a-f]+")
# commander msg_4aadfe710fe6 item 4: the collector sends from the shell that started the console (its
# ORCA_TERMINAL_HANDLE), so the sender shows as that terminal; every message says where it is from, fixed here
PREFIX = "【采集自动通知】"
SIM_PREFIX = "【采集自动通知·模拟】"
SIM_GAP_S = 10.0        # one simulated message a session every 10 s at most (a double click is no flood)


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
                try:
                    p.wait(timeout=5)   # reap it (review-524fae4 item 9)
                except subprocess.TimeoutExpired:
                    pass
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
        """The sessions in path. A bad entry is skipped (and logged), the others kept; a file that is no JSON is kept
        as <name>.bad before the first save replaces it (review-524fae4 item 8)."""
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.sessions = {}
            return
        except (OSError, ValueError) as e:
            self.sessions = {}
            try:
                shutil.copyfile(self.path, self.path.with_suffix(".bad"))
            except OSError:
                pass
            self.log({"orca_error": f"{self.path.name} 读不了，当作没有会话（原文件留在 .bad）：{type(e).__name__}: {str(e)[:120]}"})
            return
        ss = d.get("sessions") if isinstance(d, dict) else None
        out, bad = {}, 0
        for x in ss if isinstance(ss, list) else []:
            ok, _ = valid(x.get("handle"), x.get("role"), x.get("events")) if isinstance(x, dict) else (None, None)
            if ok:
                t = x.get("registered_t")
                out[ok["handle"]] = dict(ok, registered_t=t if isinstance(t, (int, float)) else None)
            else:
                bad += 1
        if not isinstance(ss, list):
            bad += 1
        self.sessions = out
        if bad:
            self.log({"orca_error": f"{self.path.name}：跳过 {bad} 条不合格的记录，其余 {len(out)} 个会话照用"})

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"schema": 1, "sessions": sorted(self.sessions.values(), key=lambda s: s["handle"])},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def register(self, handle, role, events=None):
        """-> {ok, session, updated} or {ok: False, error}. Not saved: not registered either (memory = file)."""
        s, why = valid(handle, role, events)
        if s is None:
            return {"ok": False, "error": why}
        with self.lock:
            was = self.sessions.get(s["handle"])
            updated = was is not None
            if not updated and len(self.sessions) >= MAX_SESSIONS:
                return {"ok": False, "error": f"最多 {MAX_SESSIONS} 个会话"}
            self.sessions[s["handle"]] = one = dict(s, registered_t=round(self.clock(), 3))
            try:
                self.save()
            except OSError as e:
                if was is None:
                    self.sessions.pop(s["handle"], None)
                else:
                    self.sessions[s["handle"]] = was
                return {"ok": False, "error": f"保存失败，没有注册：{e}"}
            out = {"ok": True, "session": dict(one), "updated": updated}
        self.log({"orca": "register", **s, "updated": updated})
        return out

    def unregister(self, handle):
        """-> {ok, removed} or {ok: False, error} (not a handle). Its send state goes with it, and what is still
        queued for it is not sent (send_now)."""
        if not isinstance(handle, str) or not HANDLE.match(handle):
            return {"ok": False, "error": "handle 必须是 term_<uuid>"}
        with self.lock:
            was = self.sessions.pop(handle, None)
            if was is not None:
                try:
                    self.save()
                except OSError as e:
                    self.sessions[handle] = was
                    return {"ok": False, "error": f"保存失败，没有注销：{e}"}
                self.state.pop(handle, None)
        if was is not None:
            self.log({"orca": "unregister", "handle": handle})
        return {"ok": True, "removed": was is not None}

    def list(self):
        with self.lock:
            return {"sessions": [dict(s, send=json.loads(json.dumps(self.state.get(h) or {})))
                                 for h, s in sorted(self.sessions.items())]}

    def targets(self, event, role=None):
        """The handles that get `event`: its events hold it or "all", and role when given."""
        with self.lock:
            return [h for h, s in sorted(self.sessions.items())
                    if (event in s["events"] or "all" in s["events"]) and (role is None or s["role"] == role)]

    # ---- sending
    def _check(self, event, text, subject, role, handle):
        """-> (the handles it goes to, None) or (None, {ok: False, error, code}); code 404: handle not registered."""
        if event not in EVENTS or event == "all":
            return None, {"ok": False, "error": f"event 只能是 {'、'.join(e for e in EVENTS if e != 'all')}", "code": 400}
        if role is not None and role not in ROLES:
            return None, {"ok": False, "error": f"role 只能是 {'、'.join(ROLES)}", "code": 400}
        if not isinstance(text, str) or not text.strip():
            return None, {"ok": False, "error": "text 不能为空", "code": 400}
        if subject is not None and not isinstance(subject, str):
            return None, {"ok": False, "error": "subject 要是字符串", "code": 400}
        if handle is not None:
            if not isinstance(handle, str) or not HANDLE.match(handle):
                return None, {"ok": False, "error": "handle 必须是 term_<uuid>", "code": 400}
            with self.lock:
                if handle not in self.sessions:
                    return None, {"ok": False, "error": f"{handle} 没有注册", "code": 404}
            return [handle], None      # one session by name: whatever events it takes
        return self.targets(event, role), None

    def notify(self, event, text, subject=None, role=None, handle=None):
        """Queue `text` (after PREFIX) for every target of `event` (and role), or for the one registered `handle`.
        -> {ok, to: [handles queued], dropped: [handles in backoff]} or {ok: False, error, code}. The event must be
        one of EVENTS but "all"; the text at most MAX_TEXT."""
        hs, bad = self._check(event, text, subject, role, handle)
        if bad:
            return bad
        text = (PREFIX + text)[:MAX_TEXT]
        now, to, dropped = self.clock(), [], []
        for h in hs:
            with self.lock:
                st = self._st(h)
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

    def simulate(self, event, text, subject=None, handle=None):
        """A simulated message the user sends to check the way out (commander msg_4aadfe710fe6): to `handle`, or to
        every session that takes `event`; sent now, in this thread, one after the other, each answered: -> {ok,
        results: [{handle, ok, message_id?, t, error?}]} or {ok: False, error, code}. SIM_PREFIX is always put
        first. Not the idle / bags send time; one a session every SIM_GAP_S; a session backing off is not tried."""
        hs, bad = self._check(event, text, subject, None, handle)
        if bad:
            return bad
        if not hs:
            return {"ok": False, "error": f"没有会话订阅 {event}", "code": 404}
        body = (SIM_PREFIX + text)[:MAX_TEXT]
        out = []
        for h in hs:
            now = self.clock()
            with self.lock:
                st = self._st(h)
                last = st.get("sim_t")
                if last is not None and now - last < SIM_GAP_S:
                    why = f"{SIM_GAP_S - (now - last):.0f} 秒后才能再发（同一会话 10 秒内只发一条模拟消息）"
                elif now < st["until"]:
                    why = f"退避中，{st['until'] - now:.0f} 秒后再试（上次失败：{(st.get('last') or {}).get('error') or '?'}）"
                else:
                    why = None
                    st["sim_t"] = now
            if why:
                out.append({"handle": h, "ok": False, "t": round(now, 1), "error": why})
                continue
            r = self.send_now(h, subject or "模拟消息测试", body, event, simulate=True)
            if r is None:
                out.append({"handle": h, "ok": False, "t": round(self.clock(), 1), "error": "没有发：刚注销或刚进入退避"})
            elif r.get("ok"):
                out.append({"handle": h, "ok": True, "t": round(self.clock(), 1), "message_id": r.get("message_id")})
            else:
                out.append({"handle": h, "ok": False, "t": round(self.clock(), 1), "error": r.get("error") or "发送失败"})
        return {"ok": True, "results": out}

    def _st(self, h):
        """Its send state (under the lock)."""
        return self.state.setdefault(h, {"fails": 0, "until": 0.0, "dropped": 0, "last": None})

    def send_now(self, h, subject, text, event, simulate=False):
        """One send and its bookkeeping (the sender thread; tests call it directly). Checked again when its turn
        comes (review-524fae4 items 2-3): no longer registered -> not sent; backing off since it was queued (an
        earlier message failed) -> dropped and counted, never tried. -> the send's result, or None when skipped."""
        with self.lock:
            if h not in self.sessions:
                skip = "unregistered"
            elif self.clock() < self._st(h)["until"]:
                self._st(h)["dropped"] += 1
                skip = "backoff"
            else:
                skip = None
        if skip:
            self.log({"orca_send": "dropped", "event": event, "handles": [h], "why": skip,
                      **({"simulate": True} if simulate else {})})
            return None
        r = self.send(h, subject, text)
        now = self.clock()
        with self.lock:
            if h not in self.sessions:   # unregistered while it was sent: no state comes back for it
                st = None
            else:
                st = self._st(h)
                if r.get("ok"):
                    st.update(fails=0, until=0.0, last={"t": round(now, 1), "ok": True, "message_id": r.get("message_id")})
                else:
                    st["fails"] += 1
                    wait = min(BACKOFF_MAX_S, BACKOFF_S * 2 ** (st["fails"] - 1))
                    st.update(until=now + wait, last={"t": round(now, 1), "ok": False, "error": r.get("error")})
        if r.get("ok"):
            self.log({"orca_send": "ok", "event": event, "handle": h, "message_id": r.get("message_id"),
                      **({"simulate": True} if simulate else {})})
        else:
            self.log({"orca_send": "failed", "event": event, "handle": h, "error": r.get("error"), "kind": r.get("kind"),
                      **({"simulate": True} if simulate else {}),
                      **({"fails": st["fails"], "backoff_s": st["until"] - now} if st else {})})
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
        """Stop the sender: what is still queued is not sent, it is counted in one log line (review-524fae4 item 9)."""
        left = []
        while True:
            try:
                item = self.q.get_nowait()
            except queue.Empty:
                break
            if item is not None:
                left.append(item[0])
        if left:
            self.log({"orca_send": "dropped", "handles": sorted(set(left)), "count": len(left), "why": "close"})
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
        finally:
            e.close()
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
    r.add_argument("--events", default="all", help="逗号分开：idle,grind,longmove,bags,blind 或 all（默认）")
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
