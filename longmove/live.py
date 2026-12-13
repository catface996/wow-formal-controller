"""The long move's real surroundings (engine.Walker's deps): the collector's snapshot and API, the game's MCP
servers, the route planner, the log file.

  view()            data/snapshot.json (members: pos, map, life, combat, attacked, flying, transport, swimming, hp %,
                    mana %, id) + module 2 through the collector's GET /api/party (main, travel state, retreat).
                    None when either cannot be read (the walker then waits).
  call(m, tool, a)  one MCP call for member m (its server from collector/config.json, one session each, reopened
                    once on a transport error). An isError answer, an {"ok": false} answer or an "ERR ..." text
                    raises GameError.
  call_now(m, tool, a)  call, never held by the backoff pace below (the walker's stops: the halt of the main,
                    Supervisor msg_931eb11493bf; the stop of a looter when the move ends, msg_9760a9a6f6b4; a ride's
                    leave_transport, msg_52ca00475b5e); it still counts as m's last call, the next one is paced from
                    it. A lost answer's resend: at once too. No pacing wait ever holds m's lock (_pace_unlocked):
                    every send of call / call_patient (a lost answer's resend and a busy one's included) waits for its
                    pace and its pauses outside the lock, and under it looks at pace_wait again (> 0: it lets go and
                    waits again); the session is only ever used under the lock.
  call_once(m, tool, a)  loot+'s call (docs/design-loot-plus-20261209.md 2.2): never waits and never sends twice. m's
                    lock taken without waiting and pace_wait(m) 0, else Deferred (wait_s; not a GameError), nothing
                    sent, sent_t untouched; then one send (sent_t marked); a lost answer (McpError, OSError, ValueError,
                    HTTPException) is not sent again: the session is dropped and GameError(lost=True) raised (the
                    server may or may not have run it); a busy or error answer: GameError, not sent again.
  record()          the raw snapshot record (no compose: loot+ reads its corpses, bags and mobs), None when there is
                    none.
  call_patient(m, tool, on_busy, a)  call, but an answer the server refused as busy ("server busy", "Too many open
                    files") is sent again after 1, 2, 3 s (BUSY_TOOLS); on_busy is asked before each pause,
                    cancelled() ends one. While the collector backs off: once, after pace_s.
  backoff()         the collector's backoff as the record publishes it (backoff_of: {"on": True, "pace_s", ...} while
                    the latest record is fresh and says so (fresh: snapshot.is_stale's standard or the walker's
                    snapshot_max_age_s, backoff_fresh), else {"on": False, "stale"}). Meanwhile every call to a
                    member goes out pace_s (3 s) after the last one to it (call and call_patient wait for that:
                    Live._enter / _pace_unlocked; call_now does not); pace_wait(m) says how long the next one to m would wait (the
                    walker holds a call for a later tick rather than wait inside one).
  plan(req)         route.service.RouteService.route (made on first use: it loads the client data and opens its own
                    path_plan sessions, whose calls are paced like call: make_route / Live.route_pace; its links are
                    route/links.json plus longmove/links.json: the Deeprun Tram). req["avoid"] (flight node ids or
                    name fragments the party has not discovered)
                    becomes route's "known": every flight node of the faction except those.
  clock()           time.time.
  load_nodes() / save_nodes(d)   what the walker learnt about the five's flight nodes, data/longmove/nodes.json.
  load_fights() / save_fights(s) the fight seconds of the last walk segments (the fight estimate),
                    data/longmove/fights.json.
  load_danger() / save_danger(d) the high-level hostile mobs seen (longmove/danger.py), data/longmove/danger.json.
  shore_waits()     the members whose guard waits ashore for the main to leave the water (the shore_wait of its
                    decision record data/decisions/<member>.json; review-small4-20261210 medium 2).
  sheep()           the live guards' sheep marks (data/marks, decide/marks.py read_all; G2, Supervisor
                    msg_b282b61c5973): {"sheep": {mob id: until}, "problems": {file: why}}; the walker and loot+ wait
                    while one is live (longmove/sheep.py).
  load_water() / save_water(d) where W5 stopped a move for water (longmove/water.py), data/longmove/water.json; a file
                    that is not a JSON object is set aside as water.bad-<time>.json (load raises); written through a
                    temp file and a replace (retried: Windows refuses a replace while a reader has the file open).
  danger_sightings() GET /api/sightings: the hostile creatures (10-minute cache) and hostile NPCs (cache and atlas)
                    that can attack, by map, for that memory.
  load_outbox() / save_outbox(e) the notify messages not sent yet (a running move's armed one, an ended move's
                    pending / failed one), data/longmove/notify_outbox.json.
  flight_masters(m) GET /api/sightings?role=flightmaster&near=m (what the five have seen in the last 10 minutes).
  notify(to, s, b)  one Orca message (orca_notify: a handoff to `to`, or a reply to reply_to) for a start's notify.
  log(e)            logs/longmove.jsonl, rotated like every module log (collector/logfile.py)."""
import http.client
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from collector import logfile, mcp, snapshot
from collector import config as collector_config
from collector.runner import BACKOFF_POLL_S

from .config import ROOT

API = "http://127.0.0.1:{port}"
HTTP_TIMEOUT_S = 1.5
RETRY_TOOLS = {"path_plan", "flight_map", "move_to", "follow", "look", "status"}   # safe to send twice; fly is not
# the game server sheds load (2026-12-07 12:49-12:58 UTC: "ERR server busy" every 3-8 s for 1-2.5 s, and its
# sidecar "Too many open files"): one refused move_to stopped a walk 116 yd short. Live.call_patient sends a refused
# call of a BUSY_TOOLS tool again after these pauses; a call still refused after the last one fails as before. The
# walker uses it only where one failure stops the whole move (its step, path_plan, flight_map): the loops that
# already shrug off a failure and send again a few seconds later (rides, the flight master gathering, loot, follow,
# halt) keep the one-shot call, so no member gets an order from a view seconds old (review busy-retry item 1).
# While the collector backs off (below) a refused call is sent again once, pace_s later, instead.
BUSY_WAITS_S = (1.0, 2.0, 3.0)
PAUSE_SLICE_S = 0.25          # a stop asked for during a pause ends it this soon (the console kills ~4.5 s after)
BUSY_TOOLS = RETRY_TOOLS - {"follow"}
BUSY_RE = re.compile(r"server busy|too many open files", re.I)   # a bare "sidecar transport error" is no refusal
# The collector's backoff (Supervisor msg_c559a8784f0f, 2026-12-09: "longmove 也跟着采集器的退避放慢（退避期间它的读和
# 移动命令间隔也拉到 3 秒级），统一一个退避状态，别各自乱重试加重 sidecar 负担"): the long move follows the "backoff" of the
# latest snapshot record (collector/runner.py backoff_state) while that record is fresh (snapshot.is_stale: a stopped
# collector's last record says nothing, the long move then paces as it always did). Meanwhile every game call to a
# member goes out pace_s (the published one, BACKOFF_POLL_S at least) after the last one to that member
# (Live._enter; per member, as the collector reads each member once a round: the five boards / flies of one tick stay
# together), and a refused call is sent again once, pace_s later (no 1 / 2 s resends).
BACKOFF_READ_S = 1.0          # Live.backoff reads the snapshot again when its last read is older than this
# Live.shore_waits: a guard's decision record at most this old says what it does now (a guard decides about once a
# second; 5 s: a few rounds late, not a guard that stopped)
SHORE_WAIT_FRESH_S = 5.0
PACE_MAX_S = 60.0             # a published period above this (the collector's own limit) is not followed
MSG_ID = re.compile(r"\bmsg_[0-9A-Za-z]+\b")
DRINK_AURAS = ("Drink", "Food", "Refreshment")   # as decide/trees/shared.py: eating / drinking (loot leaves them)


