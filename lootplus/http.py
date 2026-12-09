"""loot+'s HTTP handlers (docs/design-loot-plus-20261209.md 3.1, 3.4, 7.3), forwarded by the long move's server
(longmove/http.py: 127.0.0.1 only, the Host header checked; a POST must be JSON and come from no page or the server's
own page). They only change the Looter's state under the service's lock and never call the game: every game call is
made by looter.tick(). A run's wait_s is waited without the lock.

  GET  /api/loot              looter.state(): mode, auto, parts, levels (capped, auto_off), status (idle / waiting /
                              running / yielded / held / off), the run, the last 20 summaries, the manual list, the last
                              refusal, the hold, today's calls
  POST /api/loot/run          {"wait_s"?: 0-120, "why"?: text, "by"?: name} -> {"ok", "accepted", "why", "run"}; wait_s
                              > 0: answered when that run ends (or wait_s after), with "done": {"how", "summary"} and
                              "summary" (the run's summary line, 7.1)
  POST /api/loot/hold         {"by": name, "s"?: 0-900 (default 300), "why"?: text} -> Y1: nothing is sent until then
  POST /api/loot/release      {"by": name} -> the hold ends early"""
import time

GET_PATHS = ("/api/loot",)
POST_PATHS = ("/api/loot/run", "/api/loot/hold", "/api/loot/release")
MAX_WAIT_S = 120.0
MAX_HOLD_S = 900.0
DEFAULT_HOLD_S = 300.0
MAX_TEXT = 200
MAX_BY = 60
POLL_S = 0.5


def _text(req, key, limit, required=False):
    v = req.get(key)
    if v is None and not required:
        return None, None
    if not isinstance(v, str) or not v.strip() or len(v) > limit:
        return None, f"'{key}' must be a non-empty string up to {limit} chars"
    return v.strip(), None


def _secs(req, key, top, default=None):
    v = req.get(key, default)
    if v is None:
        return None, None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= top:
        return None, f"'{key}' must be seconds 0-{int(top)}"
    return float(v), None


def get(looter, lock, path):
    """-> (status code, body). Under the service's lock (review-lootplus-code-20261209 item 10: state() reads the
    dicts the tick changes, and held() clears an old hold)."""
    if looter is None:
        return 503, {"ok": False, "error": "loot+ 没在运行"}
    with lock:
        return 200, looter.state()


def post(looter, lock, path, req, sleep=time.sleep, mono=time.monotonic):
    """-> (status code, body). req: the parsed JSON object."""
    if looter is None:
        return 503, {"ok": False, "error": "loot+ 没在运行"}
    by, err = _text(req, "by", MAX_BY, required=path != "/api/loot/run")
    if err:
        return 400, {"ok": False, "error": err}
    why, err = _text(req, "why", MAX_TEXT)
    if err:
        return 400, {"ok": False, "error": err}
    if path == "/api/loot/hold":
        s, err = _secs(req, "s", MAX_HOLD_S, DEFAULT_HOLD_S)
        if err:
            return 400, {"ok": False, "error": err}
        with lock:
            return 200, looter.hold(by, s, why)
    if path == "/api/loot/release":
        with lock:
            return 200, looter.release(by)
    wait_s, err = _secs(req, "wait_s", MAX_WAIT_S, 0.0)
    if err:
        return 400, {"ok": False, "error": err}
    t0 = mono()
    with lock:
        r = looter.start_run("api", by=by, why=why)
    out = {"ok": True, **r}
    if not r.get("accepted") or not wait_s:
        return 200, out
    done = looter.run_done(r["run"])
    while done is None and mono() - t0 < wait_s:        # without the lock: the ticks go on
        sleep(POLL_S)
        done = looter.run_done(r["run"])
    out["done"] = done
    if done:
        out["summary"] = done.get("summary")
    return 200, out
