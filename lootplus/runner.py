"""loot+'s runner (docs/design-loot-plus-20261209.md 2.2, 3.1-3.7, 5.1-5.5, 7.1-7.4): Looter, run inside the long
move's service (longmove/__main__.py: walker.tick() then looter.tick(), each in its own try / except, under the same
lock). It shares the long move's Live: one set of MCP sessions, one pace per member, one backoff.

  tick(now)              one tick: re-read lootplus/config.json when it changed; off (or auto off): nothing else at
                         all; else read the record / module 2 / the guards' action logs / trade files (local files, no
                         game call), judge the stops (3.3: A first), the yield signs (3.4), and run a run's tick or
                         start an automatic one (3.2). Never waits inside a call: every call is Live.call_once (no
                         second send, no wait: Deferred -> a later tick), pace_wait(m) > 0 -> a later tick, the tick's
                         budget (tick_budget_s 1.5 s) is looked at before each call (the escort's pair goes
                         together). Never raises: an error is logged and counted;
                         three in a row and loot+ turns itself off (in memory; a restart or a change of the "mode"
                         key brings it back, 3.5).
  start_run(reason, **k) -> {"accepted", "why", "run"}: "api" (POST /api/loot/run, 3.1 item 1) or "longmove" (the
                         walker's loot step, 3.1 item 2); refusals: off, auto_off, held, yielding, backoff, fighting,
                         retreat, travel, longmove, sheep, main, running, stale.
  a live sheep           (G2, Supervisor msg_b282b61c5973; the user's rule via msg_15b81ba90095 "当还有被变羊后的怪没有击杀
                         的时候，不能向下一个目标移动，要把变羊后的怪物也击杀"): while the live guards' marks show a sheep
                         (Live.sheep: data/marks merged by decide/marks.py read_all, never data/marks-dry, expired ones
                         dropped, one the tank opened on left out; judged by longmove/sheep.py SheepWatch) no run starts
                         (refusal "sheep", no automatic run: it starts once none is left) and a running one ends A (how
                         "sheep", no call). A read that fails: the last good read's sheep still running count; none
                         known, READ_TRIES reads at most, then as if none were left (sheep_read lines failed / gave_up).
  run_done(run)          None while that run goes on, else {"how", "summary", "looted": [corpse ids]} (how: done /
                         nodata / timeout / stop / off / error / ...).
  stop(why, halt=False)  end the run: A (no call at all) or, halt, B: the members loot+ sent walking (not the main) are
                         stopped where they stand with Live.call_now (3.3); why "exit": each once with
                         Live.call_now_once, EXIT_HALT_S in all (Supervisor msg_50a4f69a2f1f); "stop_all" /
                         "kill_all" so too, the service going on (msg_b3ad6ef05219).
  hold(by, s, why) / release(by)   Y1 (3.4); state()   GET /api/loot (7.3).

Calls: move_to, loot, loot_assign; the reads that go with them: item_info (a new item), equipment (master loot,
older than 10 minutes). Never events, never look. A dry run (mode or parts.loot dryrun) plans and logs what it would
do and calls nothing. Until the iron rule changes (config.IRREVERSIBLE_CAP) the hand-out of a rare+ bind-on-pickup
item never goes above dryrun.

loot+ never destroys an item, in any mode (the user's decision, Supervisor msg_6391c15f140f; ontology rule
wow:team:owen-five:rule:loot-never-destroy:v1): no clearing exists. Every send of loot+ goes through NeverDestroy,
which refuses FORBIDDEN_TOOLS before anything reaches the game and opens nothing else of Live by name (fail closed,
review-lootplus-1b-neverdestroy-20261210 low 1; review-lootplus-1b-postapproval2-20261210 low 4: by name only, loot+'s
code never reaches the wrapped Live another way). A member short of room is skipped and his loot goes to one with room
(_room, _bags_full, _give_left: a quest item left to one who needs it first); when nobody in the party has room, one
need_vendor line and the state's hint "需要卖店" (_vendor, 5.3), taken back when loot+ goes off (_vendor_off).

Not done here (switches stay off): set_loot_method (3.8) and roll answers (5.6); a method warning is logged."""
import json
import os
import re
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from collector import logfile
from collector import party_items as pitems
from longmove.live import Deferred, GameError
from longmove.sheep import SheepWatch
from lootplus import bags, config, gear, plan
from lootplus import items as items_mod
from lootplus.items import info_of, item_id

ROOT = Path(__file__).resolve().parents[1]
MEMBERS = plan.MEMBERS
STILL, FOLLOWERS = plan.STILL, plan.FOLLOWERS
TANK = gear.TANK
FRESH_S = 3.0            # 3.2 item 2: a record this old at most for a start
STALE_S = 5.0            # 3.3: a record older than this ends a run (A)
UNREAD_S = 3.0           # 3.3: a member loot+ moves unreadable this long: his queue stops
RETREAT_CALM_S = 5.0     # 3.2 item 4: this long after a big retreat ended
MOVED_S = 5.0            # 3.4: "loot+ / longmove sent him no call in the last 5 s"
# the long move's settle (wow commander 2026-12-13 msg_87e9e23450c0, patrol #1: 16 Y3 yields since 05:00, most the
# moment a long move ended, its followers still catching up with the main on the server follow it had sent them more
# than MOVED_S before): for SETTLE_S after a long move stops moving, a member it sent a call within the move's last
# MOVED_S + SETTLE_S is moved by it, not by someone else (_since)
SETTLE_S = 8.0
GUARD_S = 5.0            # 3.4: the guards' actions of the last 5 s
Y2_STILL_S = 8.0         # 3.4 Y2: the yield ends once the main stood this long
Y3_WINDOW_S, Y3_YD = 3.0, 3.0      # 3.4 Y3 (a): 3 yd in 3 s
FOLLOW_GAP_YD = 8.0      # 3.4 Y3 (a) for Owenheal / Owenfrost: at least this far from a standing main
MAIN_MOVED_YD = 1.0      # 3.4 Y2 (a) / Y3 (a): the main moved this much between two records
# small-10 (Supervisor msg_c784e1577409 / msg_05e9d91e37fd), 3.4 Y3, each behind its switch (default off: as before):
Y3_STILL_S = 3.0         # y3_end_still: Y3 ends once its member stood this long (his records < MAIN_MOVED_YD apart)
#                          from the yield's start on (review-small10-20261211 medium 1), readable records covering it:
Y3_GAP_S = 2.5           # ... two of them this far apart at most (one record not seen, 2 s, still counts; low 3)
REGROUP_S = 10.0         # y3_regroup: this long after the calm (calm_t, after a fight) a move is judged as regrouping:
REGROUP_YD = 10.0        # ... no Y3 (a) sign when it ends this close to the main (and not at a corpse loot+ plans)
AUTO_RETRY_MAX = 2       # small-10 c (Supervisor msg_0cf42666e8ec, auto_retry_after_yield): retries a fight at most
AUTO_WHYS = ("auto", "auto_retry")   # the automatic runs (3.1 item 3); only they get a retry
FOLLOW_MAX_YD = 10.0     # 3.7 item 6: the one walked with is this far from the main at most to start
DONE_KEEP_S = 900.0      # 3.2: looted / given-up corpses are not looted again for 15 minutes
EQUIP_MAX_AGE_S = 600.0  # 4 / 5.5: a candidate's equipment older than this is read again
ESCORT_WATCH_S = 15.0    # escort_hit: how long the delay to module 2's release is watched for
SIGHTING_MAX_AGE_S = 10.0   # 3.6's fall-back: a sightings cache entry seen this long ago at most (review item 11)
EXIT_HALT_S = 1.0        # the exit's B stop: one send a member, nothing sent again, this long in all (msg_50a4f69a2f1f)
# stop(why) as at the exit: "exit" the service exits; "stop_all" / "kill_all" the console's 一键停止全部 / 结束全部 while
# the service goes on (Supervisor msg_b3ad6ef05219): the same B stop, the stop line's how says which
EXIT_HOWS = ("exit", "stop_all", "kill_all")
# Supervisor msg_37f4bd51eda8:
LONGMOVE_LOOT_S = 10.0   # item 2: a corpse the long move's walker looted this recently is left out of loot+'s plan
# item 1: a loot answer that says the corpse has nothing (left) for him: the game's loot tool answers a plain reply
# with note "nothing to loot" (logs/longmove.jsonl 2026-12-07 / 12-09; the orca report on the Cursed corpses: all
# five got it); "already looted" / "been looted" count the same, as the reply's note or as an error's text. It ends
# the corpse for him only (review-lootplus-1b-postapproval item 1: a quest item shows only to those on the quest)
NOTHING_RE = re.compile(r"nothing to loot|already looted|been looted", re.I)
GUARD_MOVES = ("move", "move_to", "follow")
# Supervisor msg_6391c15f140f (rule wow:team:owen-five:rule:loot-never-destroy:v1): loot+ never destroys an item; a
# send of one of these is refused by NeverDestroy, in every mode
FORBIDDEN_TOOLS = frozenset({"destroy_item"})
RESULTS_KEPT = 30
MANUAL_KEPT = 20
UTC = timezone.utc


def utc(ts):
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-4] + "Z"


def parse_utc(s):
    try:
        return datetime.strptime(str(s).rstrip("Z"), "%Y-%m-%dT%H:%M:%S.%f").replace(tzinfo=UTC).timestamp()
    except ValueError:
        try:
            return datetime.strptime(str(s).rstrip("Z"), "%Y-%m-%dT%H:%M:%S").replace(tzinfo=UTC).timestamp()
        except ValueError:
            return None


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def pos_of(m):
    return plan.pt((m or {}).get("pos"))


def fight_of(rec, view):
    """3.2 item 3 / 3.3 A: a member in combat, attacked or with attackers, or a mob whose target is a member."""
    ms = list(((rec or {}).get("members") or {}).values()) + list(((view or {}).get("members") or {}).values())
    hit = any(isinstance(m, dict) and (m.get("combat") or m.get("attacked") or m.get("attackers")) for m in ms)
    return hit or any(isinstance(x, dict) and x.get("attacking") in MEMBERS for x in (rec or {}).get("mobs") or [])


def loot_reply(ans):
    """A loot answer -> {"gold", "items": [{id, name, count, suffix?}], "remaining": [{id, name, count, reason}],
    "master_loot": [...], "rolling": [...], "note"}; a bare text answer is its note."""
    a = ans.get("result") if isinstance(ans, dict) and isinstance(ans.get("result"), dict) else ans
    if isinstance(a, str):
        a = {"note": a[:160]}             # Supervisor msg_37f4bd51eda8: e.g. a bare "nothing to loot"
    a = a if isinstance(a, dict) else {}

    def lst(k):
        return [x for x in a.get(k) or [] if isinstance(x, dict)]
    gold = _num(a.get("gold")) or _num(a.get("copper")) or 0
    return {"gold": int(gold), "items": [dict(x, id=item_id(x.get("id"))) for x in lst("items")],
            "remaining": [dict(x, id=item_id(x.get("id"))) for x in lst("remaining")],
            "master_loot": lst("master_loot"), "rolling": lst("rolling"), "note": a.get("note")}


def forbidden_tool(tool):
    """A tool name NeverDestroy refuses: one of FORBIDDEN_TOOLS, in any case, with blanks around it or a server's
    prefix before it ("wow_x::...", "mcp__wow__..."); not a string at all (what it sends cannot be told) counts too."""
    if not isinstance(tool, str):
        return True
    t = tool.strip().lower()
    return any(t.endswith(f) for f in FORBIDDEN_TOOLS)


class NeverDestroy:
    """The layer every send of loot+ goes through (Looter.live). Fail closed (review-lootplus-1b-neverdestroy-20261210
    low 1): only what loot+ uses of Live is open. SENDS (call_once, call_now, call_now_once) look at their tool first,
    passed by position or as tool=: forbidden_tool -> a GameError (refused) before anything is sent, on_refuse(member,
    tool) told first. READS pass through (none sends a game call; sheep: the guards' marks files, G2); _get only for
    READ_PATHS (the collector's sightings,
    a local HTTP read). Every other name (Live.call, call_patient, _send, clients, client_factory, members, plan,
    notify, flight_masters ...) raises AttributeError: nothing reaches them through here by name. By name only
    (review-lootplus-1b-postapproval2-20261210 low 4): Python's introspection still reaches the wrapped Live (a read
    is Live's bound method, so record.__self__ is it; the mangled _NeverDestroy__live; Looter.walker is the long
    move's Walker, whose deps is the raw Live). loot+'s code never goes that way (of the walker it reads phase and
    recent_loots only); the source scan (tests: NeverDestroy.test_no_source_sends_it) guards the tool's name."""

    SENDS = ("call_once", "call_now", "call_now_once")
    READS = ("record", "view", "pace_wait", "mono", "sent_t", "sheep")
    READ_PATHS = ("/api/sightings",)

    def __init__(self, live, on_refuse=None):
        self.__live = live                    # the wrapped Live: not handed out by name (__getattr__ below; low 4)
        self.__on_refuse = on_refuse

    def __getattr__(self, name):
        if name in self.SENDS:
            return self.__send(getattr(self.__live, name))
        if name in self.READS:
            return getattr(self.__live, name)
        if name == "_get":
            return self.__get
        raise AttributeError(f"NeverDestroy: {name!r} is closed to loot+ (open: {', '.join(self.SENDS + self.READS)}, "
                             f"_get {', '.join(self.READ_PATHS)}; {config.NEVER_DESTROY_RULE})")

    def __send(self, attr):
        def send(*a, **k):
            tool = k["tool"] if "tool" in k else a[1] if len(a) > 1 else None
            if forbidden_tool(tool):
                m = k.get("member", a[0] if a else None)
                if self.__on_refuse is not None:
                    try:
                        self.__on_refuse(m, tool if isinstance(tool, str) else repr(tool))
                    except Exception:  # noqa: BLE001  the refusal stands whatever the log does
                        pass
                e = GameError(f"{tool}: refused, loot+ never destroys an item ({config.NEVER_DESTROY_RULE})")
                e.refused = True
                raise e
            return attr(*a, **k)
        return send

    def __get(self, path, **q):
        if path not in self.READ_PATHS:
            raise AttributeError(f"NeverDestroy: _get {path!r} is closed to loot+ (open: {', '.join(self.READ_PATHS)})")
        return self.__live._get(path, **q)