def orca_exe(cfg):
    """The Orca CLI: orca_exe when that file exists, else orca on PATH, else None."""
    exe = cfg.get("orca_exe") or ""
    if exe and Path(exe).is_file():
        return exe
    return shutil.which("orca")


def kill_tree(p):
    """Kill a process and everything it started (orca.exe is a launcher: the CLI runs in its Orca.exe child)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            p.kill()
    except (OSError, subprocess.SubprocessError):
        pass


def bounded_run(args, body, limit):
    """Run args with the body in a temporary file (passed as --body-file <path>) and its output in temporary files,
    no pipes: a child that inherits them cannot keep this waiting (review 2026-12-07: subprocess.run with
    capture_output waited 8 s on a grandchild after a 1 s timeout). At most `limit` s, then the whole tree is
    killed. -> (returncode, stdout bytes, stderr bytes); raises subprocess.TimeoutExpired / OSError."""
    fd, path = tempfile.mkstemp(prefix="longmove-notify-", suffix=".txt")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(body.encode("utf-8"))
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            i = args.index("--body-file") + 1 if "--body-file" in args else None
            argv = [path if k == i else a for k, a in enumerate(args)]
            p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out,
                                 stderr=err, shell=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                rc = p.wait(timeout=limit)
            except subprocess.TimeoutExpired:
                kill_tree(p)
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
                raise
            out.seek(0)
            err.seek(0)
            return rc, out.read(), err.read()
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def orca_terminal_ok(cfg, handle, run=bounded_run, limit=None):
    """Does this Orca terminal handle exist? (orca terminal show --terminal <h> --json; checked when a start asks for
    notify, so a mistyped handle is refused while the executor is awake: 2026-12-07 07:26 a start named
    term_f7d20604-b194-... for -b198-..., and its end notice failed terminal_not_found.) -> True / False (Orca said it
    is stale or unknown) / None (could not tell: no CLI, a timeout, an answer it could not read). limit: seconds
    (default notify_timeout_s)."""
    exe = orca_exe(cfg)
    if not exe:
        return None
    try:
        rc, out, _err = run([exe, "terminal", "show", "--terminal", handle, "--json"], "",
                            float(limit or cfg.get("notify_timeout_s") or 10.0))
        d = json.loads((out or b"").decode("utf-8", "replace") or "{}")
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    if not isinstance(d, dict):
        return None
    term = ((d.get("result") or {}).get("terminal") or {}) if d.get("ok") is True else {}
    if term.get("handle") == handle:
        # an exited terminal is still listed (orphaned, not connected): a message to it is never read (2026-12-07
        # 08:3x: the executor's old -b198- terminal after it moved to a new one)
        return not (term.get("orphaned") is True or term.get("connected") is False)
    code = str((d.get("error") or {}).get("code") or "") if isinstance(d.get("error"), dict) else ""
    return False if d.get("ok") is False and ("stale" in code or "not_found" in code or "unknown" in code) else None


def orca_notify(cfg, to, subject, body, reply_to=None, run=bounded_run):
    """One Orca message from orca_from (user 2026-12-07 via the Supervisor: "实现一个支持 orca cli 发消息的能力"):
    reply_to: orchestration reply --id <reply_to> (it wakes that message's sender), else orchestration send --to <to>
    --type handoff --subject <subject> (a status never wakes). An argument list, no shell, the body from a file
    (--body-file: no quoting of any text), at most notify_timeout_s (bounded_run). -> {ok, message_id} or
    {ok: False, error, kind}: kind "timeout" (it may have arrived), "gone" (the target terminal does not exist), or
    "error" (anything else: Orca not running, no CLI). Exit code 0 counts as delivered, a message id or not."""
    exe = orca_exe(cfg)
    if not exe:
        return {"ok": False, "kind": "error",
                "error": "orca CLI not found (longmove/config.json orca_exe, or orca on PATH)"}
    frm, limit = cfg.get("orca_from"), float(cfg.get("notify_timeout_s") or 10.0)
    if reply_to:
        args = [exe, "orchestration", "reply", "--id", reply_to, "--from", frm, "--body-file", "-"]
    else:
        args = [exe, "orchestration", "send", "--to", to, "--from", frm, "--type", "handoff", "--subject", subject,
                "--body-file", "-"]
    try:
        rc, out, err = run(args, body, limit)
    except subprocess.TimeoutExpired:
        return {"ok": False, "kind": "timeout", "error": f"orca did not answer in {limit:g} s"}
    except OSError as e:
        return {"ok": False, "kind": "error", "error": f"orca: {e}"[:200]}
    out = (out or b"").decode("utf-8", "replace")
    m = MSG_ID.search(out)
    if rc == 0:
        return {"ok": True, "message_id": m.group(0) if m else None}
    err = ((err or b"").decode("utf-8", "replace") or out).strip()
    text = f"orca exit {rc}: {err[:200]}"
    gone = any(k in err for k in ("terminal_not_found", "terminal_handle_stale", "has no live pane"))
    return {"ok": False, "kind": "gone" if gone else "error", "error": text}


class GameError(Exception):
    """A game call that failed. lost: its answer was lost (the server may or may not have run it; call_once)."""

    def __init__(self, *args, lost=False):
        super().__init__(*args)
        self.lost = lost


class Deferred(Exception):
    """Live.call_once did not send (not a GameError): the member's pace is not due (why "pace", wait_s left) or its
    lock is held by another call (why "lock", wait_s None). The caller sends it on a later tick, judged afresh."""

    def __init__(self, member, tool, why, wait_s=None):
        super().__init__(f"{member} {tool}: deferred ({why}" + (f", {wait_s:.1f} s" if wait_s is not None else "") + ")")
        self.member, self.tool, self.why, self.wait_s = member, tool, why, wait_s


def answer_error(tool, out):
    """A game answer that reports a failure -> the GameError text; None for a good answer."""
    if isinstance(out, dict) and out.get("ok") is False:
        return f"{tool}: {str(out.get('error') or out)[:200]}"
    if isinstance(out, str) and out.strip().upper().startswith("ERR"):
        return f"{tool}: {out.strip()[:200]}"
    return None


def utc(ts=None):
    return datetime.fromtimestamp(time.time() if ts is None else ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-5] + "Z"


def member_view(m):
    m = m if isinstance(m, dict) else {}
    hp, pw = m.get("hp") or {}, m.get("power") or {}
    return {"id": m.get("id"), "pos": m.get("pos"), "map": m.get("map"), "zone": m.get("zone"), "life": m.get("life"),
            "combat": bool(m.get("combat")), "attacked": bool(m.get("attacked") or m.get("attackers")),
            "flying": bool(m.get("flying")), "transport": bool(m.get("transport")),
            # the transport's guid when the status gives one (engine._on_this: swimming never overrules being on it)
            "transport_id": m.get("transport_id"),
            "swimming": bool(m.get("swimming")), "level": m.get("level"),
            # the record's bag read ({free, total, age_s}): the walker's own looting picks by loot+'s rule, the most
            # usable free slots (engine.loot_pick, Supervisor msg_32f5906e5ee8 B)
            "bags": {k: m["bags"].get(k) for k in ("free", "total", "age_s")} if isinstance(m.get("bags"), dict) else None,
            # the underwater-breath bar as the status read it ({remaining_sec, max_sec, state}, None while it breathes):
            # the walk waits for a member short of air (engine.short_of_air, W5)
            "breath": m.get("breath") if isinstance(m.get("breath"), dict) else None,
            # ... and how old that status is (the walker does not use one older than water_status_max_s, as the guard
            # does not use one older than 10 s: review-breath-w1-w5-20261209 item 7)
            "status_age_s": m.get("status_age_s"),
            "hp_pct": hp.get("pct") if isinstance(hp, dict) else None,
            "mana_pct": pw.get("pct") if isinstance(pw, dict) and pw.get("type") == "mana" else None,
            "drinking": any(isinstance(a, dict) and a.get("name") in DRINK_AURAS for a in m.get("auras") or []),
            "transports": [t for t in m.get("transports") or [] if isinstance(t, dict)],
            # W-D (danger.Memory.forget_unseen): this round's look was read (the record's ok) / came back with 40
            # units (look_full, only while the collector's loot_window_s > 0; None: not known)
            "look_ok": m.get("ok") is True,
            "look_full": m.get("look_full") if isinstance(m.get("look_full"), bool) else None}


LINKS = ROOT / "longmove" / "links.json"


def make_route(links_path=LINKS, pace=None):
    """route's planner with route's own links and the long move's (the tram). pace(member, tool) (Live.route_pace):
    asked before each game call of route's Prober (its path_plan checks of a plan's walks, a status when the snapshot
    is old; route/verify.py), which keeps its own sessions and timeout (PacedClient), so those calls follow the
    collector's backoff as the walker's do (review-mcp-keepalive-final-20261209 item 2). None: route's own Prober."""
    from route import config as route_config
    from route.service import RouteService
    from route.verify import Prober
    from route.world import load_links
    rcfg = route_config.load()
    links = load_links(route_config.path_of(rcfg, "links")) + load_links(links_path)
    if pace is None:
        return RouteService(cfg=rcfg, links=links)
    members, mcp_config = route_config.members(rcfg)
    member_of = {server: name for name, server in members.items()}
    timeout = rcfg["plan_timeout_s"]

    def client(server):          # the session Prober would open itself (route/verify.Prober._client), paced
        return PacedClient(lambda: mcp.Client(server, mcp_config, timeout=timeout), member_of.get(server), pace)
    more = {}                    # a route that opens several sessions a member (its config's sessions_per_member)
    if "sessions_per_member" in rcfg:
        more["sessions_per_member"] = rcfg["sessions_per_member"]
    prober = Prober(members, mcp_config, timeout_s=timeout, max_age_s=rcfg["snapshot_max_age_s"],
                    client_factory=client, **more)
    return RouteService(cfg=rcfg, links=links, prober=prober)


class PacedClient:
    """One of route's own MCP sessions (route/verify.Prober: client_factory) whose calls are paced like the walker's:
    pace(member, tool) before each one; the session itself (its initialize) opens at the first call, after that
    pace (as Live._send's new session does). close() ends it (collector.mcp.discard)."""

    def __init__(self, open_client, member, pace):
        self._open, self.member, self.pace, self.client = open_client, member, pace, None

    def call(self, tool, **args):
        self.pace(self.member, tool)
        if self.client is None:
            self.client = self._open()
        return self.client.call(tool, **args)

    def close(self, *a, **k):
        if self.client is not None:
            return self.client.close(*a, **k)
        return None


def resolve_nodes(nodes, items, what="avoid"):
    """ids or name fragments (any case) -> [(id, name)]; a fragment that names no node raises ValueError."""
    out = []
    for a in items:
        if isinstance(a, int) and not isinstance(a, bool) or (isinstance(a, str) and a.strip().isdigit()):
            hit = [n for n in nodes if n["id"] == int(a)]
        else:
            q = str(a).strip().lower()
            hit = [n for n in nodes if q and q in n["name"].lower()]
        if not hit:
            raise ValueError(f"{what}: 没有叫 {a!r} 的飞行点")
        out += [(n["id"], n["name"]) for n in hit if n["id"] not in [i for i, _ in out]]
    return out


def known_without(nodes, faction, avoid):
    """-> (the ids of this faction's flight nodes except the avoided ones, the avoided names). avoid: ids or name
    fragments (any case); a fragment that names no node raises ValueError."""
    gone = resolve_nodes(nodes, avoid)
    out, names = {i for i, _ in gone}, []
    for _i, nm in gone:
        if nm not in names:
            names.append(nm)
    known = sorted(n["id"] for n in nodes if n.get("faction") in (faction, "both") and n["id"] not in out)
    return known, names