class Looter:
    def __init__(self, live, walker=None, cfg_path=None, root=None, clock=None, mono=None, items=None, profiles=None,
                 drops=None):
        self.live, self.walker = NeverDestroy(live, self._refused), walker
        self.root = Path(root) if root else ROOT
        self.cfg_path = Path(cfg_path) if cfg_path else config.CONFIG
        self.clock = clock or time.time
        self.mono = mono or time.monotonic
        self.log_path = self.root / "logs" / "lootplus.jsonl"
        self.data = self.root / "data" / "lootplus"
        self.request_path = self.data / "corpse_request.json"
        self.items_path, self.drops_path = self.data / "items.json", self.data / "drops.json"
        self.cfg, bad = config.load(self.cfg_path)
        self.cfg_key = self._cfg_key()
        self.mode_seen = self.cfg["mode"]
        self.auto_off = None          # {"t", "error"} once three ticks in a row failed (3.5)
        self.errors = 0
        self.err_runs = []            # [{"run", "halted"}] the runs those failing ticks ended (the auto_off line)
        self.items = dict(items) if items is not None else None      # loaded at the first tick that is not off
        self.profiles = profiles
        self.drops = dict(drops) if drops is not None else self._read_json(self.drops_path, {})
        now = self.clock()
        self.t_start = now
        self.run = None
        self.n = 0
        self.results = {}             # run n -> {"how", "summary"}
        self.summaries, self.manuals = [], []
        self.last_refuse = None
        self.hold_ = None             # Y1 {"by", "until", "why"}
        self.yield_ = None            # Y2 / Y3 {"kind", "who", "until", "since", "since_ts" (record ts), "still_t"}
        self.y4_hit = None            # Y4 seen in this record: (who, why), ends the run (A)
        self.hand_until = None        # Y4: no automatic run before this
        self.done_ids = {}            # corpse id -> when it was looted / given up
        self.can_seen = {}            # (corpse id, member) -> record ts he first saw its can with his corpse_view
        self.loot_t = {}              # corpse id -> when loot+ last had someone loot it
        self.hist = {n: [] for n in MEMBERS}   # [(record ts, pos)] of the last ~6 s
        self.unread_t = {}            # member -> since when his record entry is unreadable
        self.unread_ts = {}           # member -> the ts of the last record he was unreadable in (y3_end_still)
        self.guard = {n: [] for n in MEMBERS}  # [(t, do)] of the guards' actions, the last GUARD_S
        self.walker_was = None        # the walker's phase at the last tick (_note_walker)
        self.walk_end_m = None        # mono time the long move last stopped moving (SETTLE_S)
        self.guard_pos = {}           # member -> (path, offset): where the action log was read up to
        self.party = {}               # data/party_items.json
        self.party_key = None
        self.trades = {}
        self.last_ts = None           # the last record handled
        self.last_view = None         # the last tick's view (the exit's B stop)
        self.calm_t = None            # out of the fight since (record ts)
        self.fight_seq = self.auto_seq = 0
        self.retry = None             # small-10 c: {"run", "kind", "n", "corpses", "end_t"}: this fight's automatic run
        #                               stopped for Y2 / Y3, the retry it may get (_retry_after, _retry_due)
        self.fighting = True
        self.retreat_on, self.retreat_end_t = False, now   # 3.2 item 4: the service start counts as a retreat
        self.gained = {n: set() for n in MEMBERS}          # 5.3: new item ids loot+ made him take since his bag read
        self.bag_read_t = {}
        self.vendor = None            # 5.3: {"since", "t", "need", "free", "text"} while nobody has room (需要卖店)
        self.info_q, self.info_failed = [], set()
        self.escort_watch = None      # {"t", "run"}: someone was hit during an escort step: the delay is watched
        self.sheep_watch = SheepWatch()   # G2: the live sheep marks (Live.sheep), a read failure's bounded wait
        self.tick_m0 = self.mono()
        self.acted = set()
        self.calls_tick = 0
        self.day = self._day(now)
        self.day_calls = {}
        self.hour_t = now
        self.stats = self._new_stats()
        if self.cfg["mode"] != "off":
            self._start_logs()
        self._log("config", **self._config_line(bad))

    # ------------------------------------------------------------------------------------------- files and logs
    @staticmethod
    def _read_json(path, default):
        try:
            d = json.loads(Path(path).read_text(encoding="utf-8"))
            return d if isinstance(d, type(default)) else default
        except (OSError, ValueError):
            return default

    @staticmethod
    def _write_json(path, d):
        """temp file + rename (one writer: loot+)."""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)
            return True
        except OSError:
            return False

    def _load_items(self):
        """data/lootplus/items.json; the first time: imported once from the orca cache and written."""
        raw = self._read_json(self.items_path, {})
        out = {i: v for i, v in ((item_id(k), v) for k, v in raw.items()) if i is not None and isinstance(v, dict)}
        if not out:
            out = items_mod.load_orca(self.cfg["orca_item_cache"])
            if out:
                self._write_json(self.items_path, {str(k): v for k, v in out.items()})
        return out

    def _refused(self, m, tool):
        """NeverDestroy refused a send (never happens unless a bug asks for it): an error line, counted in stats."""
        self.stats["refused"] = self.stats.get("refused", 0) + 1
        self._log("error", error=f"{tool} 被拒绝：loot 永远不销毁物品（{config.NEVER_DESTROY_RULE}）", who=m,
                  refused=tool)

    def _log(self, what, **kw):
        line = {"t": utc(self.clock()), "loot": what, **{k: v for k, v in kw.items() if v is not None}}
        try:
            logfile.append(self.log_path, json.dumps(line, ensure_ascii=False, default=str))
        except OSError:
            pass
        return line

    def _cfg_key(self):
        stamps = []
        for path in config.source_paths(self.cfg_path):
            try:
                st = path.stat()
                stamps.append((st.st_mtime_ns, st.st_size))
            except OSError:
                stamps.append(None)
        return tuple(stamps)

    def levels(self):
        """Each part's level now (3.5): the file's, with the iron rule's cap; all off once loot+ turned itself off."""
        out = {}
        for p in config.PARTS:
            lv, why = config.effective(self.cfg, p)
            if self.auto_off:
                lv, why = "off", "auto_off"
            out[p] = {"level": lv, **({"capped": why} if why and why != "auto_off" else {})}
        gear_bop = config.effective(self.cfg, "gear", irreversible=True)
        out["gear_bop_rare"] = {"level": "off" if self.auto_off else gear_bop[0],
                                **({"capped": gear_bop[1]} if gear_bop[1] else {})}
        return out

    def level(self, part="loot"):
        return self.levels()[part]["level"]

    def _config_line(self, bad=()):
        c = self.cfg
        return {"mode": c["mode"], "auto": c["auto"], "longmove_delegate": c["longmove_delegate"],
                "parts": dict(c["parts"]), "levels": self.levels(), "auto_off": bool(self.auto_off) or None,
                "problems": list(bad) or None,
                "y3_end_still": c["y3_end_still"], "y3_regroup": c["y3_regroup"],      # small-10 (3.4 Y3)
                "auto_retry_after_yield": c["auto_retry_after_yield"],                 # small-10 c (3.2 / 3.4)
                "limits": {k: c[k] for k in ("calm_s", "loot_yd", "enemy_yd", "line_yd", "reach_yd", "corpse_s",
                                             "run_max_s", "escort_yd", "escort_step_yd", "tick_budget_s",
                                             "yield_s")}}

    def _reload(self):
        key = self._cfg_key()
        if key == self.cfg_key:
            return
        self.cfg_key = key
        old = self.cfg
        cfg, bad = config.read(self.cfg_path)
        if cfg is None:
            # 3.5 (review-lootplus-code-20261209 item 4): a file that cannot be read (half written, a typo) keeps the
            # last good values: no mode change, auto off stays, a run goes on; one config line says why
            self._log("config", **self._config_line(bad), kept=True)
            return
        self.cfg = cfg
        if self.cfg["mode"] != self.mode_seen:       # 3.5: only a change of "mode" itself brings auto off back
            self.mode_seen = self.cfg["mode"]
            if self.auto_off:
                self.auto_off = None
                self.errors = 0
        if old["mode"] == "off" and self.cfg["mode"] != "off":
            self._start_logs()
        self._log("config", **self._config_line(bad))

    def _start_logs(self):
        """The guards' action logs are read from their end on (3.4: the service start)."""
        for n in MEMBERS:
            p = self.root / "logs" / f"decide_{n}.jsonl"
            try:
                self.guard_pos[n] = (str(p), p.stat().st_size)
            except OSError:
                self.guard_pos[n] = (str(p), 0)

    # ------------------------------------------------------------------------------------------- local inputs
    def _read_guards(self, now):
        """3.4: each guard's logs/decide_<m>.jsonl from the last byte read, whole new lines only (a half line waits);
        a file shorter than the last position (archived) is read from its start. Lines with an action count."""
        for n in MEMBERS:
            p = self.root / "logs" / f"decide_{n}.jsonl"
            _, off = self.guard_pos.get(n, (str(p), 0))
            try:
                size = p.stat().st_size
                if size < off:
                    off = 0
                if size > off:
                    with p.open("rb") as f:
                        f.seek(off)
                        data = f.read(size - off)
                    cut = data.rfind(b"\n")
                    if cut >= 0:
                        for raw in data[:cut + 1].splitlines():
                            try:
                                d = json.loads(raw.decode("utf-8"))
                            except (ValueError, UnicodeDecodeError):
                                continue
                            a = d.get("action") if isinstance(d, dict) else None
                            if isinstance(a, dict) and a.get("do"):
                                t = parse_utc(d.get("t"))
                                self.guard[n].append((t if t is not None else now, str(a["do"])))
                        off += cut + 1
            except OSError:
                pass
            self.guard_pos[n] = (str(p), off)
            self.guard[n] = [(t, do) for t, do in self.guard[n] if now - t <= GUARD_S]

    def guard_moved(self, n, now):
        """His guard sent a move / follow in the last GUARD_S."""
        return any(do in GUARD_MOVES and now - t <= GUARD_S for t, do in self.guard.get(n, ()))

    def _read_party(self):
        p = self.root / "data" / "party_items.json"
        try:
            st = p.stat()
            key = (st.st_mtime_ns, st.st_size)
        except OSError:
            self.party, self.party_key = {}, None
            return
        if key != self.party_key:
            d = self._read_json(p, {})
            if d:
                self.party, self.party_key = d, key

    def _read_trades(self):
        out = {}
        for n in MEMBERS:
            d = self._read_json(self.root / "data" / "trade" / f"{n}.json", {})
            if d:
                out[n] = d
        self.trades = out

    def _write_request(self, until, why, n):
        """3.6: data/lootplus/corpse_request.json, written by loot+ alone (temp file + rename)."""
        self._write_json(self.request_path, {"until": round(until, 3), "why": str(why)[:200], "run": n})

    # ------------------------------------------------------------------------------------------- calls
    def _budget_ok(self):
        return self.mono() - self.tick_m0 < self.cfg["tick_budget_s"]

    def _held(self, m):
        try:
            return self.live.pace_wait(m) > 0
        except Exception:  # noqa: BLE001
            return False

    def _count(self, m, tool):
        self.calls_tick += 1
        st = self.stats
        st["calls"][tool] = st["calls"].get(tool, 0) + 1
        st["by_member"][m] = st["by_member"].get(m, 0) + 1
        self.day_calls[tool] = self.day_calls.get(tool, 0) + 1

    def _call(self, m, tool, budget=True, **args):
        """One call that never waits (2.2): the tick's budget (budget False: the second of a pair), pace_wait, then
        Live.call_once. -> ("ok", reply) / ("over" | "held" | "deferred", None) / ("lost" | "error", text)."""
        if budget and not self._budget_ok():
            self.stats["over_budget"] += 1
            return "over", None
        if self._held(m):
            self.stats["held"] += 1
            return "held", None
        try:
            self._count(m, tool)
            return "ok", self.live.call_once(m, tool, **args)
        except Deferred:
            self.calls_tick -= 1
            self.stats["calls"][tool] -= 1
            self.stats["by_member"][m] -= 1
            self.day_calls[tool] -= 1
            self.stats["deferred"] += 1
            return "deferred", None
        except GameError as e:
            if getattr(e, "refused", False):             # NeverDestroy: nothing was sent, no call to count
                self.calls_tick -= 1
                self.stats["calls"][tool] -= 1
                self.stats["by_member"][m] -= 1
                self.day_calls[tool] -= 1
                return "error", str(e)[:200]
            if getattr(e, "lost", False):
                self.stats["lost"] += 1
                return "lost", str(e)[:200]
            return "error", str(e)[:200]

    def _halt(self, m, view, limit=None):
        """3.3 B: stop him where he stands (call_now, not paced, no budget); his position from Live.view(). limit (the
        service's exit, Supervisor msg_50a4f69a2f1f): Live.call_now_once instead, sent once (a lost answer is not sent
        again), the member's lock and the session's timeout limit s at most."""
        p = pos_of(((view or {}).get("members") or {}).get(m))
        if p is None or p[2] is None:
            return False
        args = {"x": round(p[0], 2), "y": round(p[1], 2), "z": round(p[2], 2)}
        try:
            self._count(m, "move_to")
            if limit is None:
                self.live.call_now(m, "move_to", **args)
            else:
                self.live.call_now_once(m, "move_to", limit_s=limit, **args)
            return True
        except Exception:  # noqa: BLE001  best effort
            return False

    # ------------------------------------------------------------------------------------------- the tick
    def tick(self, now=None):
        """One tick; never raises (3.5)."""
        now = self.clock() if now is None else now
        self.tick_m0, self.acted, self.calls_tick = self.mono(), set(), 0
        try:
            self._reload()
            if self.cfg["mode"] == "off" or self.auto_off:
                self.retry = None      # small-10 c: no retry from before an off (its yield's end not watched meanwhile)
                if self.run is not None:
                    self._end("off", "开关关了" if not self.auto_off else "自动变 off", halt=True)
                self._flush_summary()
                self._vendor_off("auto_off" if self.auto_off else "off")
                return
            self._tick(now)
            self.errors, self.err_runs = 0, []
        except Exception as e:  # noqa: BLE001  one bad tick stops this run, never the service
            self.errors += 1
            self._log("error", error=f"{type(e).__name__}: {str(e)[:200]}", trace=traceback.format_exc()[-1500:],
                      count=self.errors)
            if self.run is not None:
                ended = {"run": self.run["n"], "halted": []}
                try:
                    ended = self._end("error", f"出错：{type(e).__name__}", halt=True) or ended   # B: loot+'s walkers
                except Exception:  # noqa: BLE001
                    self.run = None
                self.err_runs.append(ended)
            if self.errors >= 3 and not self.auto_off:
                self.auto_off = {"t": now, "error": f"{type(e).__name__}: {str(e)[:200]}"}
                self._log("auto_off", error=self.auto_off["error"], count=self.errors,
                          runs=[x["run"] for x in self.err_runs] or None,          # 7.1: the runs it ended, whom
                          halted=sorted({n for x in self.err_runs for n in x["halted"]}) or None)
                self._vendor_off("auto_off")
        finally:
            self._hourly(now)

    def _ensure(self):
        """The item cache (data/lootplus/items.json, the orca import once) and the stat weights, read once loot+ is not
        off (off: nothing but the start's config line, 3.5)."""
        if self.items is None:
            self.items = self._load_items()
        if self.profiles is None:
            self.profiles = gear.load_profiles(self.cfg["stat_profiles"])

    def _note_walker(self):
        """When the long move stops moving (its phase leaves "moving"): walk_end_m (SETTLE_S, _since)."""
        ph = getattr(self.walker, "phase", None)
        if self.walker_was == "moving" and ph != "moving":
            self.walk_end_m = self.mono()
        self.walker_was = ph

    def _settling(self, n):
        """SETTLE_S after the long move stopped moving, n had a call from it (Live's sent_t: the long move's and
        loot+'s own calls) within MOVED_S + SETTLE_S before now: his move is the long move's follow catching up."""
        end = getattr(self, "walk_end_m", None)
        if end is None:
            return False
        m = self.mono()
        if m - end > SETTLE_S:
            return False
        last = getattr(self.live, "sent_t", {}).get(n)
        return last is not None and m - last <= MOVED_S + SETTLE_S

    def _tick(self, now):
        self._ensure()
        self._note_walker()
        rec = self.live.record()
        view = self.live.view()
        self.last_view = view         # the exit's B stop: this view, no /api/party read then (msg_da4ee6e50882)
        self._read_guards(now)
        self._read_party()
        self._read_trades()
        fresh = isinstance(rec, dict) and _num(rec.get("ts")) is not None and now - rec["ts"] <= STALE_S
        new = fresh and rec["ts"] != self.last_ts
        if new:
            self._note_record(rec, view, now)
            self.last_ts = rec["ts"]
        self._watch_escort_hit(view, now)
        self._expire(now)
        if self.run is not None:
            why = self._a_reason(rec, view, now, fresh)
            if why:
                return self._end(why[0], why[1], halt=False)
            run = self.run
            if now - run["t0"] >= run["max_s"]:
                return self._end("timeout", f"超过 {run['max_s']:.0f} 秒", halt=True)
            if run["level"] == "live" and self.level("loot") != "live":
                return self._end("off", "开关改低了", halt=True)
            if self._unread((rec.get("members") or {}).get(run["main"])):
                return       # 3.3 (review item 2): the main unread under 3 s: nothing sent this tick, nothing dropped
            if new or run["phase"] == "loot":
                self._run_tick(rec, view, now, new)
            return
        self._retry_end(now)
        why = self._auto_ok(rec, view, now)
        if why:
            self._begin(why, rec, view, now)

    # ------------------------------------------------------------------------------------------- records, yields
    def _note_record(self, rec, view, now):
        """Every new record: positions, the fight / retreat state, the saw-can baseline, the yield signs (3.4)."""
        ts = rec["ts"]
        members = rec.get("members") or {}
        for n in MEMBERS:
            m = members.get(n) or {}
            p = pos_of(m)
            if p is not None and m.get("life") == "alive":
                self.hist[n] = [(t, q) for t, q in self.hist[n] if ts - t <= 6.0] + [(ts, p)]
                self.unread_t.pop(n, None)
            else:
                self.unread_t.setdefault(n, ts)
                self.unread_ts[n] = ts
            age = _num((m.get("bags") or {}).get("age_s"))
            if age is not None:                            # 5.3: a new bag read already counts what loot+ did
                read_t = ts - age
                last = self.bag_read_t.get(n)
                if last is not None and read_t - last > 2.0:
                    self.gained[n] = set()
                self.bag_read_t[n] = read_t if last is None or read_t - last > 2.0 else last
        fight = fight_of(rec, view)
        if fight:
            if not self.fighting:
                self.fight_seq += 1
            self.fighting, self.calm_t = True, None
        elif self.fighting or self.calm_t is None:
            self.fighting, self.calm_t = False, ts
        r_on = bool((view or {}).get("retreat"))
        if self.retreat_on and not r_on:
            self.retreat_end_t = now
        self.retreat_on = r_on
        for x in rec.get("mobs") or []:
            if isinstance(x, dict) and x.get("id") is not None and x.get("alive") is not False:
                self._respawned(str(x["id"]))
        for cid, n in plan.saw_can(rec):
            self.can_seen.setdefault((cid, n), ts)
        if self.vendor is not None:
            self._vendor_end(rec, now)
        if self.run is not None:
            for n, t in list(self.run["cur"].items()):
                o = t.get("order")
                if o and ts > o["t"]:
                    p = pos_of(members.get(n))
                    if p is not None:
                        o["readings"].append((ts, p))
        self._yield_signs(rec, view, now)
        self._retry_watch(rec)

    def _since(self, n, now):
        """loot+ or the long move sent him a call in the last MOVED_S (Live's own mark of his last call), or grind
        (grind/, wow commander 2026-12-12) is pulling with him now (its mark data/grind/pull.json), or the long move
        has just stopped and its follow still carries him (_settling, SETTLE_S)."""
        if self._grind_pulls(n, now) or self._settling(n):
            return True
        last = getattr(self.live, "sent_t", {}).get(n)
        try:
            return last is not None and self.live.mono() - last < MOVED_S
        except Exception:  # noqa: BLE001
            return False

    def _grind_pulls(self, n, now):
        """grind's mark {"member", "t", "until"} (epoch s; written by grind/runner.py at each attack it sends): the
        member walks to the mob grind gave him, which is no one else moving him (no Y2 / Y3 yield for it); nor is a
        companion walking into that fight (his guard's assist attack: the server walks him there; 2026-12-12 15:25
        north Dustwallow, Owenlight / Owenblade Y3 six times in 2 minutes, 3 of 4 Spikeshell corpses unlooted)."""
        try:
            g = json.loads((self.root / "data" / "grind" / "pull.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if not isinstance(g, dict) or g.get("member") not in MEMBERS or n not in MEMBERS:
            return False
        t, until = g.get("t"), g.get("until")
        return isinstance(t, (int, float)) and isinstance(until, (int, float)) and t - 1.0 <= now <= until

    def _moved(self, n, ts, window, since=None):
        """How far he got over the last window s (his first and last record in it). since (small-10 b, after the
        regroup window): from his last record at or before it on (what he moved inside it was judged as regrouping)."""
        h = [(t, p) for t, p in self.hist.get(n, ()) if ts - t <= window + 0.01]
        if since is not None:
            h = [x for x in h if x[0] <= since][-1:] + [x for x in h if x[0] > since]
        return plan.d3(h[0][1], h[-1][1]) if len(h) >= 2 else 0.0

    def _stood(self, n, ts, s, since):
        """small-10 a (y3_end_still): he stood s by this record: he is in it, and his records back to one at least s old
        all lie within MAIN_MOVED_YD of where he is now, all of them from since on (the record the yield started on: as
        Y2's 8 s, only the yield's own time counts, not how long he stood before it; review-small10-20261211 medium 1)
        and readable records covering it (low 3): none at or before a record he was unreadable in (unread_ts), no two
        more than Y3_GAP_S apart (no record seen between)."""
        h = self.hist.get(n) or []
        if not h or h[-1][0] != ts:
            return False
        here = h[-1][1]
        lo, after = self.unread_ts.get(n), ts
        for t, p in reversed(h):
            if t < since or (lo is not None and t <= lo) or after - t > Y3_GAP_S:
                return False
            if plan.d3(p, here) >= MAIN_MOVED_YD:
                return False
            if ts - t >= s - 0.01:
                return True
            after = t
        return False

    def _regroup_window(self, ts):
        """small-10 b (y3_regroup) -> (inside, since): inside while this record is at most REGROUP_S after the calm
        that followed a fight (calm_t, fight_seq); after it, since = its end (Y3 (a) then counts only what he moved
        from there on); (False, None) with the switch off, in a fight, or before this service saw one."""
        if not self.cfg["y3_regroup"] or self.fight_seq < 1 or self.calm_t is None:
            return False, None
        end = self.calm_t + REGROUP_S
        return (True, None) if ts <= end else (False, end)

    def _regrouping(self, n, rec, main, ts, now):
        """small-10 b: his move of Y3 (a)'s 3 s window is regrouping, no sign: it ends within REGROUP_YD of the main
        and not within reach_yd of a corpse loot+ plans (_loot_spots); or it has not ended yet: he still walks (his
        last two records MAIN_MOVED_YD or more apart) and is that much closer to the main than at the window's start
        (judged again at the next record). Its end is his newest record: where he stands once he stood (the 3 s
        window still holds the move then, so the place he stopped at is always judged)."""
        mp = pos_of(((rec.get("members") or {}).get(main)))
        h = [(t, p) for t, p in self.hist.get(n, ()) if ts - t <= Y3_WINDOW_S + 0.01]
        if mp is None or len(h) < 2:
            return False
        end = h[-1][1]
        if any(plan.d3(end, c) <= self.cfg["reach_yd"] for c in self._loot_spots(rec, main, now)):
            return False                                      # at a corpse loot+ plans: someone may loot it by hand
        d_end = plan.d3(end, mp)
        if d_end <= REGROUP_YD:
            return True
        walking = plan.d3(h[-2][1], end) >= MAIN_MOVED_YD
        return walking and plan.d3(h[0][1], mp) - d_end >= MAIN_MOVED_YD

    def _loot_spots(self, rec, main, now):
        """small-10 b: where the corpses loot+ plans lie: the running run's (planned for someone, not closed: the
        record need not show them, e.g. the collector's alternate rounds) and those the next automatic run would plan
        from this record (plan.filter_corpses with the done set and the walker's recent loots, as _auto_ok)."""
        out = [cs["pos"] for cs in ((self.run or {}).get("corpses") or {}).values()
               if cs["planned"] and not cs["closed"]]
        done = set(self.done_ids) | set(self._walker_loots())
        out += [c["pos"] for c in plan.filter_corpses(rec, main, self.cfg, done, self._recent(now))[0]]
        return [p for p in out if p is not None]

    def _yield_signs(self, rec, view, now):
        """3.4 Y2 (a) / Y3 (a) from the records, Y2 (b) / Y3 (b) against the target of loot+'s last move_to, Y4.
        Judged while the long move does not move the party (walker phase not moving). small-10: y3_end_still ends Y3
        once its member stood Y3_STILL_S from its start on (_stood; yield_s stays the upper bound); y3_regroup lets a
        move of Y3 (a) within REGROUP_S of the calm through as regrouping (_regrouping). Neither touches Y3 (b): a
        member loot+ has an order out for is never judged by Y3 (a) (_since / _ordered), only by his deviation from
        loot+'s target."""
        ts = rec["ts"]
        if self.yield_ and self.yield_["kind"] == "Y2":
            if self._moved(view.get("main") if view else None, ts, 1.5) >= 0.5:
                self.yield_["still_t"] = None
            elif self.yield_.get("still_t") is None:
                self.yield_["still_t"] = ts
            elif ts - self.yield_["still_t"] >= Y2_STILL_S:
                self._log("yield", kind="Y2", end=True, who=self.yield_["who"])
                self.yield_ = None
        if self.yield_ and self.yield_["kind"] == "Y3" and now >= self.yield_["until"]:
            self.yield_ = None
        if self.yield_ and self.yield_["kind"] == "Y3" and self.cfg["y3_end_still"] \
                and self._stood(self.yield_["who"], ts, Y3_STILL_S, self.yield_["since_ts"]):
            self._log("yield", kind="Y3", end=True, who=self.yield_["who"], still_s=Y3_STILL_S)
            self.yield_ = None
        walking = getattr(self.walker, "phase", None) == "moving" and not self._delegated()
        if not view or walking:
            return
        members, main = rec.get("members") or {}, view.get("main")
        main_moved = self._moved(main, ts, 1.5) >= MAIN_MOVED_YD
        if main in MEMBERS and view.get("travel") == "travelling" and main_moved and not self._since(main, now) \
                and not self._ordered(main):
            return self._yield("Y2", main, now, "主力被别人走动（travelling，loot+ / 长途移动 5 秒没给他发移动）", ts)
        main_still = self._moved(main, ts, Y3_WINDOW_S) < MAIN_MOVED_YD
        regroup, since = self._regroup_window(ts)
        for n in MEMBERS:
            m = members.get(n) or {}
            if n == main or m.get("combat") or m.get("attacked") or m.get("flying") or m.get("transport"):
                continue
            if self._since(n, now) or self.guard_moved(n, now) or self._ordered(n) or not main_still:
                continue
            if self._moved(n, ts, Y3_WINDOW_S, since) < Y3_YD:
                continue
            if n in FOLLOWERS:
                mp, p = pos_of(members.get(main)), pos_of(m)
                if mp is None or p is None or plan.d3(mp, p) < FOLLOW_GAP_YD:
                    continue
            if regroup and self._regrouping(n, rec, main, ts, now):
                continue
            return self._yield("Y3", n, now, f"{n} 被别人移动（脱战 3 秒内 ≥ 3 码）", ts)
        if self.run is None or self.run["level"] != "live":
            return
        for n, t in self.run["cur"].items():
            o = t.get("order")
            if not o:
                continue
            dev = plan.deviation(o, o["readings"], self.cfg)
            if dev and (n == main or not self.guard_moved(n, now)):
                o["y"] = "Y2" if n == main else "Y3"
                return self._yield(o["y"], n, now, f"{n} 偏离 loot+ 的目标点（{'走远' if dev == 'away' else '停在目标外'}）", ts)
        for cid, cs in self.run["corpses"].items():
            for n in cs["planned"]:
                if plan.hand_looted(cid, n, rec, self.can_seen.get((cid, n)), self.loot_t.get(cid)):
                    self.hand_until = now + self.cfg["hand_yield_s"]
                    return self._yield("Y4", n, now, f"{cs.get('name') or cid} 被别人手动捡了（{n} 看到过 can）", ts)

    def _ordered(self, n):
        """loot+ has an order out for him in the running live run (his walk is loot+'s)."""
        return bool(self.run and self.run["level"] == "live" and (self.run["cur"].get(n) or {}).get("order"))

    def _yield(self, kind, who, now, why, ts):
        """ts: the record it is seen in (small-10 a: y3_end_still counts his standing from it on, _stood)."""
        if self.run is not None:
            self.run["yield"] = kind      # small-10 c: the yield this run ends for (_retry_after: Y2 / Y3, not Y4)
        if kind == "Y4":
            self._log("yield", kind=kind, who=who, why=why, until=utc(self.hand_until))
            self.y4_hit = (who, why)
            return
        until = now + self.cfg["yield_s"]
        if self.yield_ and self.yield_["kind"] == kind and self.yield_["who"] == who:
            self.yield_["until"] = until
            return
        self.yield_ = {"kind": kind, "who": who, "since": now, "since_ts": ts, "until": until, "still_t": None}
        self._log("yield", kind=kind, who=who, why=why, until=utc(until) if kind == "Y3" else None)

    def yielding(self, now):
        y = self.yield_
        if y and (y["kind"] == "Y2" or now < y["until"]):
            return y
        return None

    def held(self, now):
        h = self.hold_
        if h and now < h["until"]:
            return h
        self.hold_ = None
        return None

    def _expire(self, now):
        self.done_ids = {k: t for k, t in self.done_ids.items() if now - t < DONE_KEEP_S}
        self.can_seen = {k: t for k, t in self.can_seen.items() if now - t < DONE_KEEP_S}   # the tables' bound
        self.loot_t = {k: t for k, t in self.loot_t.items() if now - t < DONE_KEEP_S}

    def _respawned(self, cid):
        """review-lootplus-code-20261209 item 3 (Supervisor msg_50a4f69a2f1f, confirmed msg_3dd6f82ec015): a corpse
        keeps the id of its living mob (collector/sightings.py) and a respawned mob keeps it too, so a living mob with
        this id in the record's mobs means any corpse of it from now on is a new one. What loot+ keeps by that id is
        forgotten: the done set (its 15 minutes only keep one corpse from being looted twice), the saw-can baseline
        and loot+'s own loot time (Y4's). A corpse of the running run with this id is not put in the done set at the
        run's end either. The one place that says what a respawn forgets."""
        self.done_ids.pop(cid, None)
        self.loot_t.pop(cid, None)
        for k in [k for k in self.can_seen if k[0] == cid]:
            del self.can_seen[k]
        cs = (self.run or {}).get("corpses", {}).get(cid)
        if cs is not None:
            cs["respawned"] = True

    def _mark_done(self, cs, t):
        """The done set (3.2: 15 minutes), unless the mob came back meanwhile (_respawned)."""
        if not cs.get("respawned"):
            self.done_ids.setdefault(cs["id"], t)

    # ------------------------------------------------------------------------------------------- starting
    def _delegated(self):
        return bool(self.run and self.run["why"] == "longmove")

    def delegating(self):
        """The walker hands its loot step to loot+ (3.1 item 2): longmove_delegate on and loot live, not auto off.
        Off: the walker loots as it always did (no call to start_run at all)."""
        return bool(self.cfg["longmove_delegate"]) and self.level("loot") == "live"

    def _main_reason(self, rec, view):
        main = (view or {}).get("main")
        m = ((rec or {}).get("members") or {}).get(main) or {}
        if main not in MEMBERS or m.get("life") != "alive" or pos_of(m) is None:
            return "主力不在或死了"
        if m.get("flying") or m.get("transport"):
            return "主力在飞行 / 交通工具上"
        if m.get("map") not in (0, 1):
            return f"主力不在大陆地图上（map {m.get('map')}）"
        return None

    def _a_now(self, rec, view):
        """3.3 A conditions that refuse a start or end a run: fighting / retreat / travel."""
        if fight_of(rec, view):
            return "fighting", "有人在战斗"
        if (view or {}).get("retreat"):
            return "retreat", "大撤退"
        if (view or {}).get("travel") not in ("idle", "travelling"):
            return "travel", f"travel {(view or {}).get('travel')}"
        return None

    def _a_reason(self, rec, view, now, fresh):
        """3.3 A for a running run -> (how, text) or None."""
        if not fresh or not view:
            return "stale", "记录或模块 2 的输出不新鲜"
        a = self._a_now(rec, view)
        if a:
            if a[0] in ("fighting", "travel") and any(t.get("esc") for t in self.run["cur"].values()):
                self.run["escort_hit"] += 1
                self._flush_summary()                     # an older run's summary still waiting: out first
                self.escort_watch = {"t": now, "run": self.run["n"]}
            return a
        sheep = self._sheep_why(now)
        if sheep:
            return "sheep", sheep                         # G2: no walk to a corpse while a sheep is left (A)
        if self.y4_hit:
            who, why = self.y4_hit
            self.y4_hit = None
            return "yield", f"让位 Y4（{who}）：{why}"
        y = self.yielding(now)
        if y:
            return "yield", f"让位 {y['kind']}（{y['who']}）"
        if rec.get("failed") and not rec.get("ok"):
            return "unread", "整轮读不到"
        if self.run["main"] != view.get("main"):
            return "main", f"主力从 {self.run['main']} 换成了 {view.get('main')}"
        main = self.run["main"]
        if self._unread((rec.get("members") or {}).get(main)) and now - self.unread_t.get(main, now) >= UNREAD_S:
            return "unread", f"主力 {main} 读不到 {UNREAD_S:.0f} 秒"     # 3.3 (review item 2): under 3 s it waits
        return None

    def _sheep_why(self, now):
        """G2 (Supervisor msg_b282b61c5973): a live sheep in the guards' marks (Live.sheep, judged by SheepWatch) -> the
        why text, else None; a read that fails with nothing known: the text for READ_TRIES reads at most, then None
        (one sheep_read line when a failure streak starts, one when it gives up). A Live without sheep (an old one, a
        test's): None, as before."""
        read = getattr(self.live, "sheep", None)
        if read is None:
            return None
        got = self.sheep_watch.check(now, read)
        if got["error"] and got["fails"] == 1:
            self._log("sheep_read", how="failed", error=got["error"], known=len(got["sheep"]))
        if got["gave_up"]:
            self._log("sheep_read", how="gave_up", fails=got["fails"], error=got["error"])
        if got["sheep"]:
            return f"还有 {len(got['sheep'])} 只被变羊的怪没杀，杀完再去捡"
        if got["unknown"]:
            return f"读不到变羊标记（第 {got['fails']}/{self.sheep_watch.tries} 次），先不去捡"
        return None

    @staticmethod
    def _unread(m):
        """His entry of the record cannot be read (the collector's read of him failed: ok false, no position, no
        life), or he is not in it."""
        return not isinstance(m, dict) or m.get("ok") is False or (pos_of(m) is None and m.get("life") is None)

    def _watch_escort_hit(self, view, now):
        w = self.escort_watch
        if not w:
            return
        if (view or {}).get("travel") in ("released", "fight"):
            d = round(now - w["t"], 1)
            self.stats["escort"]["hit"] += 1
            self.stats["escort"]["hit_max_s"] = max(self.stats["escort"]["hit_max_s"] or 0, d)
            self._log("escort", run=w["run"], hit=True, release_s=d)
            s = w.get("summary")
            if s:
                s["escort_hit"]["max_s"] = max(s["escort_hit"]["max_s"] or 0, d)
            self._flush_summary()
            self.escort_watch = None
        elif now - w["t"] > ESCORT_WATCH_S:
            self._flush_summary()
            self.escort_watch = None

    def _auto_ok(self, rec, view, now):
        """3.2: an automatic run (live: auto on) or the dry run after each fight (mode dryrun, 1a) -> "auto"; or
        "auto_retry" (small-10 c, Supervisor msg_0cf42666e8ec): this fight's automatic run stopped for Y2 / Y3, its
        retry is due (_retry_due) and a corpse it left open is still one to loot; else False. The same gates for
        both."""
        lv = self.level("loot")
        if lv == "off" or (lv == "live" and not self.cfg["auto"]):
            return False
        retry = None
        if self.fight_seq <= self.auto_seq:
            retry = self._retry_due(now)
            if retry is None:
                return False                     # once a fight (small-10 c: and its retries)
        if not isinstance(rec, dict) or now - (rec.get("ts") or 0) > FRESH_S or not view:
            return False
        if self.fighting or self.calm_t is None or rec["ts"] - self.calm_t < self.cfg["calm_s"]:
            return False
        if view.get("retreat") or now - self.retreat_end_t < RETREAT_CALM_S or view.get("travel") != "idle":
            return False
        if getattr(self.walker, "phase", None) == "moving":
            return False
        if self.held(now) or self.yielding(now) or (self.hand_until and now < self.hand_until):
            return False
        if rec.get("backoff") is not None or self.look_full(rec):
            return False
        if self._main_reason(rec, view):
            return False
        if self._sheep_why(now):
            return False                         # G2: a sheep left: the run starts once none is (not spent meanwhile)
        # review-lootplus-1b-postapproval item 2: the corpses the walker looted within LONGMOVE_LOOT_S are left out
        # here too (as in _plan), so a fight's one automatic run waits for them instead of being spent on an empty plan
        done = set(self.done_ids) | set(self._walker_loots())
        found = plan.filter_corpses(rec, view["main"], self.cfg, done, self._recent(now))[0]
        if retry is not None:
            return "auto_retry" if any(c["id"] in retry["corpses"] for c in found) else False
        return "auto" if found else False

    def _retry_after(self, run, how):
        """small-10 c: the retry an automatic run that stopped for Y2 / Y3 may get -> {"run", "kind", "n", "corpses"
        (the corpses it planned and left open: not looted, not closed -> their planned members), "end_t"} or None.
        Kept with the switch off as well (it is read when the retry would start: switched on while the yield lasts,
        the retry comes). None after Y4 (the helmsman loots this fight's corpses by hand: hand_yield_s keeps loot+ off,
        then the next fight's own run or a request), after the AUTO_RETRY_MAX-th retry, or with no corpse left open
        (a run that yielded before its plan planned none)."""
        if how != "yield" or run["why"] not in AUTO_WHYS or run["dry"] or run.get("yield") not in ("Y2", "Y3"):
            return None
        n = (run["retry"] or {}).get("n", 0) + 1
        corpses = {cid: set(cs["planned"]) for cid, cs in run["corpses"].items()
                   if cs["planned"] and not cs["first_done"] and not cs["closed"]}
        if n > AUTO_RETRY_MAX or not corpses:
            return None
        return {"run": run["n"], "kind": run["yield"], "n": n, "corpses": corpses, "end_t": None}

    def _retry_end(self, now):
        """small-10 c: when the yield that stopped the run ended (the first tick without one, switch on or off: switched
        on later, the window still counts from there): Y3 by yield_s or y3_end_still, Y2 once the main stood
        Y2_STILL_S. A later yield does not move it."""
        r = self.retry
        if r is not None and r["end_t"] is None and not self.yielding(now):
            r["end_t"] = now

    def _retry_due(self, now):
        """small-10 c (auto_retry_after_yield) -> the pending retry while it may start, else None: the switch on now,
        the yield over at most corpse_s ago."""
        r = self.retry
        if r is None or not self.cfg["auto_retry_after_yield"] or r["end_t"] is None:
            return None
        return r if now - r["end_t"] <= self.cfg["corpse_s"] else None

    def _retry_pending(self, now):
        """small-10 c -> the pending retry while it might still start, else None: the switch on, its yield still on
        (its end not taken yet) or over at most corpse_s ago (_retry_due). hold()'s retry_dropped."""
        r = self.retry
        if r is not None and self.cfg["auto_retry_after_yield"] and r["end_t"] is None:
            return r
        return self._retry_due(now)

    def _retry_watch(self, rec):
        """small-10 c, every new record: a corpse the stopped run left open looted by hand since (plan.hand_looted, as
        Y4: one of its planned members saw its can, loot+ had nobody loot it since, he sees it without can or looted
        now): no retry, the helmsman loots this fight's corpses himself."""
        r = self.retry
        if r is not None and any(plan.hand_looted(cid, n, rec, self.can_seen.get((cid, n)), self.loot_t.get(cid))
                                 for cid, planned in r["corpses"].items() for n in planned):
            self.retry = None

    def _recent(self, now):
        return plan.retreat_recent("retreating" if self.retreat_on else "idle", self.retreat_end_t, now, self.cfg)

    def start_run(self, reason, by=None, why=None, loot_yd=None, enemy_yd=None, max_s=None, **_):
        """3.1 items 1 and 2 -> {"accepted", "why", "run"}; the HTTP side and the walker call it under the lock."""
        now = self.clock()
        rec, view = self.live.record(), self.live.view()
        refuse = self._refuse(reason, rec, view, now, by)
        if refuse:
            self.last_refuse = {"t": utc(now), "why": refuse, "by": by, "reason": reason}
            self._log("refuse", why=refuse, by=by, reason=reason)
            return {"accepted": False, "why": refuse, "run": None}
        self._ensure()
        if reason == "api":
            self.yield_, self.hand_until, self.y4_hit = None, None, None   # 3.1: the request clears Y2-Y4
            h = self.hold_
            if h and by and h["by"] == by:
                self._log("hold", released=True, by=by, why="同一个人的请求")
                self.hold_ = None
        n = self._begin(reason, rec, view, now, by=by, text=why, loot_yd=loot_yd, enemy_yd=enemy_yd, max_s=max_s)
        return {"accepted": True, "why": None, "run": n}

    def _refuse(self, reason, rec, view, now, by):
        if self.auto_off:
            return "off" if reason == "longmove" else "auto_off"
        if self.level("loot") != "live" or (reason == "longmove" and not self.cfg["longmove_delegate"]):
            return "off"
        if self.run is not None:
            return "running"
        if not isinstance(rec, dict) or now - (rec.get("ts") or 0) > FRESH_S or not view:
            return "stale"
        h = self.held(now)
        if h and not (reason == "api" and by and h["by"] == by):
            return "held"
        if reason == "longmove":
            if self.yielding(now):
                return "yielding"
            if rec.get("backoff") is not None:
                return "backoff"
        a = self._a_now(rec, view)
        if reason == "longmove":
            if a:
                return a[0]
        else:
            if a:
                return a[0]
            if self.fighting or self.calm_t is None or rec["ts"] - self.calm_t < self.cfg["calm_s"]:
                return "fighting"
            if now - self.retreat_end_t < RETREAT_CALM_S:
                return "retreat"
            if view.get("travel") != "idle":
                return "travel"
            if getattr(self.walker, "phase", None) == "moving":
                return "longmove"
        if self._sheep_why(now):
            return "sheep"                       # G2: a sheep left, nobody walks to a corpse
        if self._main_reason(rec, view):
            return "main"
        return None

    def _begin(self, reason, rec, view, now, by=None, text=None, loot_yd=None, enemy_yd=None, max_s=None):
        self.n += 1
        self.auto_seq = self.fight_seq
        retry = self.retry if reason == "auto_retry" else None
        self.retry = None             # small-10 c: any run takes the pending retry (a request's / the walker's too)
        lv = self.level("loot")
        c = self.cfg
        cap = c["run_max_s"] if max_s is None else float(max_s)
        members = (rec or {}).get("members") or {}
        # 3.6: no corpse_view key in the record at all: an old collector or loot_window_s 0 -> the sightings cache;
        # keys that are all false: the window is closed now -> a live run asks for it and waits (corpse_request)
        source = "record" if any("corpse_view" in (m or {}) for m in members.values()) else "sightings"
        # 3.8 / 12.6 (Supervisor msg_bba252347100): the loot method from the config by the main's map, checked against
        # the loot replies (_loot); the record's loot_owner says nothing of it
        method, place = config.loot_method(c, (members.get(view["main"]) or {}).get("map"))
        run = {"n": self.n, "why": reason, "by": by, "text": text, "t0": now, "max_s": cap, "level": lv,
               "dry": lv != "live", "main": view["main"], "phase": "data", "source": source,
               "method": method, "method_from": "config", "method_config": method, "method_place": place,
               "loot_yd": float(loot_yd) if loot_yd else c["loot_yd"], "enemy_yd": enemy_yd,
               "recent": self._recent(now), "requested": False, "corpses": {}, "queues": {}, "cur": {},
               "got": {}, "skipped": [], "manual": [], "unsure": [], "assigned": [], "vendor": None,
               "levels": {}, "escort_hit": 0, "gear_q": [], "ts0": (rec or {}).get("ts"),
               # small-10 c: which retry this is, of how many, after which run's yield (start / summary lines)
               "retry": None if retry is None else {"n": retry["n"], "max": AUTO_RETRY_MAX,
                                                    "after_run": retry["run"], "after_yield": retry["kind"]},
               "yield": None}
        self.run = run
        if lv == "live" and source == "record":
            until = now + min(cap, 120.0)
            self._write_request(until, text or reason, self.n)
            run["requested"] = True
        if self._ready(rec):
            self._plan(rec, view, now)
        return self.n

    @staticmethod
    def _has_view(rec):
        return any((m or {}).get("corpse_view") is True for m in ((rec or {}).get("members") or {}).values())

    @staticmethod
    def look_full(rec):
        """A member's look of this record came back with its 40 (collector look_full): the record's mobs may lack
        some near the corpses, so 3.7's checks wait for the next record (no plan, no new task, no start)."""
        return any((m or {}).get("look_full") is True for m in ((rec or {}).get("members") or {}).values())

    def _ready(self, rec):
        run = self.run
        return (run["dry"] or run["source"] == "sightings" or self._has_view(rec)) and not self.look_full(rec)

    def _cfg_run(self):
        c = dict(self.cfg)
        run = self.run
        c["loot_yd"] = run["loot_yd"]
        if run["enemy_yd"] is not None:
            c["enemy_yd"] = c["enemy_retreat_yd"] = float(run["enemy_yd"])
        return c

    def _sightings(self, view):
        """3.6's fall-back: the collector's sightings cache (an old collector, or loot_window_s 0): one looter per
        corpse, its last viewer's can only."""
        main = view["main"]
        try:
            items = (self.live._get("/api/sightings", category="corpse", near=main, limit=60) or {}).get("items") or []
        except Exception:  # noqa: BLE001
            return []
        out = []
        for x in items:
            age = _num((x or {}).get("age_s"))
            if age is None or age > SIGHTING_MAX_AGE_S:
                continue          # review item 11: the cache keeps 10 minutes; only what somebody saw just now
            st = (x or {}).get("state") or {}
            v = x.get("viewer")
            can = [v] if v in MEMBERS and "loot" in (st.get("can") or []) else []
            out.append({"id": str(x.get("id")), "entry": x.get("entry"), "name": st.get("name"), "pos": x.get("pos"),
                        "map": x.get("map"), "level": st.get("level"), "rank": st.get("rank"),
                        "loot_owner": st.get("loot_owner") or None, "can": can,
                        "looted": [v] if st.get("looted") and v else [], "seen_by": [v] if v else []})
        return out

    def _walker_loots(self):
        """Supervisor msg_37f4bd51eda8 item 2: the corpse ids the long move's walker looted within LONGMOVE_LOOT_S
        (Walker.recent_loots: {id: seconds ago} by its own clock); none without a walker (or one that fails)."""
        f = getattr(self.walker, "recent_loots", None)
        if not callable(f):
            return {}
        try:
            d = f(LONGMOVE_LOOT_S)
        except Exception:  # noqa: BLE001  the walker's trouble never stops a run
            return {}
        return {str(k): v for k, v in d.items()} if isinstance(d, dict) else {}

    def _plan(self, rec, view, now):
        """5.1: the corpses and the first looters' queues (plan.plan_run); a dry run logs what it would do and ends."""
        run = self.run
        run["phase"] = "loot"
        rec2 = dict(rec or {})
        if run["source"] == "sightings":
            rec2["corpses"] = self._sightings(view)
        c = self._cfg_run()
        free = self._free_all(rec2)     # 5.3: the runner's count (the record's minus what loot+ made him take since)
        lm = self._walker_loots()       # Supervisor msg_37f4bd51eda8 item 2: what the walker looted just now, left out
        p = plan.plan_run(rec2, run["main"], c, party_items=self.party, now=now, drops=self.drops,
                          done_ids=set(self.done_ids) | set(lm), recent=run["recent"], trades=self.trades,
                          method=run["method"], free=free)
        # Supervisor msg_beb3531da368 (text only): each corpse's level as this record has it (the look's), for the
        # corpse lines and the summary; one not known is left out
        for x in rec2.get("corpses") or []:
            lv = plan.level_of((x or {}).get("level")) if isinstance(x, dict) else None
            if lv is not None and x.get("id") is not None:
                run["levels"][str(x["id"])] = lv
        for cp in p["corpses"]:
            run["corpses"][cp["id"]] = {"id": cp["id"], "name": cp.get("name"), "entry": cp.get("entry"),
                                        "pos": cp["pos"], "first": None, "first_done": False, "after": set(),
                                        "remaining": [], "closed": False, "gone": 0, "planned": set(),
                                        "first_t": None, "rem_by": None}
        for t in p["tasks"]:
            cs = run["corpses"][t["corpse"]]
            cs["first"] = t["who"]
            cs["planned"].add(t["who"])
            run["queues"].setdefault(t["who"], []).append(self._task(t, cs))
        run["skipped"] += [{"name": s.get("name"), "who": None, "why": s["why"], "id": s.get("id")}
                           for s in p["skipped"] if s.get("id")]
        self._log("start", run=run["n"], why=run["why"], by=run["by"], text=run["text"], levels=self.levels(),
                  retry=run["retry"],                 # small-10 c: {"n", "max", "after_run", "after_yield"}
                  dry_run=run["dry"] or None, corpses_from=run["source"], requested=run["requested"] or None,
                  main=run["main"], loot_yd=run["loot_yd"], enemy_yd=run["enemy_yd"],
                  corpses=[{"id": cp["id"], "name": cp.get("name"), "entry": cp.get("entry"), "yd": cp.get("yd"),
                            "owner": cp.get("loot_owner"), "can": cp.get("can")} for cp in p["corpses"]],
                  tasks=[{"corpse": t["corpse"], "who": t["who"], "rule": t["rule"], "escort": t["escort"],
                          "why": t.get("why")} for t in p["tasks"]],
                  free=free, method=run["method"],
                  method_from=run["method_from"], method_place=run["method_place"],
                  master_looter=self.cfg["master_looter"] if run["method"] == plan.MASTER else None,
                  longmove_looted=sorted(i for i in lm if i in {str((x or {}).get("id"))
                                                                for x in rec2.get("corpses") or []}) or None)
        if any(s.get("full") for s in p["skipped"]):
            for s in p["skipped"]:
                if s.get("full"):           # 5.3: no first looter with room: the console's bags event (main.js)
                    self._log("skip", run=run["n"], corpse=s.get("name"), id=s.get("id"), why=s["why"])
            self._vendor("first", rec2, now)            # 5.3: nobody with room for a corpse: the whole party?
        if run["dry"]:
            for t in p["tasks"]:
                self._log("corpse", run=run["n"], dry_run=True, who=t["who"], corpse=t.get("name"), id=t["corpse"],
                          level=run["levels"].get(t["corpse"]), rule=t["rule"], escort=t["escort"], would="loot")
            return self._end("done", "演练：只计划")
        if not run["corpses"]:
            return self._end("done", "没有尸体")

    @staticmethod
    def _task(t, cs):
        return {"cid": cs["id"], "name": cs.get("name"), "entry": cs.get("entry"), "pos": cs["pos"], "who": t["who"],
                "kind": t["kind"], "rule": t["rule"], "quest": t.get("quest"), "partial": t.get("partial"),
                "left": t.get("left"), "why": t.get("why"), "for_quest": t.get("for_quest"),
                "escort": t.get("escort"), "t0": None, "sent": None, "order": None, "esc": None, "retry": 0,
                "drink_t": None}

    # ------------------------------------------------------------------------------------------- the run's tick
    def _run_tick(self, rec, view, now, new):
        run = self.run
        if run["phase"] == "data":
            if self._ready(rec):
                return self._plan(rec, view, now)
            if now - run["t0"] >= self.cfg["corpse_wait_s"]:
                if self.look_full(rec):
                    return self._end("look_full", "视野满了 40，周围可能有没列出来的怪：不捡")
                return self._end("nodata", "采集器没有给尸体数据")
            return
        members = rec.get("members") or {}
        if new:
            self._corpses_seen(rec, now)
        self._infos(now)
        if run is not self.run:
            return
        for cs in list(run["corpses"].values()):            # what a loot left, once its item_info is back
            if cs.get("rem_wait") and not cs["closed"]:
                self._leftover_check(cs, rec, now)
        self._gear_step(rec, view, now)
        for n in MEMBERS:
            if self.run is not run:
                return
            self._member_step(n, members, rec, view, now)
        if self.run is run and not run["gear_q"] and not any(run["queues"].values()) \
                and not run["cur"] and not any(cs["after"] or (cs["first_done"] is False and cs["first"])
                                               or cs.get("rem_wait")
                                               for cs in run["corpses"].values() if not cs["closed"]):
            self._end("done", "都捡完了")

    def _corpses_seen(self, rec, now):
        """Per corpse: gone (3.6), and once the first looter is done the later looters (5.2) from the records with
        their own corpse_view (one who has none yet stays frozen)."""
        run = self.run
        members = rec.get("members") or {}
        c = self._cfg_run()
        by_id = {str(x.get("id")): x for x in rec.get("corpses") or [] if isinstance(x, dict)}
        for cid, cs in run["corpses"].items():
            if cs["closed"]:
                continue
            cs["gone"] = plan.gone_count(cs["gone"], cs, rec, c)
            if cs["gone"] >= plan.GONE_ROUNDS:
                self._close(cs, "尸体不见了")
                continue
            if "refirst_t" in cs:                            # a new first looter, from a record that shows it
                self._pick_first(cs, rec, now)
                continue
            if not cs["after"] or cs["first_t"] is None or rec["ts"] <= cs["first_t"]:
                continue
            x = by_id.get(cid)
            for k in list(cs["after"]):                      # who cannot loot it anyway: not waited for
                mk = members.get(k) or {}
                if self._unread(mk):
                    if now - self.unread_t.get(k, now) < UNREAD_S:
                        continue                             # 3.3 (review item 2): one record unread is no reason
                    why = f"读不到 {UNREAD_S:.0f} 秒"
                else:
                    why = plan.member_reason(mk) or plan.reach_reason(mk, cs, c)
                if mk.get("corpse_view") is True and (x is None or k not in (x.get("seen_by") or [])):
                    cs.setdefault("unseen", {})[k] = cs.get("unseen", {}).get(k, 0) + 1
                    if cs["unseen"][k] >= plan.GONE_ROUNDS:
                        why = why or "看不到这具尸体"
                if why:
                    cs["after"].discard(k)
                    run["skipped"].append({"name": cs.get("name"), "who": k, "why": why, "id": cid})
            ready = {n for n in cs["after"] if (members.get(n) or {}).get("corpse_view") is True
                     and x is not None and n in (x.get("seen_by") or [])}
            if not ready:
                continue
            corpse = dict(x, id=cid, pos=cs["pos"], can=[n for n in x.get("can") or [] if n in ready])
            done = set(MEMBERS) - ready
            needs = {n: plan.needs_of(self.party, n, now, c["quests_max_age_s"]) for n in MEMBERS}
            reopened = self._learn_reopen(cs.get("entry"), needs) or cs.pop("reopened", None)  # msg_32f5906e5ee8 A
            # review-small5-small6-20261210 low 4: this run's corpses of this kind already sent for learning count
            # toward the learning period's LEARN_CORPSES now (the misses are counted at the run's end)
            sent = sum(1 for o in run["corpses"].values() if o is not cs and o.get("learn_sent")
                       and o.get("entry") is not None and o.get("entry") == cs.get("entry"))
            r = plan.after_looters(corpse, cs["first"], plan.with_trades(rec, self.trades), run["main"], c, needs,
                                   done=done, remaining=cs["remaining"], items=self.items,
                                   quest_ids=bags.quest_item_ids(self._quests()) or (),
                                   inventories=self._inventories(), drops=self.drops, recent=run["recent"],
                                   pending=[i for i in cs["remaining"] if i not in self.info_failed],
                                   suggest=lambda i, cs=cs: self._suggest(i, rec, cs), free=self._free_all(rec),
                                   learn_sent=sent)
            if r["wait"]:
                for i in r["wait"]:
                    if i not in self.info_q:
                        self.info_q.append(i)
                if reopened:
                    cs["reopened"] = reopened                # said on its after line once it is judged
                continue
            cs["after"] -= ready
            if r["closed"]:
                cs["after"] = set()
                self._manual(r["manual"])
                self._close(cs, "剩下有蓝色拾取绑定（或品质 / 绑定读不到）：这具尸体对所有人关闭", log=False)
                continue
            for t in r["tasks"]:
                cs["planned"].add(t["who"])
                run["queues"].setdefault(t["who"], []).append(self._task(t, cs))
                if t["rule"] == "learn":
                    cs["learn_sent"] = True                  # review low 4: counted for this run's next corpses
            for s in r["skipped"]:
                run["skipped"].append({"name": cs.get("name"), "who": s["who"], "why": s["why"], "id": cid})
            # Supervisor msg_adabd22f49ee (b): who is sent for a share of his own and who not, each with why
            if r["tasks"] or r["not_sent"]:
                self._log("after", run=run["n"], corpse=cs.get("name"), id=cid, level=run["levels"].get(cid),
                          entry=cs.get("entry"), sent=[{"who": t["who"], "rule": t["rule"], "why": t.get("why")}
                                                       for t in r["tasks"]] or None,
                          not_sent=r["not_sent"] or None, reopened=reopened,
                          learning=dict({"misses": plan.learn_misses(self.drops, cs.get("entry")),
                                         "of": plan.LEARN_CORPSES}, **({"sent": sent} if sent else {}))
                          if plan.learning(self.drops, cs.get("entry"), sent) else None)

    def _close(self, cs, why, log=True):
        run = self.run
        cs["closed"], cs["after"] = True, set()
        cs.pop("rem_wait", None)
        cs.pop("refirst_t", None)
        if not cs.get("respawned"):
            self.done_ids[cs["id"]] = self.clock()
        for n in list(run["queues"]):
            run["queues"][n] = [t for t in run["queues"][n] if t["cid"] != cs["id"]]
        for n, t in list(run["cur"].items()):
            if t["cid"] == cs["id"]:
                del run["cur"][n]
        if log:
            run["skipped"].append({"name": cs.get("name"), "who": None, "why": why, "id": cs["id"]})
            self._log("skip", run=run["n"], corpse=cs.get("name"), id=cs["id"], why=why)

    def _quests(self):
        """{member: party_items quests section}."""
        return {n: ((self.party.get("members") or {}).get(n) or {}).get("quests") for n in MEMBERS
                if isinstance(((self.party.get("members") or {}).get(n) or {}).get("quests"), dict)}

    def _inventories(self):
        return {n: ((self.party.get("members") or {}).get(n) or {}).get("inventory") for n in MEMBERS}

    def _manual(self, entries, **kw):
        for e in entries:
            e = dict(e, **kw)
            self.run["manual"].append(e)
            self.manuals = (self.manuals + [dict(e, t=utc(self.clock()), run=self.run["n"])])[-MANUAL_KEPT:]
            self._log("manual", run=self.run["n"], **{k: v for k, v in e.items() if k != "t"})

    # ------------------------------------------------------------------------------------------- one member
    def _member_step(self, n, members, rec, view, now):
        run = self.run
        t = run["cur"].get(n)
        m = members.get(n) or {}
        if t is None:
            q = run["queues"].get(n) or []
            if not q:
                return
            if run["source"] == "record" and m.get("corpse_view") is not True:
                return                                       # 3.6: frozen until his next corpse_view record
            if self.look_full(rec):
                return                                       # 3.7: the mobs may be short this record
            t = q.pop(0)
            run["cur"][n] = t
            t["t0"] = now
        cs = run["corpses"].get(t["cid"])
        if t.get("kind") == "escort":
            return                                           # the main walking along: driven by the follower's task
        if cs is None or cs["closed"]:
            run["cur"].pop(n, None)
            return
        if self._unread(m):
            if now - self.unread_t.get(n, now) >= UNREAD_S:   # 3.3: unreadable 3 s: his queue stops
                return self._drop_member(n, f"读不到 {UNREAD_S:.0f} 秒")
            return
        why = plan.member_reason(dict(m, trading=n in plan.trading_members(self.trades)))
        if why:
            return self._drop_member(n, why)
        mm = members.get(run["main"]) or {}
        if m.get("map") is not None and mm.get("map") is not None and m["map"] != mm["map"]:
            return self._drop_member(n, "换了地图")          # both read (review item 2: an unread main is no map)
        if t["order"] is None and t["esc"] is None:          # not started yet: drinking, space
            others = any(k != n and (run["cur"].get(k) or run["queues"].get(k)) for k in MEMBERS)
            step = plan.drink_step(t, plan.drinking(m), others, now - (t["drink_t"] or now), self.cfg)
            if step != "go":
                if t["drink_t"] is None:
                    t["drink_t"] = now
                if step == "skip":
                    return self._task_skip(n, t, "在喝水（只有钱，不打断）")
                return
            if not self._room(n, t, m, rec, view, now):
                return
        if n in self.acted:
            return
        mp = pos_of(m)
        d = plan.d3(mp, plan.pt(t["pos"]))
        if t["esc"] is not None or (t["escort"] and t["order"] is None and d > self.cfg["reach_yd"]):
            return self._escort(n, t, members, rec, view, now)
        if d <= self.cfg["reach_yd"] and not t.get("again"):
            return self._loot(n, t, cs, rec, view, now)
        if now - t["t0"] >= self.cfg["corpse_s"]:
            return self._task_skip(n, t, f"{self.cfg['corpse_s']:.0f} 秒没走到（还差 {d:.0f} 码）")
        if t.get("again") or t["sent"] is None or now - t["sent"] >= self.cfg["resend_s"]:
            if self._move(n, t, t["pos"], mp, now, kind="corpse") in ("ok", "lost", "error"):
                t["again"] = False                           # 7.4: "not next to it": walked once more, then loot

    def _move(self, n, t, target, mp, now, kind, budget=True):
        """One move_to of loot+ (call_once): the order T (3.4) is this target from now on. -> the call's status."""
        x, y, z = (round(v, 2) if v is not None else None for v in target)
        args = {"x": x, "y": y} if z is None else {"x": x, "y": y, "z": z}
        st, ans = self._call(n, "move_to", budget=budget, **args)
        if st == "ok":
            self.acted.add(n)
            t["sent"] = now
            t["order"] = {"t": now, "target": [x, y, z], "d0": plan.d3(mp, plan.pt(target)) if mp else 0.0,
                          "readings": [], "kind": kind, "partial": (ans or {}).get("partial")
                          if isinstance(ans, dict) else None}
        elif st in ("lost", "error"):
            self.acted.add(n)
            t["sent"] = now                                   # judged afresh on a later record, never resent at once
            self._log("skip", run=self.run["n"], who=n, corpse=t["name"], id=t["cid"], why=f"move_to 失败：{ans}",
                      lost=st == "lost" or None, kind="call")
        return st

    def _escort_done(self, t):
        """The follower's task is over: the main's walking-along entry goes too."""
        main = self.run["main"] if self.run else None
        mt = (self.run or {}).get("cur", {}).get(main)
        if mt is not None and mt.get("escort_of") is t:
            del self.run["cur"][main]

    def _drop_member(self, n, why):
        run = self.run
        for t in [run["cur"].get(n)] + run["queues"].get(n, []):
            if t is not None:
                self._escort_done(t)
        left = ([run["cur"].pop(n)] if n in run["cur"] else []) + run["queues"].pop(n, [])
        for t in left:
            run["skipped"].append({"name": t["name"], "who": n, "why": why, "id": t["cid"]})
            self._log("skip", run=run["n"], who=n, corpse=t["name"], id=t["cid"], why=why)
            self._refirst(t)

    def _task_skip(self, n, t, why, done=True):
        run = self.run
        self._escort_done(t)
        run["cur"].pop(n, None)
        run["skipped"].append({"name": t["name"], "who": n, "why": why, "id": t["cid"]})
        self._log("skip", run=run["n"], who=n, corpse=t["name"], id=t["cid"], why=why)
        cs = run["corpses"].get(t["cid"])
        if cs and done and t["kind"] == "first" and not cs["first_done"]:
            self._refirst(t)

    def _refirst(self, t, exclude=()):
        """The first looter cannot loot (5.3 / 7.4): another one who sees can, or the corpse is given up."""
        run = self.run
        cs = run["corpses"].get(t["cid"])
        if not cs or cs["first_done"] or t["kind"] != "first" or cs["closed"]:
            return
        tried = cs.setdefault("tried", set())
        tried |= {t["who"]} | set(exclude)
        self._pick_first(cs, self.live.record() or {}, self.clock())

    def _pick_first(self, cs, rec, now, switch=False):
        """The next first looter of a corpse from a record that shows it (its can: the corpse_view looks); a record
        that does not show it keeps the corpse open (3.6: not seen is not gone; review-lootplus-code-20261209 item 7)
        until one does, gone_count or corpse_s without it (or run_max_s) end it. By the run's loot method (12.6): a
        free for all picks among who sees can, has not been tried and is not known to be short of room (5.3), never by
        the loot_owner; another method: the corpse is its owner's (plan.corpse_owner: master loot the config's master
        looter, never the loot_owner; group / round robin the loot_owner), so once he was tried nobody else can loot
        it. switch (_room: the first looter has no room): the corpse is neither closed nor waited for here (_room
        gives it up). Nobody with room for it: the corpse is closed and the party's room looked at (_vendor). -> True
        when a new first looter is queued."""
        run = self.run
        x = next((c for c in rec.get("corpses") or [] if str((c or {}).get("id")) == cs["id"]), None)
        if x is None:
            if switch:
                return False
            cs.setdefault("refirst_t", now)
            if now - cs["refirst_t"] >= self.cfg["corpse_s"]:
                self._close(cs, f"换第一拾取人：{self.cfg['corpse_s']:.0f} 秒没在记录里看到这具尸体")
            return False
        cs.pop("refirst_t", None)
        tried = cs.get("tried", ())
        can = [k for k in (x.get("can") or []) if k not in tried]
        owner = plan.corpse_owner(x, run["method"], self.cfg)
        h = {"who": None}
        if owner and owner in tried:
            h = {"who": None, "why": f"尸体归 {owner}（{run['method']}），他捡不了"}
        elif can or owner:
            corpse = dict(x, id=cs["id"], pos=cs["pos"], can=can)
            h = plan.first_looter(corpse, plan.with_trades(rec, self.trades), run["main"], self._cfg_run(),
                                  {k: plan.needs_of(self.party, k, self.clock(), self.cfg["quests_max_age_s"])
                                   for k in MEMBERS}, self.drops, run["recent"], method=run["method"],
                                  free=self._free_all(rec))
        if h.get("who"):
            cs["first"] = h["who"]
            cs["planned"].add(h["who"])
            run["queues"].setdefault(h["who"], []).append(
                self._task(dict(h, escort=plan.escort_for(h["who"], cs["pos"], run["main"], rec, self.cfg)), cs))
            return True
        if switch:
            return False
        why = h.get("why")
        if h.get("full"):
            self._close(cs, why)
            self._vendor("first", rec, now)
        else:
            self._close(cs, "没有能拾取的人" + (f"（{why}）" if why and why != "没有能拾取的人" else ""))
        return False

    def _repick(self, rec, now):
        """The run's loot method changed (a loot reply showed another one, 12.6): the first looters not on their way
        yet are picked again by it (one already walking or looting goes on: a refused loot changes him as always):
        on master loot the config's master looter, not the loot_owner (review-lootplus-1b item 2)."""
        run = self.run
        busy = {t["cid"] for t in run["cur"].values() if t.get("kind") == "first"}
        for cid, cs in run["corpses"].items():
            if cs["closed"] or cs["first_done"] or cid in busy:
                continue
            queued = [k for k, q in run["queues"].items() if any(x["cid"] == cid and x["kind"] == "first" for x in q)]
            if not queued:
                continue
            for k in queued:
                run["queues"][k] = [x for x in run["queues"][k] if not (x["cid"] == cid and x["kind"] == "first")]
            self._pick_first(cs, rec, now)

    # ------------------------------------------------------------------------------------------- space (5.3, 5.4)
    def _free_all(self, rec):
        """Everyone's free slots now (_free_now; None: not known)."""
        members = (rec or {}).get("members") or {}
        return {k: self._free_now(k, members.get(k)) for k in MEMBERS}

    def _free_now(self, n, m):
        """5.3: the record's free slots - the new ids loot+ made him take since that read."""
        b = (m or {}).get("bags")
        inv = ((self.party.get("members") or {}).get(n) or {}).get("inventory") or {}
        had = [x.get("id") for x in inv.get("items") or [] if isinstance(x, dict)] if inv.get("items") else None
        return bags.free_slots(b, self.cfg["bags_max_age_s"], self.gained[n], had)

    def _room(self, n, t, m, rec, view, now):
        """Before a member walks to a corpse: the free slots the loot needs (5.3; an own share with a stack of it not
        full needs none). loot+ never destroys an item (Supervisor msg_6391c15f140f): one short of room is skipped and
        his loot goes to one with room. The first looter of a free for all: another one who sees can and has room (or
        whose room is not known) loots it ("包满：换成 X"); none: the corpse is given up (FULL_WHY). A corpse with an
        owner (another method: plan.corpse_owner) is given up ("包满：尸体归 X"). An own share is skipped (whoever
        else sees can has his own task already). What was left on the corpse and given to him (rule "rest": _bags_full's
        share, or plan.after_looters' rest of the first looter's remaining; or t["left"]: _bags_full's share put on his
        own share's task, review-lootplus-1b-postapproval2-20261210 low 1) is passed on once more by the same rule
        (_give_left: "包满：剩下的东西换成 X"; nobody: LEFT_NOBODY_WHY; on his own share's task the line starts
        "包满：跳过他这份，", review-lootplus-1b-postapproval3-20261210 1). Nobody in the party with room for it: the
        need-a-vendor hint (_vendor). The main's free slots here are his usable ones (plan.usable_free: free - 4,
        Supervisor msg_33068adefa11) but where he goes because he himself needs a quest item ("quest items exempt"):
        plan.RAW_FREE_RULES (a quest item's first looter, his per-person quest share, a corpse that is his) and a
        hand-over's quest step (t["for_quest"]: _give_left step 1 picked him for a quest item of it he needs);
        short of usable slots only, the line says so ("包满：跳过他这份（Owentank 空格 4，可用 0 < 1，主力不拾）"). -> go
        on."""
        raw = self._free_now(n, m)
        need = bags.need_free(t["kind"], self.cfg, bool(t.get("partial")))
        main = self.run["main"]
        free = raw if t.get("rule") in plan.RAW_FREE_RULES or t.get("for_quest") else plan.usable_free(n, main, raw)
        if free is None or free >= need:
            return True
        kept = plan.main_free_text(n, raw, need) if n == main and raw >= need else None   # only his kept slots
        run = self.run
        cs = run["corpses"].get(t["cid"])
        first = t["kind"] == "first" and cs is not None and not cs["first_done"]
        run["cur"].pop(n, None)
        self._escort_done(t)
        if first and run["method"] == plan.FFA:
            cs.setdefault("tried", set()).add(n)
            if self._pick_first(cs, rec, now, switch=True):
                self._log("skip", run=run["n"], who=n, corpse=t["name"], id=t["cid"],
                          why=f"包满：换成 {cs['first']}" + (f"（{kept}）" if kept else ""))
                return False
        if first:
            why = plan.FULL_WHY if run["method"] == plan.FFA else f"包满：尸体归 {n}"
            why += f"（{kept}）" if kept else ""
            if not cs["closed"]:
                run["skipped"].append({"name": t["name"], "who": n, "why": why, "id": t["cid"]})
                self._log("skip", run=run["n"], who=n, corpse=t["name"], id=t["cid"], why=why)
                self._close(cs, why, log=False)
        elif (t.get("rule") == "rest" or t.get("left")) and cs is not None and not cs["closed"] \
                and (t.get("left") or self._kept(cs["remaining"])):
            # review-lootplus-1b-neverdestroy-20261210 low 3: what was left on the corpse and given to him (_bags_full's
            # share, or plan.after_looters' rest of the first looter's remaining) is passed on once more by the same
            # rule (_give_left), not skipped as his own share; so is _bags_full's share put on his own share's task
            # (t["left"], review-lootplus-1b-postapproval2-20261210 low 1)
            k = self._give_left(n, cs, t.get("left") or self._kept(cs["remaining"]), rec, now)
            own = t.get("rule") != "rest"   # his own share on this task too (review-lootplus-1b-postapproval3 1)
            why = f"包满：剩下的东西换成 {k}" if k else self.LEFT_NOBODY_WHY
            why += f"（{kept}）" if kept else ""
            self._task_skip(n, t, ("包满：跳过他这份，" + why.removeprefix("包满：")) if own else why, done=False)
            if k:
                return False
        else:
            self._task_skip(n, t, f"包满：跳过他这份（{kept or 'loot 不销毁物品'}）", done=False)
        self._vendor(t["kind"], rec, now)
        return False

    def _vendor(self, kind, rec, now):
        """5.3 (Supervisor msg_6391c15f140f): a loot was given up for room; when nobody in the party has the free
        slots it needs (every member's count known: _free_now; the run's main by his usable ones, plan.usable_free:
        free - 4, Supervisor msg_33068adefa11, so his 4 kept slots are no room), one need_vendor line (need, each one's
        free, the main's usable, text) and the state's hint "需要卖店" (until a record shows one with room again:
        _vendor_end); the run's summary says it too. -> True then."""
        need = bags.need_free(kind, self.cfg)
        members = (rec or {}).get("members") or {}
        main = self.run["main"] if self.run else None
        free = {k: self._free_now(k, members.get(k)) for k in MEMBERS}
        usable = {k: plan.usable_free(k, main, f) for k, f in free.items()}
        if any(u is None or u >= need for u in usable.values()):
            return False
        if self.vendor is None:
            text = (f"需要卖店：五个人的空格都不够这次拾取（要 {need} 格；"
                    + "、".join(self._room_text(k, f, usable[k]) for k, f in free.items()) + "）")
            self.vendor = {"since": utc(now), "t": now, "need": need, "free": free, "text": text, "main": main}
            self._log("need_vendor", run=self.run["n"] if self.run else None, need=need, free=free,
                      usable={k: u for k, u in usable.items() if u != free[k]} or None, text=text)
        if self.run is not None:
            self.run["vendor"] = self.vendor["text"]
        return True

    @staticmethod
    def _room_text(k, f, u):
        """"Owenheal 6"; the main's "Owentank 6（可用 2）" (Supervisor msg_33068adefa11)."""
        return f"{k} {f}" + (f"（可用 {u}）" if u != f else "")

    def _vendor_end(self, rec, now):
        """A record shows a member with the free slots the hint was for again (the main by his usable ones, as
        _vendor): the hint ends (one line)."""
        members = (rec or {}).get("members") or {}
        main = self.vendor.get("main")
        free = {k: self._free_now(k, members.get(k)) for k in MEMBERS}
        usable = {k: plan.usable_free(k, main, f) for k, f in free.items()}
        room = [k for k, u in usable.items() if u is not None and u >= self.vendor["need"]]
        if room:
            mu = f"（{main} 可用 {usable[main]}）" if main in room and usable[main] != free[main] else ""
            self._log("need_vendor", end=True, need=self.vendor["need"], free=free,
                      usable={k: u for k, u in usable.items() if u != free[k]} or None,
                      after_s=round(now - self.vendor["t"], 1),
                      text=f"不再需要卖店：{'、'.join(f'{k} {free[k]}' for k in room)} 格空{mu}")
            self.vendor = None

    VENDOR_OFF_TEXT = {"off": "需要卖店的提示撤掉：loot+ 关了（off），不再看背包",
                       "auto_off": "需要卖店的提示撤掉：loot+ 自动变 off，不再看背包"}

    def _vendor_off(self, why):
        """review-lootplus-1b-neverdestroy-20261210 low 2: loot+ went off or auto off (why): it reads no record any more
        (3.5), so _vendor_end could never end the hint and the state would keep a stale "需要卖店": it is taken back
        now, one need_vendor end line with why. Back on, the next loot given up for room with everyone short says it
        again."""
        if self.vendor is None:
            return
        now = self.clock()
        self._log("need_vendor", end=True, why=why, need=self.vendor["need"], after_s=round(now - self.vendor["t"], 1),
                  text=self.VENDOR_OFF_TEXT[why])
        self.vendor = None

    # ------------------------------------------------------------------------------------------- the escort (3.7)
    def _escort(self, n, t, members, rec, view, now):
        """3.7: the main and the one walked with (Owenheal / Owenfrost) go to the same step point, both sent in one
        tick (the main first; neither when one's pace is not due; the second not when the main's failed; the second
        alone next tick when only his failed); the next step once both are at the point; after resend_s only the one
        not there gets the same point again; the last step is the corpse, the follower loots within reach_yd."""
        run, c = self.run, self.cfg
        main = run["main"]
        mm, fm = members.get(main) or {}, members.get(n) or {}
        mp, fp, cp = pos_of(mm), pos_of(fm), plan.pt(t["pos"])
        e = t["esc"]
        if e is None:
            if (members.get(main) or {}).get("trading") or main in plan.trading_members(self.trades):
                return self._task_skip(n, t, "主力在交水：不陪走")
            busy = run["cur"].get(main)
            if main in self.acted or (busy is not None and busy.get("escort_of") is not t):
                return                                       # the main finishes its own corpse first
            if plan.d3(mp, fp) > FOLLOW_MAX_YD:
                if now - t["t0"] >= c["corpse_s"]:
                    return self._task_skip(n, t, f"离主力 {plan.d3(mp, fp):.0f} 码，{c['corpse_s']:.0f} 秒没回来")
                return                                       # 3.7 item 6: his guard brings him back first
            e = t["esc"] = {"k": 0, "of": plan.steps_of(mp, cp, c["escort_step_yd"]), "point": None, "last": False,
                            "sent": {}, "arrived": {}, "pending": set(), "t_first": None, "row": None,
                            "deferred": 0}
        if plan.d3(fp, cp) <= c["reach_yd"] and e["last"]:
            self._escort_row(e, t, n, now, mp)
            t["esc"] = None
            return self._loot(n, t, run["corpses"][t["cid"]], rec, view, now)
        if e["t_first"] is not None and now - e["t_first"] >= c["corpse_s"]:
            self._escort_row(e, t, n, now, mp)
            return self._task_skip(n, t, f"陪走 {c['corpse_s']:.0f} 秒没走到（还差 {plan.d3(fp, cp):.0f} 码）")
        if e["point"] is not None and e["row"] is not None and len(e["row"]["after"]) < 2:
            e["row"]["after"].append({"t": round(now, 1), "pos": {main: mp, n: fp},
                                      "d": {main: round(plan.d3(mp, plan.pt(e["point"])), 1),
                                            n: round(plan.d3(fp, plan.pt(e["point"])), 1)},
                                      "apart": round(plan.d3(mp, fp), 1)})
        if e["point"] is not None:
            for k, p in ((main, mp), (n, fp)):
                if k not in e["arrived"] and plan.at_point(p, e["point"]):
                    e["arrived"][k] = now
            if self.guard_moved(n, now) and e["row"] is not None:
                e["row"]["guard_follow"] = True
        if e["pending"]:                                       # the second of the pair was not sent: him alone
            if n in e["pending"]:
                st = self._move(n, t, e["point"], fp, now, kind="step", budget=True)
                if st == "ok":
                    e["pending"].discard(n)
                    e["sent"][n] = now
                else:
                    e["deferred"] += st in ("held", "deferred", "over")
            return
        both = e["point"] is not None and main in e["arrived"] and n in e["arrived"]
        if e["point"] is None or (both and not e["last"]):
            if e["point"] is not None:
                self._escort_row(e, t, n, now, mp)
            point, last = plan.step_point(mp, cp, c["escort_step_yd"])
            return self._pair(n, t, e, point, last, mp, fp, now)
        if now - max(e["sent"].values() or [now]) >= c["resend_s"]:
            late = [k for k in (main, n) if k not in e["arrived"]]
            if e["last"]:
                late = [k for k in late if not (k == n and plan.d3(fp, cp) <= c["reach_yd"])]
            if late and not any(self._held(k) for k in late) and self._budget_ok():
                self.stats["escort"]["resends"] += len(late)
                for i, k in enumerate(late):
                    st = self._move(k, t if k == n else self._main_task(t), e["point"], mp if k == main else fp, now,
                                    kind="step", budget=i == 0)
                    if st == "ok":
                        e["sent"][k] = now
                        if e["row"] is not None:
                            e["row"]["resent"].append(k)
                    elif k == main:
                        break

    def _main_task(self, t):
        """The main's order while it walks along: kept in run["cur"] under its name (3.4: Y2 (b) against it)."""
        main = self.run["main"]
        mt = self.run["cur"].get(main)
        if mt is None or mt.get("escort_of") is not t:
            mt = {"cid": t["cid"], "name": t["name"], "who": main, "kind": "escort", "escort_of": t, "order": None,
                  "esc": None, "t0": t["t0"], "sent": None, "pos": t["pos"], "escort": None, "retry": 0,
                  "drink_t": None, "quest": False, "entry": t.get("entry"), "rule": "escort"}
            if self.run["cur"].get(main) is None:
                self.run["cur"][main] = mt
        return mt

    def _pair(self, n, t, e, point, last, mp, fp, now):
        main = self.run["main"]
        if self._held(main) or self._held(n):
            e["deferred"] += 1
            self.stats["held"] += 1
            return
        if not self._budget_ok():
            self.stats["over_budget"] += 1
            return
        mt = self._main_task(t)
        st = self._move(main, mt, point, mp, now, kind="step", budget=False)
        if st != "ok":
            e["deferred"] += st in ("deferred",)
            return                                          # the main's failed: not the follower's either
        e.update(k=e["k"] + 1, point=[round(v, 2) if v is not None else None for v in point], last=last,
                 sent={main: now}, arrived={}, pending=set())
        if e["t_first"] is None:
            e["t_first"] = now
        self.stats["escort"]["steps"] += 1
        e["row"] = {"step": e["k"], "of": max(e["of"], e["k"]), "point": e["point"], "sent": {main: round(now, 1)},
                    "d0": {main: round(plan.d3(mp, plan.pt(point)), 1), n: round(plan.d3(fp, plan.pt(point)), 1)},
                    "after": [], "resent": [], "guard_follow": False, "deferred": e["deferred"]}
        e["deferred"] = 0
        st = self._move(n, t, point, fp, now, kind="step", budget=False)
        if st == "ok":
            e["sent"][n] = now
            e["row"]["sent"][n] = round(now, 1)
        else:
            e["pending"].add(n)

    def _escort_row(self, e, t, n, now, mp=None):
        """One {"loot": "escort"} line a step (7.1, 8.1's trial in 1b); off: the main this far from the point when
        the step ended (8.1 (a): more than 3 yd counts as a deviation)."""
        row = e.get("row")
        if not row:
            return
        main = self.run["main"]
        y = [x for x in ((self.run["cur"].get(k) or {}).get("order") or {} for k in (main, n)) if x.get("y")]
        off = round(plan.d3(mp, plan.pt(e["point"])), 1) if mp is not None and e.get("point") else None
        if off is not None and off > 3.0:
            self.stats["escort"]["deviations"] += 1
        self._log("escort", run=self.run["n"], corpse=t["name"], id=t["cid"], who=n, main=main,
                  arrived={k: round(v, 1) for k, v in e["arrived"].items()}, y=y[0]["y"] if y else None,
                  partial=((self.run["cur"].get(main) or {}).get("order") or {}).get("partial"), main_off_yd=off,
                  **row)
        e["row"] = None

    # ------------------------------------------------------------------------------------------- loot (5.1-5.3)
    def _loot(self, n, t, cs, rec, view, now):
        run = self.run
        if n in self.acted or cs.get("rem_wait"):
            return                          # rem_wait: what the last loot left waits for its item_info (item 1)
        st, ans = self._call(n, "loot", target=t["cid"])
        if st in ("over", "held", "deferred"):
            return
        self.acted.add(n)
        self.loot_t[t["cid"]] = now
        if st in ("lost", "error"):
            if st == "error" and NOTHING_RE.search(str(ans)):
                return self._nothing(n, t, cs, rec, now, str(ans)[:160], as_error=True)
            if "不在旁边" in str(ans) or "not next" in str(ans).lower() or "too far" in str(ans).lower():
                if t["retry"] < 1:
                    t["retry"] += 1
                    t["order"], t["sent"], t["again"] = None, None, True   # 7.4: walk once more, then loot
                    return
            self._log("corpse", run=run["n"], who=n, corpse=t["name"], id=t["cid"], level=run["levels"].get(t["cid"]),
                      ok=False, error=ans, lost=st == "lost" or None)
            self._escort_done(t)
            run["cur"].pop(n, None)
            if t["kind"] == "first" and not cs["first_done"]:
                self._refirst(t)
            return
        r = loot_reply(ans)
        if not (r["gold"] or r["items"] or r["remaining"] or r["master_loot"] or r["rolling"]) \
                and NOTHING_RE.search(str(r["note"] or "")):
            return self._nothing(n, t, cs, rec, now, str(r["note"])[:160])
        needs = plan.needs_of(self.party, n, now, self.cfg["quests_max_age_s"]) or {}
        # Supervisor msg_beb3531da368: each item's quality / class as far as known now (plan.item_marks: the reply's,
        # else the item cache's; no call for it), and one summary part per member and corpse
        got = plan.match_quests([dict({"id": i["id"], "name": i.get("name"), "count": i.get("count") or 1},
                                      **plan.item_marks(i, self.items)) for i in r["items"]], needs)
        g = run["got"].setdefault((n, t["cid"]), {"who": n, "corpse": t["name"], "id": t["cid"], "gold": 0,
                                                  "items": []})
        if t["kind"] == "first" and t.get("why"):
            g["pick"] = t["why"]          # Supervisor msg_06691eefe720 3: why he was its first looter, in the summary
        g["gold"] += r["gold"]
        g["items"] += got
        self.gained[n] |= {i["id"] for i in r["items"] if i["id"] is not None}
        for i in r["items"] + r["remaining"]:
            if i.get("id") is not None and info_of(self.items, i["id"]) is None and i["id"] not in self.info_q \
                    and i["id"] not in self.info_failed:
                self.info_q.append(i["id"])
        self._learn(cs, n, r)
        if t.get("rule") == "learn":
            cs["learn_tried"] = True      # msg_adabd22f49ee (b): a learning period's try on this corpse (_learn_end)
        # review-lootplus-1b item 2: the config's master looter counts as checked only once a live loot reply of his
        # has master_loot (true); master_loot in someone else's reply: false
        checked = n == self.cfg["master_looter"] if r["master_loot"] else None
        self._log("corpse", run=run["n"], who=n, corpse=t["name"], id=t["cid"], level=run["levels"].get(t["cid"]),
                  ok=True, gold=r["gold"] or None,
                  items=[{k: i.get(k) for k in ("id", "name", "count", "quest", "quality", "class")
                          if i.get(k) is not None} for i in got],
                  remaining=[{k: i.get(k) for k in ("id", "name", "count", "reason")} for i in r["remaining"]] or None,
                  master_loot=r["master_loot"] or None, master_checked=checked, note=r["note"])
        shown = plan.reply_method(r)
        if plan.method_conflict(run["method"], shown):
            # 3.8 / 12.6 (Supervisor msg_bba252347100): the reply shows another loot method than the run's (the
            # config's): a method warning, and this run goes on by the reply's
            was = run["method"]
            run["method"], run["method_from"] = shown, "reply"
            self._log("method", run=run["n"], who=n, corpse=t["name"], id=t["cid"],
                      why={"master": "master_loot", "group": "rolling"}.get(shown, "round_robin"), method=shown,
                      config=run["method_config"], place=run["method_place"],
                      was=was if was != run["method_config"] else None,
                      master_looter=self.cfg["master_looter"] if shown == plan.MASTER else None,
                      text=f"拾取方式和配置不一致：配置是 {run['method_config']}（{run['method_place']}），"
                           f"loot 回复是 {shown}：这一轮按 {shown} 办（loot+ 不回 roll、不改拾取方式）")
            self._repick(rec, now)
        self._escort_done(t)
        run["cur"].pop(n, None)
        cs["looted"] = True
        if t["kind"] == "first" and not cs["first_done"]:
            cs["first_done"], cs["first_t"] = True, rec.get("ts") or now
            cs["remaining"] = [x["id"] for x in r["remaining"] if x.get("id") is not None]
            cs["after"] = {k for k in MEMBERS if k != n} if run["source"] == "record" else set()
        if r["master_loot"]:
            for x in r["master_loot"]:
                run["gear_q"].append({"item": x, "corpse": cs, "master": n, "tries": [], "t": now})
        if r["remaining"]:
            cs["rem_wait"] = {"who": n, "task": t, "left": list(r["remaining"])}
            self._leftover_check(cs, rec, now)
        elif not run["gear_q"]:
            self._mark_done(cs, now)

    def _nothing(self, n, t, cs, rec, now, note, as_error=False):
        """Supervisor msg_37f4bd51eda8 item 1, as review-lootplus-1b-postapproval item 1 left it: his loot answered
        that the corpse has nothing (left) for him (NOTHING_RE: the reply's note "nothing to loot", or an error with
        such a text). That ends this corpse for him only: 1.12 shows a quest item only to the members on the quest, so
        his empty loot window says nothing of theirs. The first looter's such answer is an empty reply (first_done, no
        other first looter tried); then 5.2 as after any loot: who still sees can in his next corpse_view record and
        has a need (or one not known) goes for his own share. A later looter's such answer ends his own share. No
        error either way (nothing counts toward auto_off); run_done names the corpse looted."""
        run = self.run
        self._log("corpse", run=run["n"], who=n, corpse=t["name"], id=t["cid"], level=run["levels"].get(t["cid"]),
                  ok=True, nothing=True, note=note, as_error=as_error or None)
        if t.get("rule") == "learn":
            cs["learn_tried"] = True      # msg_adabd22f49ee (b): tried, nothing for him (_learn_end)
        self._escort_done(t)
        run["cur"].pop(n, None)
        cs["looted"] = True
        if t["kind"] == "first" and not cs["first_done"]:
            cs["first_done"], cs["first_t"] = True, rec.get("ts") or now
            cs["remaining"] = []
            cs["after"] = {k for k in MEMBERS if k != n} if run["source"] == "record" else set()
        if not run["gear_q"]:
            self._mark_done(cs, now)

    def _leftover_check(self, cs, rec, now):
        """What a loot reply left on the corpse (review-lootplus-code-20261209 item 1, Supervisor msg_50a4f69a2f1f):
        every item of it, whatever the reason (bags_full, unique, round_robin ...), against the iron rule's cap before
        anybody else is sent there. One not in the item cache waits for its item_info (cs["rem_wait"]: nobody loots
        this corpse meanwhile; item_info only goes out in a running run, so never while loot+ yields); one whose
        item_info failed, or without an id, counts as capped. A capped one closes the corpse to everyone, one manual
        line each. Then what did not fit (bags_full) as 5.3. -> True once judged."""
        w = cs["rem_wait"]
        ids = [x["id"] for x in w["left"] if x.get("id") is not None]
        todo = [i for i in ids if info_of(self.items, i) is None and i not in self.info_failed]
        if todo:
            for i in todo:
                if i not in self.info_q:
                    self.info_q.append(i)
            return False
        del cs["rem_wait"]
        capped = plan.capped_left(ids, self.items) + [None for x in w["left"] if x.get("id") is None]
        if capped:
            self._close_capped(cs, w, capped, rec, now)
            return True
        full = [x for x in w["left"] if x.get("reason") == "bags_full"]
        if full:
            self._bags_full(w["who"], w["task"], cs, full, rec, now)
        elif not self.run["gear_q"]:
            self._mark_done(cs, now)
        return True

    UNKNOWN_WHY = "物品未知，可能是蓝色拾取绑定（这一轮在等 item_info 时结束了）"

    def _close_capped(self, cs, w, capped, rec, now, unknown=()):
        """A capped leftover closes the corpse to everyone: one manual line each (the item, its reason, who 5.5 would
        give it to, the quest shares given up). unknown: the ones whose item_info never came (the run's end):
        "物品未知，可能是蓝色拾取绑定", no suggestion."""
        ids = [x["id"] for x in w["left"] if x.get("id") is not None]
        needs = {k: plan.needs_of(self.party, k, now, self.cfg["quests_max_age_s"]) for k in MEMBERS}
        x = next((c for c in (rec or {}).get("corpses") or [] if str((c or {}).get("id")) == cs["id"]), None)
        forgone = plan.forgone_shares(dict(cs, can=list((x or {}).get("can") or MEMBERS)), w["who"], needs, (),
                                      ids, self.drops)
        why = "留在尸体上的有蓝色拾取绑定（或品质 / 绑定读不到）：这具尸体对所有人关闭"
        by_id = {x.get("id"): x for x in w["left"]}
        self._manual([{"item": i, "corpse": cs["id"], "corpse_name": cs.get("name"),
                       "name": (info_of(self.items, i) or {}).get("name") or (by_id.get(i) or {}).get("name"),
                       "reason": (by_id.get(i) or {}).get("reason"),
                       "suggest": self._suggest(i, rec, cs) if i is not None and i not in unknown else None,
                       "why": self.UNKNOWN_WHY if i in unknown else why, "forgone": forgone} for i in capped])
        self._close(cs, why, log=False)

    def _leftover_unjudged(self, cs, now):
        """review-lootplus-code-followup-20261209 item 2 (Supervisor msg_bba252347100): the run ends (A, B, a timeout)
        while what a loot left still waits for its item_info: the ones still not known (and any capped one beside
        them, or one without an id) are written as manual ("待人工分配"), so the helmsman knows a rare bind-on-pickup
        may be on the corpse; nobody is sent (the run is over). Local files only: no call."""
        w = cs.get("rem_wait")
        ids = [x["id"] for x in w["left"] if x.get("id") is not None]
        unknown = [i for i in ids if info_of(self.items, i) is None]
        no_id = [None for x in w["left"] if x.get("id") is None]
        del cs["rem_wait"]
        capped = plan.capped_left(ids, self.items) + no_id
        if capped:
            self._close_capped(cs, w, capped, self.live.record(), now, unknown=set(unknown) | {None})

    def _learn(self, cs, n, r):
        """5.2: the drop table, learnt from every loot reply: entry -> item id -> per_person (seen in two members' loot
        of one corpse)."""
        entry = cs.get("entry")
        if entry is None:
            return
        seen = cs.setdefault("seen_items", {})
        tab = self.drops.setdefault(str(entry), {})
        changed = False
        for i in r["items"]:
            iid = i.get("id")
            if iid is None:
                continue
            who = seen.setdefault(iid, set())
            who.add(n)
            row = tab.get(str(iid))
            per = len(who) > 1 or bool((row or {}).get("per_person"))
            if len(who) > 1:
                cs["pp_found"] = True     # msg_adabd22f49ee (b): two members got it from this corpse: per person
            if row is None or row.get("per_person") != per:
                tab[str(iid)] = {"per_person": per}
                changed = True
        if changed:
            self._write_json(self.drops_path, self.drops)

    def _learn_end(self, run):
        """Supervisor msg_adabd22f49ee (b), at a run's end: each corpse a learning period's later looter tried (rule
        "learn"): nobody got a per-person item from it -> its kind's misses + 1 (plan.LEARN_CORPSES in a row end the
        learning period), somebody did -> 0; drops.json written once (local file, no call). The period closing
        (misses reach LEARN_CORPSES) records the party's open collect objectives then ("open": plan.open_set; Supervisor
        msg_32f5906e5ee8 A, _learn_reopen) and drops a "reopened" (a period runs from a reopening, without "open",
        until it closes again)."""
        changed = False
        needs = None
        for cs in run["corpses"].values():
            if not cs.get("learn_tried") or cs.get("entry") is None:
                continue
            tab = self.drops.setdefault(str(cs["entry"]), {})
            was = tab.get(plan.LEARN_KEY) if isinstance(tab.get(plan.LEARN_KEY), dict) else {}
            row = dict(was, misses=0 if cs.get("pp_found") else plan.learn_misses(self.drops, cs["entry"]) + 1)
            if row["misses"] >= plan.LEARN_CORPSES:
                if needs is None:
                    needs = {n: plan.needs_of(self.party, n, self.clock(), self.cfg["quests_max_age_s"])
                             for n in MEMBERS}
                row["open"] = plan.open_set(needs)
                row.pop("reopened", None)
            tab[plan.LEARN_KEY] = row
            changed = True
        if changed:
            self._write_json(self.drops_path, self.drops)

    def _learn_reopen(self, entry, needs):
        """Supervisor msg_32f5906e5ee8 A (msg_499b7a04d9e2: the default, reopen with 3 more corpses): this kind's
        learning period closed by its misses, and a member has an open collect objective now that was not open when it
        closed, for an item this kind's drop table has already shown (plan.learn_new; Supervisor msg_73237288b14f: a
        mob with no record of the item does not reopen): it opens again, misses 0 and the new ones kept as "reopened"
        (drops.json written; local file, no call). -> the new ones, or None."""
        new = plan.learn_new(self.drops, entry, needs)
        if not new:
            return None
        self.drops[str(entry)][plan.LEARN_KEY] = {"misses": 0, "reopened": new}
        self._write_json(self.drops_path, self.drops)
        return new

    LEFT_NOBODY_WHY = "包满：留在尸体上的东西没有空格够的人能捡"

    def _kept(self, ids):
        """The item ids of these worth a second looter (bags.kept_kind, the five quest logs' objectives as N8)."""
        qids = bags.quest_item_ids(self._quests()) or set()
        return [i for i in ids if i is not None and bags.kept_kind(i, self.items, qids)]

    def _bags_full(self, n, t, cs, full, rec, now):
        """5.3: what did not fit his bags (none of it capped: _leftover_check first). loot+ never destroys an item
        (Supervisor msg_6391c15f140f), so he does not loot it again: what is worth keeping (bags.kept_kind: a quest
        item too, one dropped once a corpse can be someone else's) goes to another member (_give_left: a quest item
        to one who needs it first); none: it stays (a skip line, and the party's room looked at: _vendor); gray
        items and plain materials: not worth a walk."""
        kept = self._kept([x.get("id") for x in full])
        if not kept:
            self.run["skipped"].append({"name": cs.get("name"), "who": n, "why": "包满，价值低", "id": cs["id"]})
            self._log("skip", run=self.run["n"], who=n, corpse=cs.get("name"), id=cs["id"], why="没拾取：包满，价值低")
            return
        if self._give_left(n, cs, kept, rec, now):
            return
        why = self.LEFT_NOBODY_WHY
        self.run["skipped"].append({"name": cs.get("name"), "who": n, "why": why, "id": cs["id"]})
        self._log("skip", run=self.run["n"], who=n, corpse=cs.get("name"), id=cs["id"], why=why)
        self._vendor("own", rec, now)

    def _give_left(self, n, cs, kept, rec, now):
        """What did not fit n's bags (kept: the item ids worth keeping; _bags_full), or the share of it given to n
        that finds no room for it on arrival (_room): to one more member, by one rule (5.3 bags_full item 2; review-
        lootplus-1b-neverdestroy-20261210 low 3). Never n nor one done with this corpse in this run (planned, no task on
        it left, not a later looter still to be judged); only one who sees the corpse's can, can go and has the free
        slots an own share needs. "Can go" is the first and the later looters' judgement (plan._looter_reason, on the
        record with the water hand-offs: member state, reach, no living hostile within line_yd of his straight walk
        to the corpse, nor of the main's when it walks along; review-lootplus-1b-postapproval2-20261210 low 2).
          1. A quest item of it that a member needs (needs_of: a collect objective not done): the one who needs it
             (0 slots with a stack of it not full), the lowest have / need first, then the most free slots, then 5.5's
             order.
          2. Else (no such item, or none who needs one has room), as the design's 5.3: the one with the most free
             slots (then 5.5's order), whatever his needs ("别人接了任务也能捡").
        The run's main counts with his usable free slots in step 2 (plan.usable_free: free - 4, Supervisor
        msg_33068adefa11), so his 4 kept slots never take what was left for nobody's need; in step 1 with his free
        slots as they are (a quest item he himself needs: "quest items exempt", the reviewer's reading the
        Supervisor took), and the task it gives him (or the task of his it joins) says so ("for_quest": _room
        then takes his free slots as they are too).
        The one picked who already has a task on this corpse (queued, or his now) goes with it, and what was left
        goes with that task ("left": short of room on arrival he passes it on by this rule, _room; review-lootplus-1b-
        postapproval2-20261210 low 1); one still to be judged as a later looter (cs["after"]) is not judged again (one
        loot a corpse). -> his name, or None (nobody: the caller's skip line)."""
        run = self.run
        members = (rec or {}).get("members") or {}
        x = next((c for c in (rec or {}).get("corpses") or [] if str((c or {}).get("id")) == cs["id"]), None)
        can = set((x or {}).get("can") or ())
        pending = {k for k, q in run["queues"].items() if any(o["cid"] == cs["id"] for o in q)} | \
                  {k for k, o in run["cur"].items() if o["cid"] == cs["id"] and o.get("kind") != "escort"}
        done = (cs["planned"] - pending - cs["after"]) | {n}      # whose task on this corpse is over (n's too)
        needs = {k: plan.needs_of(self.party, k, now, self.cfg["quests_max_age_s"]) or {} for k in MEMBERS}
        # Supervisor msg_33068adefa11: the main by his usable free slots (free - 4) in step 2; step 1 (a quest item he
        # himself needs, "quest items exempt") by his free slots as they are
        raw = {k: self._free_now(k, members.get(k)) for k in MEMBERS}
        free = {k: plan.usable_free(k, run["main"], raw[k]) for k in MEMBERS}
        corpse, rec_t = dict(x or {}, id=cs["id"], pos=cs["pos"]), plan.with_trades(rec, self.trades)
        c = self._cfg_run()
        able = [k for k in MEMBERS if k not in done and k in can
                and plan._looter_reason(k, corpse, rec_t, run["main"], c, run["recent"]) is None]
        picks = []
        for k in able:
            mine = [i for i in kept if i in needs[k]]
            if not mine:
                continue
            partial = bags.partial_stack(self._inventories().get(k), mine, self.items)
            if (raw[k] or 0) >= bags.need_free("own", self.cfg, partial):
                ratio = min(plan.need_ratio(e) for i in mine for e in needs[k][i])
                picks.append(((ratio, -(raw[k] or 0), gear.ORDER.index(k)), k, True, partial))
        if not picks:
            picks = [((-(free[k] or 0), gear.ORDER.index(k)), k, False, False) for k in able
                     if (free[k] or 0) >= bags.need_free("own", self.cfg)]
        if not picks:
            return None
        _, k, quest, partial = min(picks)
        cs["after"].discard(k)
        if k not in pending:
            cs["planned"].add(k)
            run["queues"].setdefault(k, []).append(
                self._task({"who": k, "kind": "own", "rule": "rest", "quest": quest, "partial": partial or None,
                            "left": list(kept), "escort": plan.escort_for(k, cs["pos"], run["main"], rec, self.cfg),
                            "for_quest": quest or None}, cs))
            return k
        # review-lootplus-1b-postapproval2-20261210 low 1: already going there (his own share): what was left goes
        # with that task, so that short of room on arrival he passes it on (_room), not skips it as his own share
        for o in [run["cur"].get(k)] + run["queues"].get(k, []):
            if o is not None and o["cid"] == cs["id"] and o.get("kind") != "escort":
                o["left"] = list(dict.fromkeys(list(o.get("left") or ()) + list(kept)))
                o["quest"] = bool(o.get("quest") or quest)
                o["for_quest"] = True if quest else o.get("for_quest")   # step 1: his raw free slots at _room
        return k

    # ------------------------------------------------------------------------------------------- item_info, gear
    def _infos(self, now):
        """item_info for the items loot+ has not seen (one per tick), by a member whose pace is due."""
        if not self.info_q:
            return
        iid = self.info_q[0]
        who = next((k for k in [TANK] + [x for x in MEMBERS if x != TANK] if k not in self.acted and not self._held(k)),
                   None)
        if who is None:
            return
        st, ans = self._call(who, "item_info", item=iid)
        if st == "ok" and items_mod.base_of(ans) is not None:
            self.items = items_mod.with_reply(self.items, ans)
            self._write_json(self.items_path, {str(k): v for k, v in self.items.items()})
            self.info_q.pop(0)
        elif st in ("lost", "error") or st == "ok":
            self.info_failed.add(iid)
            self.info_q.pop(0)

    def _party_for_gear(self, rec, cs):
        members = (rec or {}).get("members") or {}
        out = {}
        for k in MEMBERS:
            m = members.get(k) or {}
            pm = (self.party.get("members") or {}).get(k) or {}
            near = pos_of(m) is not None and plan.d3(pos_of(m), plan.pt(cs["pos"])) <= self.cfg["walk_yd"]
            out[k] = {"life": m.get("life"), "level": m.get("level"), "eligible": near,
                      "free": self._free_now(k, m), "skills": pm.get("skills"), "equipment": pm.get("equipment")}
        return out

    def _suggest(self, iid, rec, cs):
        """Who 5.5 would give this item to (the manual line's suggestion)."""
        r = gear.assign({"id": iid, "name": (info_of(self.items, iid) or {}).get("name")}, self.items,
                        self._party_for_gear(rec, cs), self.profiles, self.cfg,
                        {k: plan.needs_of(self.party, k, self.clock(), self.cfg["quests_max_age_s"]) for k in MEMBERS})
        return r.get("to")

    def _gear_step(self, rec, view, now):
        """5.5: one master_loot item per tick: equipment older than 10 minutes read again (a candidate's), then
        gear.assign; capped (rare+ bind on pickup, unknown) or nobody: manual, not to Owentank; not live: an assign
        line with dry_run; live: loot_assign, one other receiver after a failure, then Owentank unsure (for_sale and
        not gear: by free slots, twice, then manual)."""
        run = self.run
        if not run["gear_q"]:
            return
        g = run["gear_q"][0]
        it, cs, master = g["item"], g["corpse"], g["master"]
        iid = item_id(it.get("id"))
        if info_of(self.items, iid) is None and iid not in self.info_failed:
            if iid not in self.info_q:
                self.info_q.append(iid)
            return
        party = self._party_for_gear(rec, cs)
        for k in g["tries"]:
            party[k] = dict(party[k], eligible=False)
        lv_gear = config.effective(self.cfg, "gear")[0]
        if lv_gear == "live":
            for k in MEMBERS:
                eq = (party[k].get("equipment") or {})
                if party[k]["eligible"] and (not isinstance(eq.get("t"), (int, float)) or now - eq["t"] > EQUIP_MAX_AGE_S):
                    if g.get("eq_read", set()) and k in g["eq_read"]:
                        continue
                    st, ans = self._call(k, "equipment")
                    if st in ("over", "held", "deferred"):
                        return
                    g.setdefault("eq_read", set()).add(k)
                    if st == "ok":
                        sec = pitems.equipment(ans, now)
                        if sec:
                            self.party.setdefault("members", {}).setdefault(k, {})["equipment"] = sec
                    return
        needs = {k: plan.needs_of(self.party, k, now, self.cfg["quests_max_age_s"]) for k in MEMBERS}
        r = gear.assign({"slot": it.get("slot"), "id": iid, "name": it.get("name"), "count": it.get("count")},
                        self.items, party, self.profiles, self.cfg, needs)
        loose = r["for_sale"] or r["rule"] in ("most_free", "quest_most_free")
        if g.get("to_tank") and not r["irreversible"]:
            r = dict(r, to=TANK, rule="unsure", unsure=True, why="loot_assign 两次失败：给 Owentank")
        lv, capped = config.assign_level(self.cfg, r)
        cands = [{k: c.get(k) for k in ("who", "ok", "why", "gain", "cur")} for c in r["candidates"]]
        if r["irreversible"] or r["to"] is None:
            run["gear_q"].pop(0)
            self._manual([dict(gear.manual_entry(r, corpse=cs["id"]), corpse_name=cs.get("name"),
                               why=r.get("why") or capped or config.IRREVERSIBLE_REASON, capped=capped)])
            return
        if lv != "live":
            run["gear_q"].pop(0)
            run["assigned"].append({"name": r["name"], "to": r["to"], "rule": r["rule"], "dry_run": True})
            self._log("unsure" if r["unsure"] else "assign", run=run["n"], item=iid, name=r["name"], to=r["to"],
                      rule=r["rule"], spare=r["spare"] or None, for_sale=r["for_sale"] or None, why=r["why"],
                      candidates=cands, dry_run=True, capped=capped)
            return
        if master in self.acted:
            return
        st, ans = self._call(master, "loot_assign", target=cs["id"], item=iid, player=r["to"])
        if st in ("over", "held", "deferred"):
            return
        self.acted.add(master)
        if st == "ok":
            run["gear_q"].pop(0)
            a = ans.get("result") if isinstance(ans, dict) and isinstance(ans.get("result"), dict) else ans
            a = a if isinstance(a, dict) else {}
            if item_id(a.get("item")) != iid or a.get("to") != r["to"]:
                # review-lootplus-code-20261209 item 9: the reply names another item or receiver than planned
                self._log("error", run=run["n"], error="loot_assign 的回复和计划不一致", want={"item": iid, "to": r["to"]},
                          got={"item": a.get("item"), "to": a.get("to")}, key="assign_reply")
                self._manual([dict(gear.manual_entry(r, corpse=cs["id"]), corpse_name=cs.get("name"),
                                   why=f"loot_assign 的回复和计划不一致（回 {a.get('item')} → {a.get('to')}）：请人工核对")])
                return
            run["assigned"].append({"name": r["name"], "to": r["to"], "rule": r["rule"]})
            if r["unsure"]:
                run["unsure"].append({"name": r["name"], "to": r["to"], "why": r["why"]})
            self._log("unsure" if r["unsure"] else "assign", run=run["n"], item=iid, name=r["name"], to=r["to"],
                      rule=r["rule"], spare=r["spare"] or None, for_sale=r["for_sale"] or None, why=r["why"],
                      candidates=cands)
            return
        # 5.5 item 8: the next receiver once; then Owentank, unsure (for_sale / not gear: by free slots, no tank),
        # and after that the item is left to people
        g["tries"].append(r["to"])
        if g.get("to_tank") or (loose and len(g["tries"]) >= 2):
            run["gear_q"].pop(0)
            self._manual([dict(gear.manual_entry(r, corpse=cs["id"]), corpse_name=cs.get("name"),
                               why=f"loot_assign 失败 {len(g['tries'])} 次：{ans}")])
        elif not loose and len(g["tries"]) >= 2:
            if TANK in g["tries"]:
                run["gear_q"].pop(0)
                self._manual([dict(gear.manual_entry(r, corpse=cs["id"]), corpse_name=cs.get("name"),
                                   why=f"loot_assign 失败 {len(g['tries'])} 次：{ans}")])
            else:
                g["to_tank"] = True

    # ------------------------------------------------------------------------------------------- ending
    def run_done(self, run):
        """None while that run goes on; {"how", "summary"} once it is over (None as well for a run never begun)."""
        return self.results.get(run)

    def stop(self, why, halt=False):
        """3.3: A (no call) or halt (B: the members loot+ sent walking, not the main, stopped with call_now; A when
        an A condition holds as well). why "exit" (the service's exit, Supervisor msg_50a4f69a2f1f): each of them
        stopped once with call_now_once, nothing sent again, EXIT_HALT_S in all, the rest given up. "stop_all" /
        "kill_all" (the console's 一键停止全部 / 结束全部, the service goes on; Supervisor msg_b3ad6ef05219): stopped
        the same way, the stop line's how says which (a summary still waiting for its delay waits on)."""
        if why == "exit":
            self._flush_summary()                        # a summary still waiting for its escort_hit delay
        if self.run is None:
            return False
        key = why if why in EXIT_HOWS else ("longmove" if why.startswith("longmove") else "stop")
        self._end(key, why, halt=halt)
        return True

    def _end(self, how, why, halt=False):
        """End the run. -> {"run", "halted"} (None when there was none)."""
        run = self.run
        if run is None:
            return None
        now = self.clock()
        stopped, failed, late = [], [], []
        if halt and run["level"] == "live":
            t_end = self.mono() + EXIT_HALT_S if how in EXIT_HOWS else None
            if how in EXIT_HOWS:    # Supervisor msg_da4ee6e50882: the last tick's view (positions, module 2), not read
                view, rec = self.last_view, self.live.record()   # again (a slow /api/party read can take 1.5 s,
                # past the exit's 1 s); the record is a local file read: a fight begun since the last tick is A
            else:
                view = self.live.view()
                rec = self.live.record()
            if view and not self._a_now(rec, view):          # A and B at once: A (no call)
                for n, t in list(run["cur"].items()):
                    o = t.get("order")
                    if n == run["main"] or not o:
                        continue                         # only those loot+ sent walking, never the main
                    p = pos_of(((view or {}).get("members") or {}).get(n))
                    there = self.cfg["reach_yd"] if o["kind"] == "corpse" else plan.ARRIVE_YD
                    if p is not None and plan.d3(p, plan.pt(o["target"])) <= there:
                        continue                         # already there: not walking
                    left = None if t_end is None else t_end - self.mono()
                    if left is not None and left <= 0:
                        late.append(n)                   # the exit's 1 s is over: given up
                        continue
                    (stopped if self._halt(n, view, limit=left) else failed).append(n)
        for cs in run["corpses"].values():                   # what a loot left still waited for its item_info
            if cs.get("rem_wait") and not cs["closed"]:
                try:
                    self._leftover_unjudged(cs, now)
                except Exception:  # noqa: BLE001  the run ends all the same
                    cs.pop("rem_wait", None)
        self.run = None
        if run["requested"]:
            self._write_request(now, f"run {run['n']} {how}", run["n"])
        secs = round(now - run["t0"], 1)
        self._learn_end(run)
        # Supervisor msg_beb3531da368 (text only): the corpses' levels (the record's at the plan) and each item's
        # quality / class as the item cache has it by now (the item_info loot+ sent for a new item may have come back
        # since the loot); not known: left out of the text
        lv = run.get("levels") or {}
        got = [dict(g, level=lv.get(g.get("id")),
                    items=[dict(i, **plan.item_marks(i, self.items)) for i in g["items"]]) for g in run["got"].values()]
        skipped = [dict(s, level=lv.get(str(s.get("id")))) for s in run["skipped"]]
        manual = [dict(m, level=lv.get(str(m.get("corpse")))) for m in run["manual"]]
        text = plan.summary_text({"n": run["n"], "why": run["why"], "corpses": len(run["corpses"]), "secs": secs,
                                  "dry_run": run["dry"], "got": got, "unsure": run["unsure"],
                                  "manual": manual, "skipped": skipped, "vendor": run["vendor"],
                                  "retry": run["retry"]})
        if how not in ("done",):
            text += f"（{why}）"
        self._log("stop", run=run["n"], how=how, why=why, kind="B" if halt else "A", halted=stopped or None,
                  halt_failed=failed or None, halt_late=late or None)
        progress = [dict(i, who=g["who"]) for g in run["got"].values() for i in g["items"] if i.get("quest")]
        summary = {"run": run["n"], "why": run["why"], "how": how, "text": text, "secs": secs,
                   "dry_run": run["dry"] or None, "corpses": len(run["corpses"]), "quests": progress or None,
                   "need_vendor": run["vendor"], "manual": run["manual"] or None,
                   "escort_hit": {"n": run["escort_hit"], "max_s": None} if run["escort_hit"] else None,
                   "corpses_from": run["source"], "retry": run["retry"]}
        w = self.escort_watch
        if run["escort_hit"] and w and w.get("run") == run["n"] and how != "exit":
            w["summary"] = summary       # 7.1: written with module 2's release delay (_watch_escort_hit, 15 s at most)
        else:
            self._write_summary(summary)
        looted = sorted(cid for cid, cs in run["corpses"].items() if cs.get("looted"))
        self.results[run["n"]] = {"how": how, "summary": text, "looted": looted}
        for k in sorted(self.results)[:-RESULTS_KEPT]:
            del self.results[k]
        for cs in run["corpses"].values():
            if cs["first_done"] or cs["closed"]:
                self._mark_done(cs, now)
        self.retry = self._retry_after(run, how)          # small-10 c
        return {"run": run["n"], "halted": stopped}

    def _write_summary(self, summary):
        line = self._log("summary", **summary)
        self.summaries = (self.summaries + [line])[-20:]

    def _flush_summary(self):
        """A summary that waits for its escort_hit delay goes out now (the delay not known: max_s None)."""
        w = self.escort_watch
        if w and w.get("summary"):
            self._write_summary(w.pop("summary"))

    # ------------------------------------------------------------------------------------------- hold, state, stats
    def hold(self, by, s, why=None):
        now = self.clock()
        s = max(0.0, min(float(s), self.cfg["hold_max_s"]))
        self.hold_ = {"by": by, "until": now + s, "why": why}
        # small-10 c (review-small10-20261211 low 4): a hold drops the pending retry, not only its start (the helmsman
        # loots or moves them himself); the line says which one while it might still have started (_retry_pending)
        r = self._retry_pending(now)
        self.retry = None
        self._log("hold", by=by, until=utc(now + s), s=s, why=why,
                  retry_dropped=None if r is None else {"n": r["n"], "after_run": r["run"], "after_yield": r["kind"]})
        if self.run is not None:
            self._end("held", f"{by} 锁住了", halt=False)
        return {"ok": True, "hold": {"by": by, "until": utc(now + s), "why": why}}

    def release(self, by):
        h = self.held(self.clock())
        if h is None:
            return {"ok": True, "released": False, "why": "没有锁"}
        self.hold_ = None
        self._log("hold", released=True, by=by, was=h["by"])
        return {"ok": True, "released": True, "was": h["by"]}

    def state(self):
        now = self.clock()
        run = self.run
        if self.cfg["mode"] == "off" or self.auto_off:
            status = "off"
        elif self.held(now):
            status = "held"
        elif self.yielding(now):
            status = "yielded"
        elif run is not None:
            status = "waiting" if run["phase"] == "data" else "running"
        else:
            status = "idle"
        h, y = self.held(now), self.yielding(now)
        return {"ok": True, "mode": self.cfg["mode"], "auto": self.cfg["auto"],
                "longmove_delegate": self.cfg["longmove_delegate"], "parts": dict(self.cfg["parts"]),
                "levels": self.levels(), "auto_off": self.auto_off, "status": status,
                "run": None if run is None else {"n": run["n"], "why": run["why"], "phase": run["phase"],
                                                 "since_s": round(now - run["t0"], 1), "corpses": len(run["corpses"]),
                                                 "busy": sorted(run["cur"]), "dry_run": run["dry"]},
                "summaries": [s.get("text") for s in self.summaries], "manual": list(self.manuals),
                "last_refuse": self.last_refuse,
                "hold": None if h is None else {"by": h["by"], "until": utc(h["until"]), "why": h.get("why")},
                "yield": None if y is None else {"kind": y["kind"], "who": y["who"]},
                "calls_today": dict(self.day_calls),
                # 5.3 (Supervisor msg_6391c15f140f): nobody has room: "需要卖店" until a record shows room again
                "need_vendor": None if self.vendor is None else {k: self.vendor[k] for k in ("since", "need", "free",
                                                                                           "text")}}

    @staticmethod
    def _day(ts):
        return datetime.fromtimestamp(ts, UTC).strftime("%Y%m%d")

    @staticmethod
    def _new_stats():
        return {"calls": {}, "by_member": {}, "held": 0, "over_budget": 0, "deferred": 0, "lost": 0,
                "escort": {"steps": 0, "resends": 0, "deviations": 0, "hit": 0, "hit_max_s": None},
                "refused": 0}        # NeverDestroy's refusals (msg_6391c15f140f: never, unless a bug)

    def _hourly(self, now):
        if self._day(now) != self.day:
            self.day, self.day_calls = self._day(now), {}
        if now - self.hour_t < 3600.0:
            return
        st = self.stats
        if self.cfg["mode"] != "off" or any(st["calls"].values()):
            self._log("stats", seconds=round(now - self.hour_t), calls={k: v for k, v in st["calls"].items() if v},
                      by_member={k: v for k, v in st["by_member"].items() if v}, held=st["held"],
                      over_budget=st["over_budget"], deferred=st["deferred"], lost=st["lost"], escort=st["escort"],
                      refused=st["refused"] or None)
        self.hour_t, self.stats = now, self._new_stats()