def known_only(nodes, faction, discovered, allow, avoid, start, depart_yd):
    """Default-deny (field note 8): the nodes all five are known to have, the request's allow list, and a flight
    master within depart_yd of the start (start = (map, [x, y, z]) or None: its flight_map opens it), minus avoid.
    -> (known ids, a note for the warnings)."""
    by_id = {n["id"]: n for n in nodes if n.get("faction") in (faction, "both")}
    known = {int(i) for i in discovered if int(i) in by_id}
    allowed = [(i, nm) for i, nm in resolve_nodes(nodes, allow or [], "allow") if i in by_id]
    known |= {i for i, _ in allowed}
    near = []
    if start and depart_yd:
        m, p = start
        for n in by_id.values():
            if n["map_id"] == m and n["id"] not in known and \
                    ((n["x"] - p[0]) ** 2 + (n["y"] - p[1]) ** 2 + (n["z"] - p[2]) ** 2) ** 0.5 <= depart_yd:
                near.append((n["id"], n["name"]))
        known |= {i for i, _ in near}
    gone = {i for i, _ in resolve_nodes(nodes, avoid or [])}
    known -= gone
    names = [by_id[i]["name"].split(",")[0] for i in sorted(known)]
    note = (f"只飞五个人都开过的飞行点（{len(names)} 个：{'、'.join(names) or '无'}）"
            + (f"；出发点附近的 {'、'.join(nm.split(',')[0] for _, nm in near)} 也算（到了用 flight_map 就开了）" if near else "")
            + (f"；本次另外允许 {'、'.join(nm.split(',')[0] for _, nm in allowed)}" if allowed else "")
            + "。别的航点开过的话，用 POST /api/longmove/nodes 告诉长途移动")
    return sorted(known), note


SIGHTINGS_LIMIT = 5000   # danger_sightings: the cache cuts before the hostile filter here (528 NPCs on 2026-12-08)
MOB_KEYS = ("id", "name", "level", "rank", "reaction", "pos")   # the record's mobs the walker reads (danger.py)
ZONE_MAX_AGE_S = 10.0    # mob_zone: a viewer's status older than this gives no zone (read every 2 s: 4 misses or more)


def mob_zone(x, members, max_age_s=ZONE_MAX_AGE_S):
    """A record mob's zone: the status zone of its nearest viewer (the record's "nearest"), as the sightings cache
    keeps one (danger.Capitals: Sewer Beast in Stormwind's canals); None when not known or when that status (the
    member's last good one, status_age_s) is older than max_age_s: it may have left the city since
    (review-longmove-capital-rares 4; None judges with the usual radius)."""
    m = members.get(x.get("nearest")) if isinstance(members, dict) and isinstance(x.get("nearest"), str) else None
    z = m.get("zone") if isinstance(m, dict) else None
    age = m.get("status_age_s") if isinstance(m, dict) else None
    if isinstance(age, (int, float)) and not isinstance(age, bool) and age > max_age_s:
        return None
    return z if isinstance(z, str) and z else None


# since 2026-12-08 the record's mobs also carry kind ("creature" / "npc": hostile NPCs are mobs now) and an NPC its
# roles: passed on when the record has them, so danger.py judges a hostile NPC in view by the NPC line and a guard by
# its roles (danger.roles_guard: gossip alone or none)
MOB_KIND_KEYS = ("kind", "roles")


def compose(rec, party, max_age_s):
    """The walker's view from a fresh snapshot record and /api/party, or None when module 2's output is missing or
    older than max_age_s (module 2 stopped: its main / travel / retreat would be frozen). Each mob carries MOB_KEYS
    and its zone (mob_zone); range_yd: the record's (its mobs are the ones within it of a member: W-D's forget_unseen
    drops no place farther than that from its viewer)."""
    if not isinstance(party, dict) or not party.get("ok"):
        return None
    age = party.get("age_s")
    if not isinstance(age, (int, float)) or age > max_age_s:
        return None
    members = rec.get("members") or {}
    return {"ts": float(rec.get("ts") or 0), "status_s": rec.get("status_s"), "range_yd": rec.get("range_yd"),
            "members": {n: member_view(m) for n, m in members.items()},
            "mobs": [dict({k: x.get(k) for k in MOB_KEYS}, zone=mob_zone(x, members),
                          **{k: x[k] for k in MOB_KIND_KEYS if k in x})
                     for x in rec.get("mobs") or [] if isinstance(x, dict)],
            "main": party.get("main"), "travel": (party.get("travel") or {}).get("state"),
            "retreat": bool((party.get("retreat") or {}).get("on")),
            "retreat_why": (party.get("retreat") or {}).get("why")}


def record_stub(rec):
    """What backoff_of needs from a snapshot record (its age, its period, its backoff); None for no record."""
    return {k: rec.get(k) for k in ("ts", "poll_s", "backoff")} if isinstance(rec, dict) else None


def backoff_fresh(rec, now=None, max_age_s=None):
    """Whether backoff_of takes the record as fresh: by snapshot.is_stale's standard, or (max_age_s: Live.backoff
    passes the walker's snapshot_max_age_s) at most max_age_s old and not more than snapshot.FUTURE_S in the future,
    the standard live.view takes a record by since small-11 C (review-small11-20261210 medium: judged by is_stale's
    3 s alone, a record 3-5 s old with the collector's backoff on gave the walker a view but no backoff, and its calls
    on that view went out unpaced). Either one is enough: loot+ acts on a record by is_stale (Live.record), the walker
    by snapshot_max_age_s, and the pacing holds for every record one of them acts on."""
    if not snapshot.is_stale(rec, now):
        return True
    age = snapshot.age_s(rec, now)
    return max_age_s is not None and age is not None and -snapshot.FUTURE_S <= age <= max_age_s


def backoff_of(rec, now=None, max_age_s=None):
    """The collector's backoff as the long move follows it, from a snapshot record (or its record_stub):
    {"on": True, "since", "why", "poll_s", "configured_s", "slowed", "pace_s" (a member's game calls at least this far
    apart: the published pace_s, BACKOFF_POLL_S at least)} while the record is fresh (backoff_fresh; max_age_s: the
    walker's snapshot_max_age_s) and its "backoff" is on; else {"on": False, "stale": True when there is no fresh
    record (the collector stopped or is late: the long move paces as it always did)}. The collector's rounds keep their
    period meanwhile (only its extra reads slow down), so the long move judges its views as always."""
    if not isinstance(rec, dict) or not backoff_fresh(rec, now, max_age_s):
        return {"on": False, "stale": True}
    b = rec.get("backoff")
    if not isinstance(b, dict) or b.get("on") is not True:
        return {"on": False, "stale": False}
    p = b.get("pace_s")
    ok = isinstance(p, (int, float)) and not isinstance(p, bool) and 0 < p <= PACE_MAX_S
    return {"on": True, "since": b.get("since"), "why": b.get("why"), "poll_s": b.get("poll_s"),
            "configured_s": b.get("configured_s"), "slowed": b.get("slowed"),
            "pace_s": max(float(BACKOFF_POLL_S), float(p) if ok else BACKOFF_POLL_S)}


class Live:
    def __init__(self, cfg, collector_cfg_path=None, log_path=None, client_factory=None):
        self.cfg = cfg
        self.client_factory = client_factory or (lambda server: mcp.Client(server, self.mcp_config, timeout=5.0))
        ccfg = collector_config.load(collector_cfg_path) if collector_cfg_path else collector_config.load()
        self.members = {n: m["server"] for n, m in ccfg["members"].items()}
        self.mcp_config = ccfg.get("mcp_config") or str(mcp.DEFAULT_CONFIG)
        self.api = API.format(port=ccfg.get("sightings_port") or 8771)
        self.log_path = log_path or ROOT / "logs" / "longmove.jsonl"
        self.clients = {}
        self.locks = {n: threading.Lock() for n in self.members}
        self.route = None
        self.route_lock = threading.Lock()
        self.nodes_path = ROOT / "data" / "longmove" / "nodes.json"
        self.fights_path = ROOT / "data" / "longmove" / "fights.json"
        self.danger_path = ROOT / "data" / "longmove" / "danger.json"
        self.water_path = ROOT / "data" / "longmove" / "water.json"
        self.zones_path = ROOT / "data" / "longmove" / "zones.json"   # no-go zones (zones.py)
        self.outbox_path = ROOT / "data" / "longmove" / "notify_outbox.json"
        self.decisions_dir = ROOT / "data" / "decisions"   # the guards' decision records (shore_waits)
        self.marks_dir = ROOT / "data" / "marks"   # the live guards' mob marks (sheep): never data/marks-dry
        self.snapshot_path = snapshot.SNAPSHOT
        self.sleep = time.sleep
        self.mono = time.monotonic   # the backoff's spacing (a step of the wall clock never makes a call wait long)
        self.sent_t = {}             # member -> mono() when its last game call went out (Live._enter)
        self.bo_rec = self.bo_read_t = None   # the last snapshot record read (record_stub) and when (mono)
        self.party_last = None       # small-11 C: the last good /api/party answer and when it came (mono): view

    def clock(self):
        return time.time()

    @staticmethod
    def _read_json(path, kind):
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            return d if isinstance(d, kind) else kind()
        except (OSError, ValueError):
            return kind()

    @staticmethod
    def _write_json(path, d):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            pass

    def load_nodes(self):
        return self._read_json(self.nodes_path, dict)

    def save_nodes(self, d):
        self._write_json(self.nodes_path, d)

    def load_fights(self):
        return self._read_json(self.fights_path, list)

    def save_fights(self, samples):
        self._write_json(self.fights_path, samples)

    def danger_sightings(self):
        """-> {map: [{name, level, rank, reaction, pos, t, kind, roles, zone}]}: the hostile creatures in the sightings cache and the
        hostile NPCs in the cache and the atlas (atlas=1) that can attack (state.can has attack when it says; the atlas
        keeps no can: hostile is enough). Before 2026-12-08 a hostile NPC never came in the record's mobs (Supervisor:
        Samantha Swifthoof); now the ones in sight do, the cache and the atlas still bring the rest. t: when it was seen
        last; zone: its nearest viewer's status zone (danger.Capitals)."""
        out = {}
        for q in ({"category": "mob_hostile", "alive": 1, "limit": SIGHTINGS_LIMIT},
                  {"category": "npc", "alive": 1, "atlas": 1, "limit": SIGHTINGS_LIMIT}):   # the limit applies first
            for x in self._get("/api/sightings", **q).get("items") or []:
                st = x.get("state") if isinstance(x, dict) else None
                if not isinstance(st, dict) or st.get("reaction") != "hostile" or st.get("alive") is False:
                    continue
                if isinstance(st.get("can"), list) and "attack" not in st["can"]:
                    continue
                m = x.get("map")
                if not isinstance(m, int) or isinstance(m, bool):
                    continue
                out.setdefault(m, []).append({"name": st.get("name"), "level": st.get("level"), "rank": st.get("rank"),
                                              "reaction": "hostile", "pos": x.get("pos"), "t": x.get("last_seen"),
                                              "kind": "npc" if q["category"] == "npc" else "creature",
                                              "roles": st.get("roles") if isinstance(st.get("roles"), list) else [],
                                              "zone": x.get("zone") if isinstance(x.get("zone"), str) else None})
        return out

    def load_danger(self):
        """danger.json; one that is there but not a JSON object is copied to danger.bad-<time>.json first and the
        error raised (the walker logs it and starts empty; review 7: the seeded places were lost silently)."""
        try:
            text = self.danger_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        try:
            d = json.loads(text)
            if isinstance(d, dict):
                return d
            why = f"not a JSON object but {type(d).__name__}"
        except ValueError as x:
            why = f"not JSON: {x}"
        bad = self.danger_path.with_name(f"danger.bad-{time.strftime('%Y%m%dT%H%M%S')}.json")
        shutil.copyfile(self.danger_path, bad)
        raise ValueError(f"{self.danger_path.name} {why}; copied to {bad.name}")

    def save_danger(self, d):
        self._write_json(self.danger_path, d)

    def load_water(self):
        """water.json (small-4 C) or None when there is none; one that is there but not a JSON object is copied to
        water.bad-<time>.json first and the error raised (the walker logs it and starts with an empty memory)."""
        try:
            text = self.water_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        try:
            d = json.loads(text)
            if isinstance(d, dict):
                return d
            why = f"not a JSON object but {type(d).__name__}"
        except ValueError as x:
            why = f"not JSON: {x}"
        bad = self.water_path.with_name(f"water.bad-{time.strftime('%Y%m%dT%H%M%S')}.json")
        shutil.copyfile(self.water_path, bad)
        raise ValueError(f"{self.water_path.name} {why}; copied to {bad.name}")

    def save_water(self, d, tries=6):
        """water.json written at once (a temp file of this writer: water.<pid>-<thread>.tmp, never one another writer
        shares, review-small4-20261210 low 6; then a replace, retried a few times: WinError 32 / 5 while a reader has it
        open); the last failure is raised (the walker logs water_error and keeps the memory) and the temp file goes."""
        self.water_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.water_path.with_name(f"{self.water_path.stem}.{os.getpid()}-{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        try:
            for i in range(tries):
                try:
                    os.replace(tmp, self.water_path)
                    return
                except PermissionError:
                    if i == tries - 1:
                        raise
                    time.sleep(0.05 * (i + 1))
        except BaseException:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise

    def load_outbox(self):
        """[] when there is no file; an unreadable one is kept as notify_outbox.bad-<time>.json and raises (the
        walker logs it, outbox_bad)."""
        try:
            text = self.outbox_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        try:
            d = json.loads(text)
            if not isinstance(d, list):
                raise ValueError("not a list")
            return d
        except ValueError as e:
            keep = self.outbox_path.with_name(f"notify_outbox.bad-{int(time.time())}.json")
            try:
                self.outbox_path.replace(keep)
            except OSError:
                pass
            raise ValueError(f"unreadable outbox ({e}), kept as {keep.name}") from None

    def save_outbox(self, entries):
        """Written to a temp file of this process (the outbox command and the service never share one), flushed to
        disk, then put in place. Raises on failure (the walker shows it: outbox_error)."""
        self.outbox_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.outbox_path.with_name(f"notify_outbox.{os.getpid()}.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(entries, ensure_ascii=False, indent=1))
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(self.outbox_path)

    def save_outbox_bad(self, entries):
        """Entries the walker set aside (wrong shape) are added to notify_outbox.bad.json, kept whole."""
        p = self.outbox_path.with_name("notify_outbox.bad.json")
        try:
            old = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = []
        self._write_json(p, (old if isinstance(old, list) else []) + [{"t": utc(), "entry": e} for e in entries])

    def check_terminal(self, handle):
        """True / False / None: orca_terminal_ok (at most 3 s: a start waits for it)."""
        return orca_terminal_ok(self.cfg, handle, limit=min(3.0, float(self.cfg.get("notify_timeout_s") or 10.0)))

    # --- reading -------------------------------------------------------------------------------------------------
    def _get(self, path, **q):
        url = self.api + path + ("?" + urllib.parse.urlencode(q) if q else "")
        with urllib.request.urlopen(url, timeout=HTTP_TIMEOUT_S) as r:
            return json.loads(r.read().decode("utf-8"))

    def view(self):
        """The walker's view (compose), or None. small-11 C (osc22 report 2.1): a record is fresh by the walker's own
        snapshot_max_age_s (5 s; also not more than snapshot.FUTURE_S in the future), not snapshot.is_stale's 3 s,
        which dropped it first and left the walker's setting with nothing to do (22:11: records 3.0-3.7 s old made
        most of the stale ticks). /api/party failing (a timeout, a refused or broken answer) reuses the last good
        answer with its age_s grown by the time since it came; compose's snapshot_max_age_s check on that age
        bounds the reuse. The record's age is checked again once /api/party has answered or failed
        (review-small11-20261210 low 1: a 1.5 s timeout before the reuse made a 4.9 s record 6.4 s old)."""
        rec = snapshot.read(self.snapshot_path)
        self._note_record(rec)
        if self._record_age(rec) is None:
            return None
        try:
            party = self._get("/api/party")
        except (OSError, ValueError, http.client.HTTPException):
            party = self._party_again()
            if party is None:
                return None
        else:
            if isinstance(party, dict) and party.get("ok") and isinstance(party.get("age_s"), (int, float)):
                self.party_last = (party, self.mono())
        if self._record_age(rec) is None:
            return None
        return compose(rec, party, self.cfg["snapshot_max_age_s"])

    def _record_age(self, rec):
        """small-11 C: the record's age now while the walker may act on it (at most snapshot_max_age_s, not more than
        snapshot.FUTURE_S in the future), else None."""
        age = snapshot.age_s(rec, self.clock()) if isinstance(rec, dict) else None
        if age is None or age > self.cfg["snapshot_max_age_s"] or age < -snapshot.FUTURE_S:
            return None
        return age

    def _party_again(self):
        """small-11 C: the last good /api/party answer, its age_s plus the seconds since it came; None without one."""
        last = self.party_last
        if last is None:
            return None
        party, t = last
        return dict(party, age_s=float(party["age_s"]) + max(0.0, self.mono() - t))

    def _note_record(self, rec):
        self.bo_rec, self.bo_read_t = record_stub(rec), self.mono()

    def record(self):
        """The raw snapshot record (loot+: its corpses, each member's corpse_view and bags, the mobs; compose is left
        as it is for the walker's view), None when there is none. Its freshness is the reader's: snapshot.is_stale."""
        rec = snapshot.read(self.snapshot_path)
        self._note_record(rec)
        return rec if isinstance(rec, dict) else None

    def shore_waits(self):
        """review-small4-20261210 medium 2: the members whose guard waits for the main to leave the water (small-4 B):
        the "shore_wait" its last decision record carries (data/decisions/<member>.json, decide/runner.py; the guard's
        own state, written every round), from a record at most SHORE_WAIT_FRESH_S old, not a dry run, the member alive
        -> {member: {"main", "since", "ashore", "at"}}. A record that cannot be read counts as none."""
        out, now = {}, self.clock()
        for n in self.members:
            rec = snapshot.read(self.decisions_dir / f"{n}.json")
            if not isinstance(rec, dict) or rec.get("dry_run") or rec.get("state") != "alive":
                continue
            ts, sw = rec.get("ts"), rec.get("shore_wait")
            if isinstance(ts, (int, float)) and 0.0 <= now - ts <= SHORE_WAIT_FRESH_S and isinstance(sw, dict):
                out[n] = dict(sw)
        return out

    def sheep(self):
        """G2 (Supervisor msg_b282b61c5973): the live guards' sheep marks now -> {"sheep": {mob id: until}, "problems":
        {marks file: why it could not be used}}: data/marks/<member>.json (marks_dir, the live directory only: a dry-run
        guard's data/marks-dry never holds a move) merged by the guards' own reader (decide/marks.py read_all, imported
        here as collector/mobtrace.py does: expired marks dropped, the latest until wins, a sheep the tank opened on
        left out). A file being replaced (busy) is a problem too (busy=True; review-sheep-only-20261211 low 2: else its
        sheep were read as none and loot+ spent the fight's automatic run). Raises when it cannot read at all
        (longmove/sheep.py SheepWatch judges it)."""
        from decide import marks as guard_marks   # the guards' reader; nothing else of decide is used here
        problems = {}
        got = guard_marks.read_all(now=self.clock(), base=self.marks_dir, problems=problems, busy=True)
        return {"sheep": dict(got.get("sheep") or {}), "problems": problems}

    def backoff(self):
        """The collector's backoff now (backoff_of the latest snapshot record, fresh by snapshot.is_stale or by the
        walker's snapshot_max_age_s as view takes it; the snapshot is read again when the last read, by view or here,
        is BACKOFF_READ_S old)."""
        if self.bo_read_t is None or self.mono() - self.bo_read_t >= BACKOFF_READ_S:
            self._note_record(snapshot.read(self.snapshot_path))
        return backoff_of(self.bo_rec, self.clock(), self.cfg.get("snapshot_max_age_s"))

    def pace_wait(self, member):
        """Seconds until a game call to this member may go out: pace_s after its last one while the collector backs
        off, else 0."""
        b = self.backoff()
        last = self.sent_t.get(member)
        if not b["on"] or last is None:
            return 0.0
        return max(0.0, min(b["pace_s"], last + b["pace_s"] - self.mono()))

    def _busy_waits(self):
        """The pauses before resending a call refused as busy: BUSY_WAITS_S, or one of pace_s while the collector
        backs off."""
        b = self.backoff()
        return (b["pace_s"],) if b["on"] else BUSY_WAITS_S

    def route_pace(self, member, tool):
        """Before each game call of route's Prober (make_route's PacedClient; review-mcp-keepalive-final-20261209
        item 2: its path_plan checks while planning went out at once and left no mark): paced as the walker's calls
        (while the collector backs off, pace_s after that member's last game call; it counts as the member's last
        one, so the walker's next call waits pace_s from it). The wait is outside the member's lock (review-lows1-
        20261209 item 1: a check waiting there held the halt of the main, call_now, up to pace_s, or one pace per
        check in line): under it only the check and the mark (_pace_unlocked). route's call runs on its own session.
        A member Live does not know: not paced."""
        if member not in self.locks:
            return
        self._pace_unlocked(member, tool, None, mark=True)

    def _pace_unlocked(self, member, tool, cancelled, mark=False):
        """Wait for the member's pace without its lock: under the lock read pace_wait; 0 -> (mark: sent_t now) done;
        else let go of it, pause that long (cancelled: a stop asked for meanwhile -> GameError, not sent) and look
        again (another call may have gone out meanwhile: call_now is never held by this)."""
        lock = self.locks[member]
        while True:
            with lock:
                w = self.pace_wait(member)
                if w <= 0:
                    if mark:
                        self.sent_t[member] = self.mono()
                    return
            if not self._pause(w, cancelled):
                raise GameError(f"{tool}: not sent: a stop was asked for while it waited for the collector's backoff")

    def flight_masters(self, member):
        r = self._get("/api/sightings", role="flightmaster", near=member, alive=1, limit=5)
        return [{"id": x.get("id"), "pos": x.get("pos"), "name": x.get("name"), "distance": x.get("distance")}
                for x in r.get("items") or []]

    # --- the game ------------------------------------------------------------------------------------------------
    def call(self, member, tool, **args):
        """One game call: an error answer raises GameError at once (a lost answer is sent again once, RETRY_TOOLS)."""
        return self._send(member, tool, args, False, None)

    def call_now(self, member, tool, **args):
        """call, never held by the collector's backoff pace (Supervisor msg_931eb11493bf: "停下主力（stop）不受 3 秒限制，
        立刻发"; msg_9760a9a6f6b4: "停止类命令都立刻发"; msg_52ca00475b5e: "leave_transport 要立刻发，和停止类命令一样"):
        the walker's stops, the halt of the main and the stop of a looter when the move ends, safety stops that must
        not wait up to pace_s while the member walks on (~20 yd), and a ride's leaves (a missed one rides back).
        A lost answer is sent again at once too (RETRY_TOOLS, a new session). It still counts as the member's last
        call for the next one's pace."""
        return self._send(member, tool, args, False, None, unpaced=True)

    def call_now_once(self, member, tool, limit_s=None, **args):
        """The service's exit (Supervisor msg_50a4f69a2f1f: loot+ stops the members it sent walking before the walker
        stops, each once, nothing sent again, about 1 s in all): call_now's send without its resend. Never paced;
        sent once: a lost answer drops the session and raises GameError(lost=True), never sent again; an error answer
        raises GameError. limit_s: the member's lock is waited that long at most (else Deferred "lock", nothing
        sent), no new session is opened (GameError: opening one can take its own timeout), and the session's timeout
        (collector.mcp.Client reads it at each request, per socket operation) is lowered to it for this call. Marks
        sent_t as call_now does."""
        if member not in self.members:
            raise GameError(f"unknown member {member}")
        lock = self.locks[member]
        if not (lock.acquire() if limit_s is None else lock.acquire(timeout=max(0.0, float(limit_s)))):
            raise Deferred(member, tool, "lock")
        try:
            c = self.clients.get(member)
            if c is None and limit_s is not None:
                raise GameError(f"{member} {tool}: not sent: no session open (the exit opens none)")
            self.sent_t[member] = self.mono()
            old = getattr(c, "timeout", None)
            low = limit_s is not None and isinstance(old, (int, float)) and not isinstance(old, bool)
            try:
                if c is None:
                    c = self.clients[member] = self.client_factory(self.members[member])
                if low:
                    c.timeout = max(0.05, min(float(old), float(limit_s)))
                try:
                    out = c.call(tool, **args)
                finally:
                    if low:
                        c.timeout = old
            except mcp.ToolError as e:
                raise GameError(str(e)) from None
            except (mcp.McpError, OSError, ValueError, http.client.HTTPException) as e:
                self.clients.pop(member, None)
                if c is not None:
                    mcp.discard(c)
                raise GameError(f"{member} {tool}: {str(e)[:160]}", lost=True) from None
            err = answer_error(tool, out)
            if err is not None:
                raise GameError(err)
            return out
        finally:
            lock.release()

    def call_patient(self, member, tool, on_busy=None, cancelled=None, **args):
        """call, but an answer the server refused as busy (BUSY_RE) is sent again after BUSY_WAITS_S (BUSY_TOOLS
        only; while the collector backs off once, after pace_s: _busy_waits). The walker uses it only where one
        failure would stop the whole move. on_busy(member=, tool=, retry=, wait_s=, error=) is asked before each
        pause: False -> no pause, the GameError now. cancelled() (a stop was asked for) ends a pause within
        PAUSE_SLICE_S, and the GameError comes at once."""
        return self._send(member, tool, args, tool in BUSY_TOOLS, on_busy, cancelled)

    def _pause(self, s, cancelled):
        """Sleep s seconds; with cancelled in slices, False as soon as it says so."""
        if cancelled is None:
            self.sleep(s)
            return True
        left = s
        while left > 1e-9:
            if cancelled():
                return False
            d = min(PAUSE_SLICE_S, left)
            self.sleep(d)
            left -= d
        return not cancelled()

    def _enter(self, member, tool, cancelled, unpaced):
        """Take the member's lock for one send, its pace done: the wait outside the lock (_pace_unlocked; review-lows1-
        followup-20261209 item 1: a lost answer's resend waited under it, the halt behind it); under the lock
        pace_wait again (another call may have gone out between: then let go and wait again). Marks sent_t (call_now:
        at once, never paced). -> the lock, held."""
        lock = self.locks[member]
        while True:
            if not unpaced:
                self._pace_unlocked(member, tool, cancelled)
            lock.acquire()
            try:
                due = unpaced or self.pace_wait(member) <= 0
            except BaseException:
                lock.release()      # review-lootplus-host-20261209 item 2: a pace_wait that raises never keeps the lock
                raise
            if due:
                self.sent_t[member] = self.mono()
                return lock
            lock.release()

    def _send(self, member, tool, args, patient, on_busy, cancelled=None, unpaced=False):
        """One call (call / call_now / call_patient). Every send, a lost answer's resend and a busy one's included,
        takes the lock through _enter (its pace waited outside); a busy refusal's pause is outside the lock too. The
        session is only used under the lock."""
        if member not in self.members:
            raise GameError(f"unknown member {member}")
        attempt = busy = 0
        while True:
            lock = self._enter(member, tool, cancelled, unpaced)
            try:
                c = self.clients.get(member)
                try:
                    if c is None:
                        c = self.clients[member] = self.client_factory(self.members[member])
                    out = c.call(tool, **args)
                except mcp.ToolError as e:
                    err = str(e)
                except (mcp.McpError, OSError, ValueError, http.client.HTTPException) as e:
                    self.clients.pop(member, None)
                    if c is not None:
                        mcp.discard(c)
                    attempt += 1
                    # a fly whose answer was lost may have started the flight: never sent twice
                    if attempt == 2 or tool not in RETRY_TOOLS:
                        raise GameError(f"{member} {tool}: {str(e)[:160]}", lost=True) from None
                    continue                    # the resend: its pace again outside the lock (_enter)
                else:
                    err = answer_error(tool, out)
                    if err is None:
                        return out
            finally:
                lock.release()
            waits = self._busy_waits() if patient and BUSY_RE.search(err) else ()
            if busy < len(waits) and not (cancelled is not None and cancelled()) and (
                    on_busy is None or on_busy(member=member, tool=tool, retry=busy + 1, wait_s=waits[busy],
                                               error=err[:200]) is not False) and self._pause(waits[busy], cancelled):
                busy += 1
                continue
            raise GameError(err)

    def call_once(self, member, tool, **args):
        """loot+'s calls (docs/design-loot-plus-20261209.md 2.2, review-lootplus-design-followup-20261209 item 1):
        never a wait, never a second send. The member's lock without waiting (held by another call: Deferred "lock")
        and, under it, pace_wait 0 (else Deferred "pace" with wait_s): nothing sent, sent_t untouched. Then sent_t is
        marked (the next call is paced from it) and the call goes out once: a lost answer drops the session and
        raises GameError(lost=True), never sent again (the caller judges afresh on the next record); a busy or error
        answer raises GameError."""
        if member not in self.members:
            raise GameError(f"unknown member {member}")
        lock = self.locks[member]
        if not lock.acquire(blocking=False):
            raise Deferred(member, tool, "lock")
        try:
            w = self.pace_wait(member)
            if w > 0:
                raise Deferred(member, tool, "pace", w)
            self.sent_t[member] = self.mono()
            c = self.clients.get(member)
            try:
                if c is None:
                    c = self.clients[member] = self.client_factory(self.members[member])
                out = c.call(tool, **args)
            except mcp.ToolError as e:
                raise GameError(str(e)) from None
            except (mcp.McpError, OSError, ValueError, http.client.HTTPException) as e:
                self.clients.pop(member, None)
                if c is not None:
                    mcp.discard(c)
                raise GameError(f"{member} {tool}: {str(e)[:160]}", lost=True) from None
            err = answer_error(tool, out)
            if err is not None:
                raise GameError(err)
            return out
        finally:
            lock.release()

    def plan(self, req):
        """route's plan. req["walk_yd_s"] (the walker's walk_cost): route's run speed for this plan only, so its walks
        cost what they really take and flights win where they save time; route's own speed is back afterwards."""
        with self.route_lock:
            if self.route is None:
                self.route = make_route(pace=self.route_pace)
        req = dict(req)
        avoid = req.pop("avoid", None)
        walk = req.pop("walk_yd_s", None)
        disc, allow, depart = req.pop("discovered", None), req.pop("allow", None), req.pop("depart_yd", None)
        note = None
        if disc is not None:
            try:
                req["known"], note = known_only(self.route.data["flight_nodes"], self.route.cfg["faction"], disc,
                                                allow, avoid, self._start_of(req), depart)
            except ValueError as e:
                return {"ok": False, "error": str(e)}
        elif avoid:
            try:
                req["known"], names = known_without(self.route.data["flight_nodes"], self.route.cfg["faction"], avoid)
            except ValueError as e:
                return {"ok": False, "error": str(e)}
            note = "按避开这些飞行点规划（其余的当作五个人都开过）：" + "、".join(names)
        speeds = self.route.cfg["speeds"]
        with self.route_lock:              # one plan at a time: the speed belongs to this request
            own = speeds["run_yd_s"]
            if isinstance(walk, (int, float)) and not isinstance(walk, bool) and 0.5 <= walk <= own:
                speeds["run_yd_s"] = float(walk)
            try:
                out = self.route.route(req)
            finally:
                speeds["run_yd_s"] = own
        if note and isinstance(out, dict):
            out.setdefault("warnings", []).insert(0, note)
        return out

    def _start_of(self, req):
        """(map, [x, y, z]) of the plan's start: 'char:<name>' from the view, '<map>:x,y,z', 'node:<name>'; else None."""
        s = str(req.get("from") or "").strip()
        try:
            if s.lower().startswith("char:") or s.startswith("@"):
                name = s[1:] if s.startswith("@") else s[5:]
                m = (((self.view() or {}).get("members") or {}).get(name.strip()) or {})
                p = m.get("pos")
                if isinstance(p, dict):
                    p = [p.get("x"), p.get("y"), p.get("z")]
                return (m.get("map"), [float(v) for v in p]) if p and m.get("map") is not None else None
            if s.lower().startswith("node:"):
                hit = resolve_nodes(self.route.data["flight_nodes"], [s[5:]], "from")[0][0]
                n = next(n for n in self.route.data["flight_nodes"] if n["id"] == hit)
                return n["map_id"], [n["x"], n["y"], n["z"]]
            from longmove.engine import point_of
            return point_of(s)
        except (ValueError, TypeError, StopIteration):
            return None

    def node_ids(self, items):
        """ids or name fragments -> ids (teach); an unknown name raises ValueError."""
        with self.route_lock:
            if self.route is None:
                self.route = make_route(pace=self.route_pace)
        return [i for i, _ in resolve_nodes(self.route.data["flight_nodes"], items, "nodes")]

    def log(self, e):
        logfile.append(self.log_path, json.dumps({"t": utc(), **{k: v for k, v in e.items() if k != "t"}},
                                                 ensure_ascii=False))

    def notify(self, to, subject, body, reply_to=None):
        """One Orca message (orca_notify)."""
        return orca_notify(self.cfg, to, subject, body, reply_to=reply_to)

    def close(self):
        for c in list(self.clients.values()):
            mcp.discard(c)
        self.clients.clear()
