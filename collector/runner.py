"""The collector loop: one round every poll_s seconds reads all five members in parallel and writes ONE record,
data/snapshot.json, that all five read (one poll for the whole party: nobody else polls the game).

A round, per member:
  - look (living creatures, NPCs and players, at most 40, nearest first) -> vitals from look.self, the mobs (creatures,
    and the hostile NPCs: Supervisor 2026-12-08), the party members it sees (their targets, line of sight), the
    hostile ground areas it stands in;
  - status (life, attacker_details, map, zone, auras) when it is due: every status_s seconds; at once when its last read
    failed, when it died or came back, or when it is attacked by a mob nobody can see (that list only comes from
    status). With the defaults (poll_s 1, status_s 2) every member's status is read every second round.
Budget with the defaults: 5 look a second + 5 status every 2 s = 7.5 calls a second for the party.

Deadline (infra review 2026-12-04, items 1 and 4): a round waits at most max(DEADLINE_MIN_S, DEADLINE_ROUNDS x poll_s)
for the replies. A member that has not answered by then is written as a timeout (ok false) and its read goes on in
the background; it gets no new call until that read has ended. So one stuck server no longer holds the whole party,
and the record's ts is the moment the round started (every read was sent at or after it): now - ts is an upper bound
of the age of every member's data, whatever a slow member did. Each member also carries read_ts, when its own look
reply arrived.

Bag space (user 2026-12-07: "只检查包裹是不是快满了", "剩4格子"): every bags_s seconds (config, 0 = never) one
member a round, in turn, also reads its inventory, last after its look. Never for a member that fights or may fight
(in combat, attacked or unread in the last record; nobody before the first record), nor the round's wide-look member,
nor after a round slower than half the deadline (one slow inventory must not make the member's look miss it). Only
slots_free / slots_total are kept: each member's "bags" in the record {free, total, age_s, level} (level "low" at
bags_low_free free slots or fewer, else "ok", by the threshold now), GET /api/bags on the sightings port, a log line
when a member's level changes at a read, and one when its bag reads start failing. Nothing in the bags is touched.
Since 2026-12-08 also the drinks: "drinks" {name: count} (the mage drinks and conjures from them) and "drink_stacks"
{name: {"id": item id, "stacks": [count, ...]}} (the mage hands water over by that id, collector/drinks.py stacks).

Quest givers (Supervisor 2026-12-08: "今天交任务慢，一个大原因是找任务 NPC 太费时间。南海镇花了 30 多分钟"), and the early
warning for hostile NPCs (Supervisor 2026-12-08, after the 10:15 death: Tarren Mill Deathguards, level 55 hostile NPCs,
were first seen by the wide look after the party had walked into them): every round the QUEST_PER_ROUND members that
waited the most rounds also look at the NPCs alone (QUEST_LOOK_ARGS: the 40 nearest NPCs of every reaction, hostile
ones included), last after their look and status, each at most every quest_look_s (config, 0 = never; half a round
early counts). With five members (one of them the round's wide-look member) each member that does not fight gets
one at least every third round, also right after others came back from a fight (the wait counts from a member's
last skip too, and next round's wide-look member goes first among equal waits): under 5 s while three rounds in a
row take less than 5 s (1.67 s each; a timed-out round is 2.3 s), walking or not. The wide look's 40 are shared with objects, mobs and corpses and
come to each member every fifth round only, so in a town many quest givers never reached it and most members' markers
were missing or hours old. Never for a member that fights or may fight (self.fighting: in combat, attacked or unread in
the last record; nobody before the first record), nor one whose read is still running, nor the round's wide-look
member (a fourth call in a row); the bag reader is picked among the others (in a party of two or three, where
nobody is left, a due bag read goes first and that member's NPC-only look waits a round). Unlike the bag read it is sent after a slow
round too, as the wide look is: its reply is the same size, and the warning must not stop when the server is slow.
Only the sightings cache (and the atlas) gets it, the way it gets the wide look: every NPC with kind, reaction,
position and last_seen (the hostile ones for longmove's danger check), and each member's quest marker of every quest
giver in it (marker_hint), read by GET /api/quests/givers; the record is untouched by it. Budget with the
defaults (5 members, poll_s 1, quest_look_s 2): two calls a round, about +1.9 calls a second (today ~11).

Hostile NPCs in the record (Supervisor 2026-12-08, after Deathstalker Adamant, a hostile NPC, hit Owenheal for ~100 s
in Shadowfang Keep while no guard attacked him: "敌对 NPC 进守护的怪物列表：做。每轮 look 加上 npc，只收 reaction=hostile
的"): the every-round look (LOOK_ARGS) asks for NPCs too, no extra call; record.py keeps the hostile ones as mobs
(kind "npc", roles), so the guards treat one that hits or targets a member as any mob. Its NPCs of every reaction also
reach the sightings cache every round, as the creatures do.

Backoff (Supervisor msg_e81509ec6635, 2026-12-09; what it slows changed by msg_06198deb6b23 "选 b+c" after
review-mcp-keepalive-20261209 items 1 and 2): a round in which any call answered "Too many open files" (os error 24:
the backend's sidecar out of file handles) or an HTTP 502, or a late read that came back with one, starts it; it ends
BACKOFF_CLEAR_S (60 s) after the last such answer. Meanwhile the round stays at the configured poll_s and every
member's look is read every round as always (the guards' reaction time, the deadline and the record's poll_s do not
change); only the extra reads (EXTRA_READS: status, the wide look, the NPC-only look, bags; since loot+ phase 0 also
the quest_log / equipment / skills reads) go out in at most one
round every BACKOFF_POLL_S (3 s), the rounds between read the looks only, and only while nobody fights (a member in
combat or attacked in the last record: the extra reads as always). The backoff is published in every record
(Supervisor msg_c559a8784f0f, 2026-12-09: "统一一个退避状态"): "backoff" null, or {"on": true, "since", "why", "poll_s",
"configured_s", "pace_s", "extra_s", "slowed", "combat", "clear_s", "last", "error_rounds", "held_rounds"}
(backoff_state); a stale record (the collector stopped) says nothing. The long move (longmove/live.py) spaces its own
game calls by it.

Log: logs/collector.jsonl: start / stop, config changes, a member failing or recovering, dying or coming back, its bag
level changing, the backoff starting and ending, a summary a minute (its mcp_conn: the MCP requests this process sent
and the new connections it opened, by why: collector/mcp.py keep-alive; its backoff: rounds in it this minute; its
mobtrace: the trace lines written and the writes that failed this minute), round
errors (rate-limited, with the last three frames). No line per round, except the mob target trace: one line per fight
round in logs/mobtrace.jsonl (collector/mobtrace.py, Supervisor msg_3430340156c4 D; written after the snapshot, a
failed write never changes the round; rotated at 50 MB to mobtrace.1.jsonl).

loot+ phase 0 (docs/design-loot-plus-20261209.md 3.6, 4 and 11, Supervisor msg_2dcfee364331, with the design review
review-lootplus-design-20261209 items 3, 9 and 12 and the corpse request), all off by default:
  - the corpse window (loot_window_s, 0 = off): open while the whole party is out of the fight (self.fighting empty:
    nobody in combat, attacked or unread in the last record) and either at most loot_window_s since the last record
    with a fight sign (record.fight_sign: a member in combat or attacked, a mob on a member) or loot+ asks for it
    (data/lootplus/corpse_request.json {"until", "why"}: until in the future, REQUEST_MAX_S at most after the file's
    mtime). Then the every-round look goes without alive: true (CORPSE_LOOK_ARGS): the corpses come with it, no extra
    call; the record gets "corpses" (record.corpses_of: each viewing member's can / looted), "loot_window" and each
    member's "corpse_view" (its look went without alive and came back); the rest of it is built as from alive: true
    looks (record.alive_only), so the guards see the same. While loot_window_s > 0 every record (window open or not)
    has each member's corpse_view (false with the window closed) and look_full (its every-round look came back with
    40: farther units were cut); with loot_window_s 0 neither, the record as before loot+. A record with a fight sign
    (or an unread member): the next round's looks have alive: true again. Per member: a corpse look that came back
    with LOOK_ARGS' limit (40) makes that member's next look go with alive, then his alternate (one without, one
    with) until one without comes back short of 40 (then without every round again) or the window closes (a new
    window starts afresh: window_state). Only the record's look: the wide and NPC-only looks are as they were, the
    sightings cache gets the corpse looks without their corpses.
  - data/party_items.json (collector/party_items.py): the bag read's reply also keeps the items and the bags (no
    extra call); quest_log / equipment / skills (read_one's keys qlog / equip / skills, in EXTRA_READS) every
    quests_s / equip_s / skills_s seconds a member (0 = never), at most one of them for one member a round, by the
    bag read's rules (items_due): not for a member that fights or may fight, nor one that has another extra read this
    round (one skip set for the wide look, the NPC-only looks, the bag read and these, in that order), nor after a
    slow round; held by the backoff with the other extra reads, and their errors start it; several due: in turn,
    the three reads too. A failed read is logged (the first of a run) and tried again that many seconds later
    (min(that, ITEMS_LOST_S) when it was not sent or not answered in time, or answered with one of BACKOFF_ERRORS'
    overload errors: Too many open files, 502); its section keeps the last reading with
    err_t / error. The file is written (temp file + rename, one try) in a round that brought a new reading or a
    failure; held open by another process, it is tried again ITEMS_HOLD_S later. GET /api/party_items on the
    sightings port."""
import json
import math
import os
import re
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path

from . import config, logfile, mcp, record, sightings_http, snapshot
from . import atlas as atlas_mod
from . import drinks as drinks_mod
from . import idle as idle_mod
from . import bagwatch as bagwatch_mod
from . import blind as blind_mod
from . import mobtrace
from . import orca as orca_mod
from . import party_items as items_mod
from . import sightings as sightings_mod
from questrate import core as questrate

LOGS = snapshot.ROOT / "logs"
# creatures and NPCs for the mobs, players for the party (their targets, who sees whom): one look, friendly units
# included. The look's filters (kinds, reaction) are global, not per kind: the party's friendly players must come, so
# friendly and neutral NPCs come too and record.py keeps an NPC as a mob only when it is hostile (Supervisor
# 2026-12-08: "每轮 look 加上 npc，只收 reaction=hostile 的"). In a busy town they share the 40 nearest slots.
LOOK_ARGS = {"kinds": ["creature", "player", "npc"], "reaction": list(record.LOOK_REACTIONS), "alive": True,
             "limit": 40}
# the same look in the corpse window (loot+ phase 0, see the module docstring): without alive, the corpses come too
CORPSE_LOOK_ARGS = {k: v for k, v in LOOK_ARGS.items() if k != "alive"}
# the sightings cache (collector/sightings.py): one member a round in turn also looks wider: objects (herbs, ore,
# chests, quest objects), NPCs and corpses. Only the cache uses it; the record (mobs, party) comes from LOOK_ARGS alone.
WIDE_LOOK_ARGS = {"kinds": ["object", "npc", "creature"], "limit": 40}
# the quest givers and the hostile NPCs (see the module docstring): every round the QUEST_PER_ROUND members that went
# longest without one look at the NPCs alone, so the 40 are all NPCs (vendors, trainers, guards, quest givers, hostile
# NPCs ...; no reaction filter) and every quest giver near the member brings its marker for that member. Only the cache
# and the atlas use it.
QUEST_LOOK_ARGS = {"kinds": ["npc"], "limit": 40}
QUEST_PER_ROUND = 2   # with five members each one that does not fight gets an NPC-only look at least every third round
STATUS_FIELDS = ["life", "attacker_details", "map", "zone", "auras", "flying", "transport", "swimming", "breath"]
# flying: on a flight path (taxi); transport: {"on": bool, ...} aboard a ship, zeppelin, tram or elevator;
# swimming: in water; breath: the underwater-breath bar {remaining_sec, max_sec, state draining / recovering}, null
# while it is not shown (decide/trees/breath.py)
MIN_GAP_S = 0.3     # after a round slower than the period, still leave the server this much air
SUMMARY_S = 60.0
DEADLINE_MIN_S = 2.0    # a round waits at most max(DEADLINE_MIN_S, DEADLINE_ROUNDS x poll_s) for the replies
DEADLINE_ROUNDS = 1.5
# Backoff (Supervisor msg_e81509ec6635, 2026-12-09: "采集器看到 'Too many open files' 或 502 时自动退避：轮询放慢到 3 秒，
# 恢复正常 60 秒后回到 1 秒，日志和控制台各记一行"; the backend's sidecar, on the server machine, ran out of file handles
# every few hours, "sidecar transport error (127.0.0.1:8889): Too many open files (os error 24)", then all five were
# "not in world"; 502 Bad Gateway seen too): a round with such an error in any call (or a late read that came back
# with one) starts it, BACKOFF_CLEAR_S after the last one it ends. Supervisor msg_06198deb6b23 ("选 b+c",
# review-mcp-keepalive-20261209 item 1: a 3 s period slowed the five guards in a fight too; item 2: the deadline and
# the record's staleness grew with it): the rounds stay at the configured poll_s, the looks every round; only the
# EXTRA_READS go out in at most one round every BACKOFF_POLL_S, and only while nobody fights (extras_held).
BACKOFF_POLL_S = 3      # the extra reads' period while backing off; the others space their own calls by it (pace_s)
BACKOFF_CLEAR_S = 60.0
BACKOFF_ERRORS = (("open_files", re.compile(r"too many open files|os error 24", re.IGNORECASE)),
                  ("http_502", re.compile(r"HTTP Error 502|502 Bad Gateway", re.IGNORECASE)))
EXTRA_READS = ("status", "wide", "quest", "bags", "qlog", "equip", "skills")   # what the backoff slows (read_one's
# keys); never the look. qlog / equip / skills: the quest_log / equipment / skills reads (loot+ phase 0,
# collector/party_items.py), published in "slowed" only while they are on (slowed)
REQUEST_MAX_S = 120.0   # a corpse request (data/lootplus/corpse_request.json) holds until its file's mtime + this at most
EXTRA_SLACK_S = 0.25    # extras_held: an extra-read round this much short of BACKOFF_POLL_S after the last still counts
ITEMS_LOST_S = 60.0     # a quest_log / equipment / skills read that was not sent or not answered in time: tried again
# min(its period, this) later, not a whole period (review-lootplus-p0-20261209 item 5: skills_s is 6 hours)
ITEMS_HOLD_S = 30.0     # data/party_items.json held open by another process: one try (no sleep), the next this long
# after a failed one, the readings kept in memory meanwhile (review-lootplus-p0-20261209 item 3)


def utc(ts=None):
    ts = time.time() if ts is None else ts
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-4] + "Z"


def where(e, n=3):
    """The last n frames of an exception's traceback, for a round_error log line: ["file.py:12 func", ...]."""
    return [f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in traceback.extract_tb(e.__traceback__)[-n:]]


def timeout_text(deadline_s):
    """The error of a member whose read did not answer in time (the same text while its read goes on, so the state
    log says it once)."""
    return f"timeout: no reply within {deadline_s:g} s"


def full_look(lk):
    """Did this every-round look come back with LOOK_ARGS' limit of units (40: the farther ones were cut)? A failed
    call ({"_error"}) or a reply that is no look: False."""
    ents = lk.get("entities") if isinstance(lk, dict) else None
    return isinstance(ents, list) and len(ents) >= LOOK_ARGS["limit"]



def longmove_port():
    """The long move's port: longmove/config.json "port", else 8772 (review-524fae4 item 7)."""
    try:
        c = json.loads((Path(__file__).resolve().parent.parent / "longmove" / "config.json").read_text(encoding="utf-8"))
        p = c.get("port")
        return p if isinstance(p, int) and not isinstance(p, bool) and 0 < p < 65536 else 8772
    except (OSError, ValueError, AttributeError):
        return 8772

class Collector:
    def __init__(self, config_path=config.CONFIG, snapshot_path=snapshot.SNAPSHOT, log_dir=LOGS,
                 client_factory=None, clock=time.time, sleep=time.sleep, out=print):
        self.config_path = Path(config_path)
        cfg = config.load(self.config_path)
        self.members = cfg["members"]
        self.mcp_config = cfg["mcp_config"]
        self.exclusive_with = cfg["exclusive_with"]
        self.tun = {k: cfg[k] for k in config.TUNABLES}
        self.backoff = None   # backing off: {"since", "why", "last" (the last such error), "rounds", "held"}
        self.extra_t = None   # the last round that sent the extra reads (extras_held)
        self.combat = False   # a member in combat or attacked in the last record: the extra reads as always
        self._cfg_key = self._file_key()
        self.snapshot_path = Path(snapshot_path)
        self.log_dir = Path(log_dir)
        self.log_path = self.log_dir / "collector.jsonl"
        # logs/mobtrace.jsonl: one line per fight round (collector/mobtrace.py), with the live guards' marks of
        # data/marks next to the snapshot (read-only)
        self.trace = mobtrace.Trace(self.log_dir, marks_dir=self.snapshot_path.parent / "marks")
        self.pid_file = self.log_dir / "collector.pid"
        self.stop_file = self.log_dir / "collector.stop"
        self.client_factory = client_factory or (lambda server: mcp.Client(server, self.mcp_config))
        self.clock, self.sleep, self.out = clock, sleep, out
        self.clients = {}
        self.slow = {n: {"tried": 0.0, "failed": False, "ok_t": None, "st": None} for n in self.members}
        self.hidden = set()   # members attacked by a mob nobody sees: status again next round
        self.alive = {}       # member -> alive in its last look: a change reads its status (life) next round
        self.state = {}       # member -> "ok" or the error text, logged when it changes
        self.seq = 0
        self.pool = None
        self.inflight = {}    # member -> (future, round start): a read that missed its round's deadline, still running
        self.deadline_min_s, self.deadline_rounds = DEADLINE_MIN_S, DEADLINE_ROUNDS
        self.sightings_port = cfg["sightings_port"]   # 0: no wide looks, no cache, no page
        # the fixed NPCs kept past the 10 minutes, next to the snapshot (data/atlas.json; collector/atlas.py)
        self.atlas = atlas_mod.Atlas(self.snapshot_path.with_name("atlas.json")) if self.sightings_port else None
        self.sightings = sightings_mod.Sightings(atlas=self.atlas)
        self.wide_turn = 0        # whose turn the wide look is (round robin over the members)
        self.bags = {}            # member -> {"free", "total", "t", "level"}: its last bag read (inventory)
        self.bags_tried = {n: None for n in self.members}   # member -> when its bags were last asked for
        self.bags_turn = 0        # whose turn the bag read is when several are due
        self.fighting = set(self.members)   # in combat, attacked or unread in the last record (all of them before
        # the first record: not known yet): no bag read for them
        self.bags_err = {}        # member -> why its bag reads fail, while they do (its first failure is logged)
        self.quest_tried = {n: None for n in self.members}   # member -> when its NPC-only look was last asked for
        self.quest_round = {}     # member -> the round (self.seq then) of its last NPC-only look
        self.quest_since = {}     # member -> the last round (self.seq) it was skipped for fighting (or unread): its
        # wait counts from there (follow-up review 2026-12-08: one coming back must not push the others to 4-5 rounds)
        self.last_round_ms = 0    # how long the last round took (a slow one: no bag read in the next)
        # small-11 D (osc22 report 2.4: 22:11 had 37-39 rounds a minute with round_ms as always): the minute summary's
        # gap_ms_max (the longest time between two rounds' starts, t0 to t0) and post_ms_avg / _max (a round's time
        # after its reads: the record, the snapshot write, the sightings, the console line, the minute summary)
        self.last_t0 = None       # the last round's start (t0)
        self.read_end = None      # this round's reads ended then (round's now); post_done takes it
        # loot+ phase 0 (module docstring): the corpse window
        self.fight_t = None       # the start (t0) of the last round whose record had a fight sign (record.fight_sign)
        self.crowded = set()      # members whose last corpse look came back full: theirs alternate with alive looks
        self.corpse_last = set()  # members whose every-round look of the last round went without alive
        self.request_path = self.snapshot_path.parent / "lootplus" / "corpse_request.json"   # written by loot+
        self.request = None       # the last good request read {"until", "why", "mtime" (its file's, epoch s)}
        self.request_key = None   # its file's (mtime, size): read again when it changes
        # ... and data/party_items.json (collector/party_items.py)
        self.items_path = self.snapshot_path.with_name("party_items.json")
        self.items = {}           # member -> {"inventory" / "quests" / "equipment" / "skills": its last reading}
        self.items_new = False    # a reading the file does not have yet (written at the round's end)
        self.items_written = None  # when the file was last written
        self.items_hold_t = None  # a write failed (the file held open): no new try before then (ITEMS_HOLD_S)
        self.items_tried = {k: {n: None for n in self.members} for k in items_mod.ORDER}   # read -> member -> asked
        # each quest_log reading -> questrate's hand-in lines (data/questrate/, wow commander msg_b21dfa4eeced)
        qdir = self.snapshot_path.parent / "questrate"
        self.questrate = questrate.Tracker(qdir / "turnins.jsonl", qdir / "state.json")
        self.questrate_err = None
        self.items_lost = set()   # (member, read): its last read was not sent or not answered in time (ITEMS_LOST_S)
        self.items_turn = dict.fromkeys(items_mod.ORDER, 0)   # read (qlog / equip / skills) -> whose turn it is
        self.items_kind = 0       # which read goes first when several reads are due (they take turns)
        self.items_err = {}       # (member, read) -> why its reads of that kind fail, while they do
        self.http = None
        self.last_pos = {}        # member -> pos in the last record (the page's ?near=)
        # wow commander 2026-12-13 msg_67bb4cbac3b0 / msg_de7aeecb0fca: the Orca sessions to tell things to
        # (data/orca_sessions.json next to the snapshot) and the standing-still watch of the five
        self.orca = orca_mod.Registry(self.snapshot_path.with_name("orca_sessions.json"), log=self.log)
        try:
            idle_local = (config.read_raw(self.config_path) or {}).get("idle")
        except (OSError, ValueError):
            idle_local = None
        self.idle = idle_mod.IdleWatch(idle_local, override_path=self.snapshot_path.with_name("idle_config.json"),
                                       members=list(self.members), log=self.log)
        # commander msg_32e795e65d63: bags nearly full, from the bag reads above; one send time with the idle watch
        try:
            bags_local = (config.read_raw(self.config_path) or {}).get("bags_watch")
        except (OSError, ValueError):
            bags_local = None
        self.blind = blind_mod.BlindWatch(list(self.members))   # msg_0e06f5859ea9: how long the party is unseen
        self.bagwatch = bagwatch_mod.BagWatch(bags_local, override_path=self.snapshot_path.with_name("bags_config.json"),
                                              members=list(self.members), log=self.log, gate=self.idle.gate)
        self.last_place = {}      # member -> {"map", "zone"} in the last record (/api/mappct?near=)
        self.sight_errors = 0
        self.stats = self._new_stats()
        self.conn_mark = mcp.conn_counts()   # the MCP connection counts at the last summary (collector/mcp.py)
        self.parent = ParentWatch()   # __main__ sets the app's pid (--parent-pid)

    @property
    def poll_s(self):
        """The period: poll_s from the config, also while backing off (only the extra reads slow down then:
        extras_held), so the wait, the deadline, the record's poll_s (snapshot.is_stale) and the half-period early
        rules are the configured ones."""
        return self.tun["poll_s"]

    @property
    def deadline_s(self):
        """How long one round waits for the members' replies."""
        return max(self.deadline_min_s, self.deadline_rounds * self.poll_s)

    @property
    def status_s(self):
        return self.tun["status_s"]

    @property
    def range_yd(self):
        return self.tun["range_yd"]

    @property
    def bags_s(self):
        return self.tun["bags_s"]

    @property
    def quest_look_s(self):
        return self.tun["quest_look_s"]

    # ---- config, log ------------------------------------------------------------------------------------------
    def _file_key(self):
        keys = []
        for p in config.source_paths(self.config_path):   # config.json and its config.local.json
            try:
                st = p.stat()
                keys.append((st.st_mtime_ns, st.st_size))
            except OSError:
                if p == self.config_path:
                    return None
                keys.append(None)
        return tuple(keys)

    def reload_config(self):
        """Apply a changed poll_s / status_s / range_yd; a config that cannot be read keeps the current values."""
        key = self._file_key()
        if key is None or key == self._cfg_key:
            return
        self._cfg_key = key
        try:
            raw = config.read_raw(self.config_path)
        except (OSError, ValueError) as e:
            self._cfg_key = None  # caught mid-write: read again next time
            self.log({"config_error": f"{type(e).__name__}: {str(e)[:120]}"})
            return
        new = config.tunables(raw, self.tun)
        if new != self.tun:
            self.log({"config": new, "was": self.tun})
            self.tun = new

    def log(self, rec):
        try:   # archived at a day change or past 20 MB, archives kept 30 days (collector/logfile.py)
            logfile.append(self.log_path, json.dumps({"t": utc(), **rec}, ensure_ascii=False, default=str))
        except OSError:
            pass

    @staticmethod
    def _new_stats():
        return {"t0": time.time(), "rounds": 0, "look": 0, "status": 0, "wide": 0, "bags": 0, "bags_failed": 0,
                "quest": 0, "look_full": {}, "look_full_npcs_max": 0,
                "look_failed": {}, "status_failed": 0, "write_failed": 0, "errors": 0, "timeouts": 0, "ms": [],
                "backoff_rounds": 0, "held_rounds": 0,
                "items": 0, "items_failed": 0, "items_write_failed": 0, "window_rounds": 0, "corpse_looks": 0,
                "corpse_full": 0, "gap_ms_max": None, "post_ms": [], "mobtrace": 0, "mobtrace_failed": 0}

    def count_full(self, looks):
        """The every-round looks that came back with LOOK_ARGS' limit of units (40: farther ones were cut, a party
        member among them would miss from seen_by): per member this minute (look_full), and the most NPCs that are no
        mobs (friendly / neutral: they take slots since the look asks for NPCs, 2026-12-08) in one of them
        (look_full_npcs_max). Only counts: a reply that is no look is skipped."""
        st, limit = self.stats, LOOK_ARGS["limit"]
        for n, lk in looks.items():
            ents = lk.get("entities") if isinstance(lk, dict) else None   # a failed call: {"_error"}, no entities
            if not isinstance(ents, list) or len(ents) < limit:
                continue
            st["look_full"][n] = st["look_full"].get(n, 0) + 1
            npcs = sum(1 for e in ents if isinstance(e, dict) and e.get("kind") == "npc" and not record.is_mob(e))
            st["look_full_npcs_max"] = max(st["look_full_npcs_max"], npcs)

    # ---- one round ----------------------------------------------------------------------------------------------
    def status_due(self, now):
        due = []
        for n, s in self.slow.items():
            if (s["ok_t"] is None or s["failed"] or n in self.hidden
                    or now - s["tried"] >= self.status_s - self.poll_s / 2):  # half a period early still counts
                due.append(n)
        return due

    def bags_due(self, now, busy=(), skip=()):
        """The member whose bags this round reads, or None: bags_s since its last try (or never tried), not
        fighting (self.fighting), not busy with a read still running, not in skip (the round's wide-look member and
        the members of its NPC-only looks: a fourth call in a row); several due: in turn. None after a round slower
        than half the deadline (review 2026-12-07: a slow inventory makes the member's whole read miss the deadline,
        look and all)."""
        if not self.bags_s or self.last_round_ms > self.deadline_s * 500:
            return None
        names = list(self.members)
        for k in range(len(names)):
            n = names[(self.bags_turn + k) % len(names)]
            t = self.bags_tried.get(n)
            if n in self.fighting or n in busy or n in skip:
                continue
            if t is not None and now - t < self.bags_s - self.poll_s / 2:
                continue
            self.bags_turn = (self.bags_turn + k + 1) % len(names)
            return n
        return None

    def quest_due(self, now, busy=(), skip=(), next_wide=None):
        """The members whose NPC-only look (QUEST_LOOK_ARGS) this round sends, at most QUEST_PER_ROUND, the ones that
        waited the most rounds first: quest_look_s since their last try (half a period early still counts), not
        fighting (self.fighting: in combat, attacked or unread in the last record), not busy with a read still running,
        not in skip (the round's wide-look member: a fourth call in a row). A member's wait counts in rounds (a slow
        round must not reorder them) from the later of its last NPC-only look (self.quest_round) and the last round it
        was skipped for fighting (self.quest_since, kept here), so one that comes back from a fight does not take the
        place of those that walked on (follow-up review 2026-12-08: they waited 4-5 rounds then); next round's
        wide-look member (next_wide), which cannot have one then, goes before those that waited as long. Never asked
        before all others; equal waits in member order. [] with quest_look_s 0 or without the sightings cache
        (sightings_port 0: nobody would read it). No slow-round skip (the wide look has none either): it is the early
        warning for hostile NPCs."""
        if not self.quest_look_s or not self.sightings_port:
            return []
        due = []
        for n in self.members:
            t = self.quest_tried.get(n)
            if n in self.fighting:
                if self.seq:           # before the first record nobody is known to fight
                    self.quest_since[n] = self.seq
                continue
            if n in busy or n in skip:
                continue
            if t is not None and now - t < self.quest_look_s - self.poll_s / 2:
                continue
            due.append(n)

        def waited_since(n):
            """The round n's wait began in; -inf: never asked (first). Next round's wide-look member goes before
            the others that waited as long (half a round: never before one that waited longer)."""
            since = max(self.quest_round.get(n, -math.inf), self.quest_since.get(n, -math.inf))
            return since - 0.5 if n == next_wide else since

        due.sort(key=waited_since)     # stable: equal waits in member order
        return due[:QUEST_PER_ROUND]

    def bags_level(self, free):
        return "low" if free <= self.tun["bags_low_free"] else "ok"

    def learn_bags(self, name, reply, t0, why=None):
        """An inventory reply -> self.bags[name]; a level change is logged. A read without slot counts (an error,
        no reply in time: why, not in the world) keeps the last reading, counts in bags_failed, and the first of a
        run of them is logged; the next good read is logged too (recovered). Its items go to data/party_items.json
        (the inventory section; a failed read: err_t / error there)."""
        free, total = (reply.get("slots_free"), reply.get("slots_total")) if isinstance(reply, dict) else (None, None)
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (free, total)):
            self.stats["bags_failed"] += 1
            if isinstance(reply, dict) and reply.get("_error"):
                text = reply["_error"]
            else:
                text = (why or "no reply") if reply is None else "no slots_free / slots_total in the reply"
            if name not in self.bags_err:
                self.log({"member": name, "bags_error": str(text)[:200], "again_s": self.bags_s})
            self.bags_err[name] = text
            self.items_failed(name, "inventory", t0, text)   # data/party_items.json: err_t / error (design 4)
            return
        recovered = self.bags_err.pop(name, None) is not None
        level = self.bags_level(free)
        was = (self.bags.get(name) or {}).get("level")
        # the drinks it carries (collector/drinks.py; 2026-12-08, the mage drinks and conjures from these: Supervisor
        # msg_d1a875f0464e "法师回蓝"); None when the reply lists no items
        # and each drink's item id and stacks (the water hand-off, docs/design-water-handoff-20261208.md)
        self.bags[name] = {"free": free, "total": total, "t": t0, "level": level, "drinks": drinks_mod.counts(reply),
                           "drink_stacks": drinks_mod.stacks(reply)}
        self.put_items(name, "inventory", items_mod.inventory(reply, t0))   # the same reply: data/party_items.json
        if (level != was and (was is not None or level == "low")) or recovered:
            line = {"member": name, "bags": level, "free": free, "total": total, "low_free": self.tun["bags_low_free"]}
            if recovered:
                line["recovered"] = True
            self.log(line)

    def bags_view(self, name, now):
        """A member's last bag read for the record and /api/bags; level by the threshold now (bags_low_free may
        have changed since the read; the log line for that change comes at the next read); drinks {name: count} and
        drink_stacks {name: {id, stacks}} of that read (collector/drinks.py), None when it listed no items."""
        b = self.bags.get(name)
        return None if b is None else {"free": b["free"], "total": b["total"], "level": self.bags_level(b["free"]),
                                       "age_s": round(now - b["t"], 1), "drinks": b.get("drinks"),
                                       "drink_stacks": b.get("drink_stacks")}

    def bags_state(self):
        """GET /api/bags: every member's last bag read."""
        now = self.clock()
        return {"ok": True, "every_s": self.bags_s, "low_free": self.tun["bags_low_free"],
                "members": {n: self.bags_view(n, now) for n in self.members}}

    # ---- loot+ phase 0: the corpse window, data/party_items.json --------------------------------------------------
    def corpse_request(self, t0):
        """loot+'s request to open the corpse window (data/lootplus/corpse_request.json, written by loot+ alone:
        {"until": epoch s, "why": text}; review-lootplus-design-20261209, Supervisor) -> (until, why) while it holds,
        else None. It holds until its until, at most REQUEST_MAX_S after the file's modification time (design 3.6;
        review-lootplus-p0-20261209 item 8: an until far off, or a request read only after the fight, ends there too,
        and a collector restart gives it no new 120 s); a rewrite of the file (a new mtime) is a new request. A missing
        file, or one that is no JSON object with a finite number until, is none. Read again only when the file changed
        (mtime, size); one caught mid-replace (PermissionError) keeps the last reading and is read again next round."""
        try:
            st = self.request_path.stat()
        except OSError:
            self.request = self.request_key = None
            return None
        key = (st.st_mtime_ns, st.st_size)
        if key != self.request_key:
            try:
                raw = json.loads(self.request_path.read_text(encoding="utf-8"))
            except PermissionError:
                raw, key = None, None
            except (OSError, ValueError):
                raw = None
            if key is not None:
                self.request_key = key
                until = raw.get("until") if isinstance(raw, dict) else None
                ok = isinstance(until, (int, float)) and not isinstance(until, bool) and math.isfinite(until)
                self.request = {"until": float(until), "why": str(raw.get("why") or "")[:200],
                                "mtime": st.st_mtime_ns / 1e9} if ok else None
        r = self.request
        if r is None:
            return None
        until = min(r["until"], r["mtime"] + REQUEST_MAX_S)
        return (until, r["why"]) if until > t0 else None

    def window_state(self, t0):
        """The corpse window for the round starting at t0 (module docstring): None while it is closed, else {"until":
        when it closes, "by": ["fight"] (loot_window_s since the last record with a fight sign) and / or ["request"]
        (loot+'s corpse_request), "why": the request's text or None, "corpse": the members whose every-round look goes
        without alive this round, "alternating": the members whose last corpse look came back full (theirs go with
        alive this round, without it the next)}. Open only with loot_window_s on and the whole party out of the fight
        (self.fighting empty: in combat, attacked or unread in the last record; everyone before the first record). A
        closed window forgets who alternates: every new window starts with corpse looks for all."""
        w = self.tun["loot_window_s"]
        by, until, why = [], None, None
        if w and not self.fighting:
            if self.fight_t is not None and t0 - self.fight_t <= w:
                by, until = ["fight"], self.fight_t + w
            req = self.corpse_request(t0)
            if req is not None:
                by.append("request")
                until, why = max(until or req[0], req[0]), req[1]
        if not by:
            self.crowded.clear()
            return None
        held = {n for n in self.crowded if n in self.corpse_last}
        return {"until": round(until, 3), "by": by, "why": why, "corpse": [n for n in self.members if n not in held],
                "alternating": sorted(self.crowded)}

    def window_after(self, sent, looks, body, t0):
        """After a round: each member whose look went without alive (sent) and came back with LOOK_ARGS' limit
        alternates from now on, one whose look came back short of it is back to a corpse look every round (per member,
        review-lootplus-design-20261209 item 12); a record with a fight sign restarts the window's time from this
        round's t0 (the window itself is closed while anyone fights: self.fighting)."""
        for n in sent:
            if full_look(looks.get(n)):
                self.crowded.add(n)
                self.stats["corpse_full"] += 1
            else:
                self.crowded.discard(n)
        self.stats["corpse_looks"] += len(sent)
        self.corpse_last = set(sent)
        if record.fight_sign(body):
            self.fight_t = t0

    @property
    def items_every(self):
        """{"bags_s", "quests_s", "equip_s", "skills_s"}: how often each section of data/party_items.json is read."""
        return {"bags_s": self.bags_s, **{period: self.tun[period] for _, period, _ in items_mod.READS.values()}}

    def items_due(self, now, busy=(), skip=()):
        """(member, key) of the quest_log / equipment / skills read (key qlog / equip / skills) this round sends, or
        None: at most one a round. By the bag read's rules (bags_due): its period (quests_s / equip_s / skills_s, 0 =
        never) since that member's last try of it (half a period early counts; never tried: due; a try that was not
        sent or not answered in time: min(period, ITEMS_LOST_S) since it, self.items_lost), not fighting
        (self.fighting), not busy with a read still running, not in skip (the members that have an extra read this
        round already: one a member at most), none after a round slower than half the deadline. Several members due:
        in turn (per read, like bags_turn); several reads due: they take turns too (qlog, equip, skills)."""
        if self.last_round_ms > self.deadline_s * 500:
            return None
        names = list(self.members)
        keys = items_mod.ORDER
        for j in range(len(keys)):
            k = (self.items_kind + j) % len(keys)
            key = keys[k]
            every = self.tun[items_mod.READS[key][1]]
            if not every:
                continue
            tried, turn = self.items_tried[key], self.items_turn[key]
            for i in range(len(names)):
                n = names[(turn + i) % len(names)]
                if n in self.fighting or n in busy or n in skip:
                    continue
                t = tried.get(n)
                wait_s = min(every, ITEMS_LOST_S) if (n, key) in self.items_lost else every
                if t is not None and now - t < wait_s - self.poll_s / 2:
                    continue
                self.items_turn[key] = (turn + i + 1) % len(names)
                self.items_kind = (k + 1) % len(keys)
                return n, key
        return None

    def put_items(self, name, section, value):
        """A new reading of one section of a member's data/party_items.json; the file is written at the round's end.
        The member's dict is replaced, not changed (the HTTP threads read it)."""
        self.items[name] = {**self.items.get(name, {}), section: value}
        self.items_new = True

    def items_failed(self, name, section, t0, text):
        """A failed read of one section (design section 4, review-lootplus-p0-20261209 item 4): its last reading
        stays, t unchanged (t None: never read), and err_t (the round's start) / error say that it fails now; the
        file is written with it. The next good read replaces the section (no err_t / error)."""
        old = self.items.get(name, {}).get(section) or {"t": None}
        self.put_items(name, section, {**old, "err_t": round(t0, 3), "error": str(text)[:200]})

    def learn_items(self, name, key, reply, t0, why=None):
        """A quest_log / equipment / skills reply (read_one's key qlog / equip / skills) -> that section of the
        member's data/party_items.json. A reply that cannot be used (an error, not the tool's list; or none: not sent,
        an earlier call failed, or no reply in time: why) keeps the last reading (items_failed: err_t / error in the
        file), counts in items_failed, and the first of a run of them is logged with when it is tried again: its
        period later, or min(period, ITEMS_LOST_S) when there was no reply or the reply was one of BACKOFF_ERRORS'
        overload errors (self.items_lost); the next good read is
        logged too (recovered). Never a failed member for an answered error; a read that timed out makes the member's
        whole read a timeout (one call chain, one deadline), as any slow call does."""
        tool, period, section = items_mod.READS[key]
        value = items_mod.PARSE[key](reply, t0)
        if value is None:
            self.stats["items_failed"] += 1
            if isinstance(reply, dict) and reply.get("_error"):
                text = reply["_error"]
            else:
                text = (why or "no reply") if reply is None else f"no usable {tool} reply"
            soon = reply is None or any(rx.search(str(text)) for _w, rx in BACKOFF_ERRORS)
            if soon:              # no reply, or the backend out of breath (Too many open files, 502): not the read's
                self.items_lost.add((name, key))   # fault, so min(period, ITEMS_LOST_S) later (Supervisor
            else:                                  # msg_5289e755c625: review-lootplus-p0-followup-20261209 item 2)
                self.items_lost.discard((name, key))
            again = min(self.tun[period], ITEMS_LOST_S) if soon else self.tun[period]
            if (name, key) not in self.items_err:
                self.log({"member": name, "items_error": str(text)[:200], "read": tool, "again_s": again})
            self.items_err[(name, key)] = text
            self.items_failed(name, section, t0, text)
            return
        self.items_lost.discard((name, key))
        if self.items_err.pop((name, key), None) is not None:
            self.log({"member": name, "items": tool, "recovered": True})
        self.put_items(name, section, value)
        if key == "qlog":
            self.note_quests(name, value, t0)

    def note_quests(self, name, value, t0):
        """questrate (wow commander 2026-12-13 msg_b21dfa4eeced): a quest that was complete in the member's last
        reading and is gone from this one was handed in -> data/questrate/turnins.jsonl (questrate/core.py). With
        the member's last good status (xp). A failure is logged once per kind of error and never stops the round."""
        try:
            for x in self.questrate.note(name, value, (self.slow.get(name) or {}).get("st"), t0):
                self.log({"member": name, "questrate": x["event"], "quest": x["quest"], "title": x["title"]})
            self.questrate_err = None
        except Exception as e:  # noqa: BLE001
            text = f"{type(e).__name__}: {str(e)[:160]}"
            if text != self.questrate_err:
                self.log({"member": name, "questrate_error": text})
            self.questrate_err = text

    def write_items(self, now):
        """data/party_items.json when a reading came this round (items_new): one try, no sleep (snapshot.write
        tries=1); a write that fails (the file held open by another process: Windows refuses the replace) keeps the
        readings in memory (GET /api/party_items has them) and is tried again ITEMS_HOLD_S later, not every round
        (review-lootplus-p0-20261209 item 3: six sleeping tries made every round 0.635 s longer)."""
        if not self.items_new or (self.items_hold_t is not None and now < self.items_hold_t):
            return
        doc = items_mod.document(self.members, self.items, now, utc(now), self.items_every)
        if snapshot.write(doc, self.items_path, tries=1):
            self.items_new = False
            self.items_written = round(now, 3)
            self.items_hold_t = None
        else:
            self.stats["items_write_failed"] += 1
            self.items_hold_t = now + ITEMS_HOLD_S

    def items_state(self):
        """GET /api/party_items: what data/party_items.json has, each section with its age_s."""
        return items_mod.view(self.members, self.items, self.clock(), self.items_every, self.items_written)

    def slowed(self):
        """What the backoff holds back now (backoff_state "slowed"): EXTRA_READS, the quest_log / equipment / skills
        reads only while their period is on (with them off the backoff reads as it did before loot+)."""
        off = {key for key, (_, period, _) in items_mod.READS.items() if not self.tun[period]}
        return [k for k in EXTRA_READS if k not in off]

    def read_one(self, name, with_status, with_wide=False, with_bags=False, with_quest=False, with_items=None,
                 corpses=False):
        """-> (name, {"look": reply, "status": reply or None, "wide": the wide look or None, "quest": the NPC-only
        look or None, "bags": the inventory or None, "qlog" / "equip" / "skills": the quest_log / equipment / skills
        reply when with_items names that key, else None, "read_ts": when the look reply arrived}); a failed call gives
        {"_error": text}. corpses: the look goes without alive (CORPSE_LOOK_ARGS, the corpse window). Runs in a pool
        thread; a dropped session is ended in the background (discard)."""
        out = {"look": None, "status": None, "wide": None, "quest": None, "bags": None,
               **dict.fromkeys(items_mod.ORDER), "read_ts": None}
        client = self.clients.get(name)
        if client is None:
            try:
                client = self.clients[name] = self.client_factory(self.members[name]["server"])
            except Exception as e:  # noqa: BLE001  config missing or server down: tried again next round
                err = {"_error": f"connect: {type(e).__name__}: {str(e)[:160]}"}
                return name, {"look": err, "status": err if with_status else None, "wide": None, "read_ts": None}
        calls = ([("look", "look", CORPSE_LOOK_ARGS if corpses else LOOK_ARGS)]
                 + ([("status", "status", {"fields": STATUS_FIELDS})] if with_status else [])
                 + ([("wide", "look", WIDE_LOOK_ARGS)] if with_wide else [])
                 + ([("quest", "look", QUEST_LOOK_ARGS)] if with_quest else [])
                 + ([("bags", "inventory", {})] if with_bags else [])
                 + ([(with_items, items_mod.READS[with_items][0], {})] if with_items else []))
        for key, tool, args in calls:
            try:
                out[key] = client.call(tool, **args)
                if key == "look":
                    out["read_ts"] = self.clock()
            except mcp.ToolError as e:
                out[key] = {"_error": str(e)[:200]}
            except Exception as e:  # noqa: BLE001  a dropped session: a new one next round
                out[key] = {"_error": f"{type(e).__name__}: {str(e)[:160]}"}
                if self.clients.get(name) is client:
                    self.clients.pop(name, None)
                mcp.discard(client)
                if key == "look" and with_status:
                    out["status"] = {"_error": "not read: look failed"}
                break
        return name, out

    def round(self):
        """One round: send every member that has no read still running its look (and status when due), wait until
        the deadline, write the record with what came back. ts = the round's start."""
        self.reload_config()
        if self.pool is None:
            self.pool = ThreadPoolExecutor(max_workers=len(self.members))
        t0 = self.clock()
        if self.last_t0 is not None:
            gap = round((t0 - self.last_t0) * 1000)
            self.stats["gap_ms_max"] = max(gap, self.stats["gap_ms_max"] or 0)
        self.last_t0, self.read_end = t0, None
        deadline = self.deadline_s
        held = self.extras_held(t0)     # backing off, nobody fights, an extra-read round less than 3 s ago: looks only
        due = [] if held else self.status_due(t0)
        late = timeout_text(deadline)
        names = list(self.members)
        wide = names[self.wide_turn % len(names)] if self.sightings_port and names and not held else None
        if not held:
            self.wide_turn += 1
        next_wide = names[self.wide_turn % len(names)] if self.sightings_port and names else None
        running = {n for n, b in self.inflight.items() if not b[0].done()}
        # the extra reads but status (the wide look, the NPC-only looks, the bag read, the quest_log / equipment /
        # skills read) share one skip set: one a member a round at most (review-lootplus-design-20261209 item 9), given
        # in this order: the wide look (its turn), the NPC-only looks (the longest waits), the bag read (bags_due),
        # the quest_log / equipment / skills read (items_due); each skips the members the ones before took. None of
        # them while the backoff holds the extra reads (held).
        quest = [] if held else self.quest_due(t0, running, skip=(wide,), next_wide=next_wide)
        bag = None if held else self.bags_due(t0, running, skip=(wide, *quest))
        if bag is None and quest and len(self.members) <= 1 + len(quest):
            # the wide look and the NPC-only looks take everyone (a party of two or three): a bag read that is due
            # goes first for one of them, its NPC-only look waits a round (with five members someone is always left)
            bag = self.bags_due(t0, running, skip=(wide,))
            quest = [n for n in quest if n != bag]
        item = None if held else self.items_due(t0, running, skip=(wide, *quest, bag))
        if item is None and quest and len(self.members) <= 1 + len(quest) + (bag is not None):
            # nobody left again: as the bag read, a due one goes first for one of the NPC-only lookers
            item = self.items_due(t0, running, skip=(wide, bag))
            quest = [n for n in quest if item is None or n != item[0]]
        item_member, item_key = item or (None, None)
        win = self.window_state(t0)     # the corpse window: whose every-round look goes without alive this round
        corpse = set(win["corpse"]) if win else set()
        if not held:
            self.extra_t = t0
        if self.backoff is not None:
            self.stats["backoff_rounds"] += 1
            if held:
                self.stats["held_rounds"] += 1
                self.backoff["held"] += 1
        res, futs, waiting, ended = {}, {}, {}, {}
        for n in self.members:
            busy = self.inflight.get(n)
            if busy is not None and not busy[0].done():
                waiting[n] = busy[1]        # its last read is still running: no second call to that server
                continue
            if busy is not None:            # a late read that ended: dropped (this round reads it again), but its
                try:                        # "Too many open files" / 502 still backs off (review item 3)
                    ended[n] = busy[0].result()[1]
                except Exception:  # noqa: BLE001  read_one catches its calls
                    pass
            self.inflight.pop(n, None)      # a late reply is dropped: this round reads it again
            futs[n] = self.pool.submit(self.read_one, n, n in due, n == wide, n == bag, n in quest,
                                       item_key if n == item_member else None, n in corpse)
        sent = {n for n in corpse if n in futs}   # whose every-round look went without alive
        if bag in futs:
            self.bags_tried[bag] = t0
            self.stats["bags"] += 1
        if item_member in futs:
            self.items_tried[item_key][item_member] = t0
            self.stats["items"] += 1
        for n in quest:
            if n in futs:
                self.quest_tried[n] = t0
                self.quest_round[n] = self.seq
                self.stats["quest"] += 1
        wait(list(futs.values()), timeout=deadline)
        for n, f in futs.items():
            if f.done():
                try:
                    res[n] = f.result()[1]
                except Exception as e:  # noqa: BLE001  read_one catches its calls; this is a bug, not the game
                    err = {"_error": f"{type(e).__name__}: {str(e)[:160]}"}
                    res[n] = {"look": err, "status": err, "wide": None, "quest": None, "bags": None,
                              **dict.fromkeys(items_mod.ORDER), "read_ts": None}
            else:
                self.inflight[n] = (f, t0)
                waiting[n] = t0
        for n in waiting:
            res[n] = {"look": {"_error": late}, "status": {"_error": late}, "wide": None, "quest": None, "bags": None,
                      **dict.fromkeys(items_mod.ORDER), "read_ts": None}
        if bag in res:
            lk = res[bag].get("look")
            why = lk["_error"] if isinstance(lk, dict) and lk.get("_error") else "not read: an earlier call failed"
            self.learn_bags(bag, res[bag].get("bags"), t0, why=why)
        if item_member in res:
            lk = res[item_member].get("look")
            why = lk["_error"] if isinstance(lk, dict) and lk.get("_error") else "not read: an earlier call failed"
            self.learn_items(item_member, item_key, res[item_member].get(item_key), t0, why=why)
        now = self.clock()
        self.read_end = now
        self.update_backoff(now, self.backoff_hits(res), self.backoff_hits(ended))
        asked = [n for n in due if n in futs]   # status requested this round (a busy member was not asked)
        for n in asked:
            s, st = self.slow[n], res[n]["status"]
            s["tried"] = t0
            if isinstance(st, dict) and "_error" not in st:
                s.update(failed=False, ok_t=t0, st=st)
            else:
                s["failed"] = True
                self.stats["status_failed"] += 1
        looks = {n: res[n]["look"] for n in self.members}
        statuses = {n: s["st"] for n, s in self.slow.items()}
        ages = {n: (t0 - s["ok_t"]) if s["ok_t"] is not None else None for n, s in self.slow.items()}  # ts - age = read
        read_ts = {n: res[n]["read_ts"] for n in self.members}
        kept = getattr(self, "neutral_kept", None)
        if kept is None:
            kept = self.neutral_kept = {}       # neutral NPC id -> the last round it was on a member in combat
        for k in [k for k, t in kept.items() if t0 - t > record.NEUTRAL_KEEP_S]:
            del kept[k]
        body = record.build_record(self.members, looks, statuses, ages, self.range_yd, keep_s=2 * self.poll_s + 1.0,
                                   read_ts=read_ts, keep_npcs=set(kept), corpses=sent if win else None)
        if self.tun["loot_window_s"]:
            # loot+ phase 0 on (review-lootplus-p0-20261209 items 2 and 7): every record says, for each member,
            # whether its look viewed the corpses this round (corpse_view: false while the window is closed; a record
            # without the key is a collector before loot+ or loot_window_s 0, design 3.6) and whether it came back
            # with LOOK_ARGS' limit (look_full: farther units were cut, this record's mobs may miss some)
            for n, m in body["members"].items():
                m.setdefault("corpse_view", False)
                m["look_full"] = full_look(looks.get(n))
        if win:
            self.stats["window_rounds"] += 1
        self.window_after(sent, looks, body, t0)
        for k in record.neutral_on_party(body):
            kept[k] = t0
        for n, m in body["members"].items():
            if m["alive"] is None:
                continue
            if n in self.alive and self.alive[n] != m["alive"]:
                self.slow[n]["tried"] = 0.0  # died or came back: read its life next round, not status_s later
                self.log({"member": n, "life": "revived" if m["alive"] else "died"})
            self.alive[n] = m["alive"]
        self.hidden = {n for n, m in body["members"].items() if any(not a["seen"] for a in m["attackers"])}
        self.fighting = {n for n, m in body["members"].items()
                         if not m.get("ok") or m.get("combat") or m.get("attacked")}   # unread: may be fighting
        # the backoff's "nobody fights": a member read this round in combat or attacked (an unread one does not count:
        # its own reads fail, and those errors are what the backoff is for)
        self.combat = any(m.get("ok") and (m.get("combat") or m.get("attacked")) for m in body["members"].values())
        for n, m in body["members"].items():
            m["bags"] = self.bags_view(n, t0)
        self.seq += 1
        # status_s: how often a member's status is read from now on (max(status_s, BACKOFF_POLL_S) while the backoff
        # holds the extra reads back; status_age_s tells each one's real age)
        status_s = max(self.status_s, BACKOFF_POLL_S) if self.backoff is not None and not self.combat else self.status_s
        rec = {"schema": record.SCHEMA, "seq": self.seq, "time": utc(t0), "ts": round(t0, 3), "pid": os.getpid(),
               "written_ts": round(now, 3), "poll_s": self.poll_s, "status_s": status_s, "range_yd": self.range_yd,
               "round_ms": round((now - t0) * 1000), "deadline_s": deadline, "status_read": asked,
               "waiting": {n: round(now - t, 1) for n, t in waiting.items()}, "backoff": self.backoff_state(), **body}
        if win:   # only while the window is open (corpse_view / look_full: in every record while loot_window_s > 0)
            rec["loot_window"] = {k: win[k] for k in ("until", "by", "why", "alternating")}
        self.last_round_ms = rec["round_ms"]
        self.blind_round(rec, t0)
        if not snapshot.write(rec, self.snapshot_path):
            self.stats["write_failed"] += 1
        self.write_items(now)
        self.trace_round(rec)
        self._count(rec, len(futs), len(asked), len(waiting))
        self.count_full(looks)
        self.stats["wide"] += sum(1 for n in futs if n == wide)
        self.feed_sightings(t0, res, body, sent)
        return rec

    def blind_round(self, rec, now):
        """msg_0e06f5859ea9: the record's blind_s and each member's last_ok_s (collector/blind.py); a spell's begin /
        end logged ({"blind": ...}: the console's key event 守护看不到人), its "tell" sent to the sessions that take
        "blind". Never breaks the round."""
        try:
            fields, events = self.blind.feed(rec.get("members"), now)
            rec["blind_s"] = fields["blind_s"]
            for n, v in fields["last_ok_s"].items():
                if isinstance((rec.get("members") or {}).get(n), dict):
                    rec["members"][n]["last_ok_s"] = v
            for ev in events:
                if ev["blind"] == "tell":
                    sent = self.orca.notify("blind", blind_mod.BlindWatch.text(ev), subject="守护看不到人")
                    ev = dict(ev, sent_to=sent.get("to"), dropped=sent.get("dropped") or None)
                self.log(ev)
        except Exception as e:  # noqa: BLE001
            self.log({"blind_error": f"{type(e).__name__}: {str(e)[:160]}"})

    def trace_round(self, rec):
        """The mob target trace's line of a fight round (collector/mobtrace.py), after the snapshot: counted for the
        minute summary (mobtrace / mobtrace_failed). Never raises, never touches the record."""
        try:
            done = self.trace.write(rec)
        except Exception as e:  # noqa: BLE001  Trace.write catches everything; this is a last guard
            self.trace.error, done = f"{type(e).__name__}: {str(e)[:160]}", False
        if done is True:
            self.stats["mobtrace"] += 1
        elif done is False:
            self.stats["mobtrace_failed"] += 1

    def mobtrace_summary(self):
        """The minute summary's {"mobtrace": {"lines", "failed", "error" (the last one)}}; {} in a minute without a
        fight round."""
        st = self.stats
        if not st["mobtrace"] and not st["mobtrace_failed"]:
            return {}
        out = {"lines": st["mobtrace"], "failed": st["mobtrace_failed"]}
        if st["mobtrace_failed"] and self.trace.error:
            out["error"] = self.trace.error
        return {"mobtrace": out}

    def feed_sightings(self, t0, res, body, corpse_looks=()):
        """This round's looks into the sightings cache (collector/sightings.py). Never breaks the round: an error is
        logged (the 1st, 10th and every 60th) and the record is written anyway. An every-round look of the corpse
        window (corpse_looks) goes in without its corpses (record.alive_only): the cache gets what it got before
        loot+, corpses from the wide look only (review-lootplus-design-20261209 item 12: five viewers' can would
        take turns on one corpse)."""
        if not self.sightings_port:
            return
        try:
            looks = []
            for n, r in res.items():
                looks.append((n, record.alive_only(r.get("look")) if n in corpse_looks else r.get("look")))
                for key in ("wide", "quest"):   # the wide look; the NPC-only look (quest givers' markers)
                    if r.get(key) is not None:
                        looks.append((n, r[key]))
            places = {n: {"map": m.get("map"), "zone": m.get("zone")} for n, m in body["members"].items()}
            self.last_pos = {n: m.get("pos") for n, m in body["members"].items() if m.get("pos")}
            self.last_place = places   # map and status zone in the last record (/api/mappct?near=)
            self.sightings.add_round(t0, looks, places)
        except Exception as e:  # noqa: BLE001  the cache is a view; the party's eyes come first
            self.sight_errors += 1
            if self.sight_errors in (1, 10) or self.sight_errors % 60 == 0:
                self.log({"sightings_error": f"{type(e).__name__}: {str(e)[:200]}", "count": self.sight_errors,
                          "at": where(e)})

    def idle_tick(self, rec, now=None):
        """The standing-still watch's round (collector/idle.py): an alert goes to the sessions that take "idle"
        (collector/orca.py) and into the log ({"idle": "alert"}: the console's key event). Never breaks the loop."""
        try:
            alert = self.idle.feed(rec, self.clock() if now is None else now, state=self.idle_state)
            if not alert:
                return None
            sent = self.orca.notify("idle", alert["text"], subject="角色静止")
            if not sent.get("to"):
                self.idle.gate.release(alert["gate_prev"])   # it reached nobody: the next alert need not wait
            self.log({"idle": "alert", "members": [{k: x.get(k) for k in ("name", "pos", "zone", "still_s")}
                                                   for x in alert["members"]],
                      "state": alert["state"], "sent_to": sent.get("to"), "dropped": sent.get("dropped") or None})
            return alert
        except Exception as e:  # noqa: BLE001
            self.log({"idle_error": f"{type(e).__name__}: {str(e)[:160]}"})
            return None

    def bags_tick(self, rec, now=None):
        """The bag watch's round (collector/bagwatch.py): an alert goes to the sessions that take "bags" and into
        the log ({"bags_watch": "alert"}: the console's key event). After idle_tick: they share one send time."""
        try:
            alert = self.bagwatch.feed(rec, self.clock() if now is None else now, bags_s=self.bags_s,
                                       gap=self.idle.config()["min_gap_s"])
            if not alert:
                return None
            full = any(x["level"] == "full" for x in alert["members"])
            sent = self.orca.notify("bags", alert["text"], subject="包裹已满" if full else "包裹快满")
            if not sent.get("to"):
                self.bagwatch.gate.release(alert["gate_prev"])
            self.log({"bags_watch": "alert", "members": [{k: x.get(k) for k in ("name", "level", "free", "total",
                                                                                 "low_free", "pos", "zone")}
                                                          for x in alert["members"]],
                      "sent_to": sent.get("to"), "dropped": sent.get("dropped") or None})
            return alert
        except Exception as e:  # noqa: BLE001
            self.log({"bags_watch_error": f"{type(e).__name__}: {str(e)[:160]}"})
            return None

    def idle_state(self):
        """An idle alert's state: module 2's travel state, the long move's phase (127.0.0.1:8772, 1 s), grind running."""
        st = {}
        try:
            p = self.party_state()
            st["travel"] = (p.get("travel") or {}).get("state") if p.get("ok") else None
        except Exception:  # noqa: BLE001
            st["travel"] = None
        try:
            import urllib.request
            with urllib.request.urlopen(f"http://127.0.0.1:{longmove_port()}/api/longmove?brief=1", timeout=1.0) as r:
                st["longmove"] = json.loads(r.read().decode("utf-8")).get("phase")
        except Exception:  # noqa: BLE001
            st["longmove"] = None
        try:
            pid = int((self.log_dir / "grind.pid").read_text().split()[0])
            st["grind"] = pid_alive(pid)
        except (OSError, ValueError, IndexError):
            st["grind"] = False
        return st

    def party_state(self):
        """/api/party (2026-12-06, add-only): module 2's travel hold and retreat as it last wrote them for the guards
        (data/guards/<member>.json next to the snapshot; the five files carry the same judgement, the newest one is
        read). retreat.routes is cut to how many points each member has left to walk; pause_moves: the guards walk
        the party back now, agents should not move_to them."""
        files = sorted((self.snapshot_path.parent / "guards").glob("*.json"), key=lambda p: p.stat().st_mtime,
                       reverse=True)
        info = snapshot.read(files[0]) if files else None
        if not isinstance(info, dict):
            return {"ok": False, "error": "no guard file yet (module 2 not running?)"}
        ret = dict(info.get("retreat") or {})
        ret["routes"] = {n: len(r) for n, r in (ret.get("routes") or {}).items()}
        ts = info.get("ts")
        return {"ok": True, "time": info.get("time"), "age_s": round(time.time() - ts, 1) if ts else None,
                "main": (info.get("main") or {}).get("name"), "travel": info.get("travel") or {}, "retreat": ret,
                "pause_moves": bool(ret.get("on"))}

    def start_sightings_http(self):
        """The sightings page / API on 127.0.0.1:sightings_port; a port that is taken is logged, the collector runs on."""
        self.orca.start()        # its sender thread (collector/orca.py); also without the HTTP side (review-524fae4 item 6)
        if not self.sightings_port:
            return None
        try:
            self.http = sightings_http.start(self.sightings, self.sightings_port, where=lambda m: self.last_pos.get(m),
                                             map_of=lambda m: (self.last_place.get(m) or {}).get("map"),
                                             zone_of=lambda m: (self.last_place.get(m) or {}).get("zone"),
                                             party=self.party_state, bags=self.bags_state, members=list(self.members),
                                             party_items=self.items_state, orca=self.orca, idle=self.idle,
                                             bagwatch=self.bagwatch)
        except OSError as e:
            self.http = None
            self.log({"sightings_http_error": f"{type(e).__name__}: {str(e)[:160]}", "port": self.sightings_port})
        if self.atlas is not None:
            self.atlas.start()   # its writer thread: data/atlas.json when something changed
        return self.http

    def _count(self, rec, looks, statuses, waiting):
        st = self.stats
        st["rounds"] += 1
        st["look"] += looks
        st["status"] += statuses
        st["timeouts"] += waiting
        st["ms"].append(rec["round_ms"])
        for n, m in rec["members"].items():
            now_state = "ok" if m["ok"] else str(m["error"])[:80]
            if not m["ok"]:
                st["look_failed"][n] = st["look_failed"].get(n, 0) + 1
            if self.state.get(n) != now_state:
                if n in self.state or now_state != "ok":
                    self.log({"member": n, "state": now_state})
                self.state[n] = now_state

    # ---- backoff -------------------------------------------------------------------------------------------------
    @staticmethod
    def backoff_hits(res):
        """The round's call errors that say the backend is out of breath (BACKOFF_ERRORS: its sidecar out of file
        handles, an HTTP 502), in member order: [(why, member, call, error text)]. A late member's "timeout" is none."""
        out = []
        for n, r in res.items():
            for key in ("look", *EXTRA_READS):
                v = r.get(key) if isinstance(r, dict) else None
                err = v.get("_error") if isinstance(v, dict) else None
                if isinstance(err, str):
                    why = next((w for w, rx in BACKOFF_ERRORS if rx.search(err)), None)
                    if why:
                        out.append((why, n, key, err))
        return out

    def extras_held(self, t0):
        """Does this round read the looks only? While backing off and nobody fights (self.combat: a member in combat
        or attacked in the last record), the extra reads (EXTRA_READS) go out in at most one round every
        BACKOFF_POLL_S (EXTRA_SLACK_S early counts: rounds start a little late): the rounds between hold them (1 s
        rounds: every third; 2 s: every second, 4 s apart; 3 s or slower: every round). Never the looks."""
        if self.backoff is None or self.combat or self.extra_t is None:
            return False
        return t0 - self.extra_t < BACKOFF_POLL_S - EXTRA_SLACK_S

    def update_backoff(self, now, hits, late=()):
        """After a round: the first such error (of this round's calls, then of the late reads that ended since the
        last round) starts the backoff, every later one keeps it, BACKOFF_CLEAR_S after the last one it ends. One
        log line when it starts {"backoff": "start", "why", "extra_s", "slowed", ...; "late": true when a late read
        brought it}, one when it ends {"backoff": "end", "after_s", "error_rounds", "held_rounds", ...}."""
        b = self.backoff
        hits = list(hits) + list(late)
        if hits:
            if b is None:
                why, n, key, err = hits[0]
                self.backoff = {"since": now, "why": why, "last": now, "rounds": 1, "held": 0}
                self.log({"backoff": "start", "why": why, "poll_s": self.poll_s, "extra_s": BACKOFF_POLL_S,
                          "slowed": self.slowed(), "combat": self.combat, "configured_s": self.tun["poll_s"],
                          "clear_s": BACKOFF_CLEAR_S, "member": n, "call": key, "error": str(err)[:200],
                          "errors": len(hits), **({"late": True} if len(hits) == len(late) else {})})
            else:
                b["last"] = now
                b["rounds"] += 1
        elif b is not None and now - b["last"] >= BACKOFF_CLEAR_S:
            self.backoff = None
            self.log({"backoff": "end", "after_s": round(now - b["since"], 1), "poll_s": self.poll_s,
                      "error_rounds": b["rounds"], "held_rounds": b["held"], "clear_s": BACKOFF_CLEAR_S})

    def backoff_state(self):
        """The backoff as every record publishes it ("backoff", Supervisor msg_c559a8784f0f: one backoff state for
        every module, the long move spaces its own game calls by it): None, or {"on": True, "since" (epoch s, like
        ts), "why" (open_files / http_502: the first error's), "poll_s" (the round's period: the configured one),
        "configured_s", "pace_s" (BACKOFF_POLL_S: how far apart the others space their own calls to one member),
        "extra_s" (BACKOFF_POLL_S: the extra reads at most once that often), "slowed" (what is slowed now:
        EXTRA_READS, [] while somebody fights), "combat", "clear_s", "last" (the last such error: it ends clear_s
        after it at the earliest), "error_rounds", "held_rounds" (rounds that read the looks only)}. In the snapshot
        because everyone already reads it every round and its own age tells whether the collector still runs: a
        stale record (snapshot.is_stale) says nothing, so a stopped collector leaves no backoff behind."""
        b = self.backoff
        if b is None:
            return None
        return {"on": True, "since": round(b["since"], 3), "why": b.get("why"), "poll_s": self.poll_s,
                "configured_s": self.tun["poll_s"], "pace_s": BACKOFF_POLL_S, "extra_s": BACKOFF_POLL_S,
                "slowed": [] if self.combat else self.slowed(), "combat": self.combat, "clear_s": BACKOFF_CLEAR_S,
                "last": round(b["last"], 3), "error_rounds": b["rounds"], "held_rounds": b.get("held", 0)}

    def summary(self, force=False):
        st = self.stats
        secs = time.time() - st["t0"]
        if not st["rounds"] or (not force and secs < SUMMARY_S):
            return
        ms = st["ms"] or [0]
        post = st["post_ms"]
        conn_now = mcp.conn_counts()   # this process's MCP requests and new connections (collector/mcp.py keep-alive)
        conn, self.conn_mark = mcp.conn_summary(conn_now, self.conn_mark), conn_now
        self.log({"summary": {"seconds": round(secs), "rounds": st["rounds"], **self.tun,
                              "calls_per_s": round((st["look"] + st["status"] + st["wide"] + st["bags"] + st["quest"]
                                                    + st["items"]) / max(secs, 1), 2),
                              "look": st["look"], "status": st["status"], "wide_look": st["wide"], "bags": st["bags"],
                              "quest_look": st["quest"],
                              "look_full": st["look_full"], "look_full_npcs_max": st["look_full_npcs_max"],
                              "bags_failed": st["bags_failed"],
                              "sightings": len(self.sightings.items), "look_failed": st["look_failed"],
                              "status_failed": st["status_failed"], "write_failed": st["write_failed"],
                              "timeouts": st["timeouts"],
                              "errors": st["errors"], "round_ms_avg": round(sum(ms) / len(ms)), "round_ms_max": max(ms),
                              **({"gap_ms_max": st["gap_ms_max"]} if st["gap_ms_max"] is not None else {}),
                              **({"post_ms_avg": round(sum(post) / len(post)), "post_ms_max": max(post)} if post
                                 else {}),
                              **({"mcp_conn": conn} if conn else {}), **self.backoff_summary(),
                              **self.lootplus_summary(), **self.mobtrace_summary()}})
        self.stats = self._new_stats()

    def post_done(self):
        """small-11 D: the round just run, from the end of its reads (round's now) to here (run calls this after the
        console line and the minute summary, before the wait for the next round) -> this minute's post_ms; nothing
        for a round that failed before its reads ended. The round whose summary was written counts in the next
        minute."""
        if self.read_end is not None:
            self.stats["post_ms"].append(round((self.clock() - self.read_end) * 1000))
            self.read_end = None

    def lootplus_summary(self):
        """The minute summary's loot+ phase 0 counts, only when there were any: "items" {"reads" (quest_log /
        equipment / skills this minute), "failed", "write_failed" (data/party_items.json)}; "loot_window" {"rounds"
        (rounds with the corpse window open), "corpse_looks" (members' every-round looks that went without alive in
        them), "full" (of those, looks that came back with 40: that member's next one went with alive)}."""
        st, out = self.stats, {}
        if st["items"] or st["items_failed"] or st["items_write_failed"]:
            out["items"] = {"reads": st["items"], "failed": st["items_failed"], "write_failed": st["items_write_failed"]}
        if st["window_rounds"]:
            out["loot_window"] = {"rounds": st["window_rounds"], "corpse_looks": st["corpse_looks"],
                                  "full": st["corpse_full"]}
        return out

    def backoff_summary(self):
        """The minute summary's "backoff" (review item 7: it showed only "60 s 60 rounds"): {"rounds" this minute in
        the backoff, "held_rounds" of them that read the looks only, "extra_s", "since_s" (how long the one still on
        has lasted; null when it ended within the minute)}; nothing when no round of the minute was in one."""
        st, b = self.stats, self.backoff
        if not st["backoff_rounds"]:
            return {}
        return {"backoff": {"rounds": st["backoff_rounds"], "held_rounds": st["held_rounds"], "extra_s": BACKOFF_POLL_S,
                            "since_s": round(self.clock() - b["since"], 1) if b is not None else None}}

    # ---- the loop ----------------------------------------------------------------------------------------------
    def wait_next(self, started):
        """Sleep until one period after the round started, in short steps (a stop file or a new period applies at
        once); a round slower than the period still leaves MIN_GAP_S before the next one."""
        end = max(started + self.poll_s, self.clock() + MIN_GAP_S)
        while self.clock() < end and not stopping(self):
            self.sleep(max(0.0, min(end - self.clock(), 0.25)))
            period = self.poll_s
            self.reload_config()
            if self.poll_s != period:
                end = max(started + self.poll_s, self.clock() + MIN_GAP_S)

    def run(self, rounds=0, quiet=False):
        """Run until the stop file appears, the parent (--parent-pid) is gone, Ctrl+C, or `rounds` rounds
        (0 = no limit)."""
        self.stop_file.unlink(missing_ok=True)
        http = self.start_sightings_http()
        self.log({"started": True, **self.tun, "members": list(self.members), "snapshot": str(self.snapshot_path),
                  "status_fields": STATUS_FIELDS, "deadline_s": self.deadline_s, "pid": os.getpid(),
                  "parent_pid": self.parent.pid or None,
                  "sightings": (f"http://127.0.0.1:{self.sightings_port}/" if http else None),
                  **({"atlas": self.atlas.stats()} if self.atlas is not None else {})})
        n = 0
        try:
            while not stopping(self):
                started = self.clock()
                try:
                    rec = self.round()
                    if not quiet:
                        self._print(line(rec))
                    self.idle_tick(rec)
                    self.bags_tick(rec)
                except Exception as e:  # noqa: BLE001  one bad round must not stop the party's eyes
                    self.stats["errors"] += 1
                    if self.stats["errors"] in (1, 10) or self.stats["errors"] % 60 == 0:
                        self.log({"round_error": f"{type(e).__name__}: {str(e)[:200]}", "count": self.stats["errors"],
                                  "at": where(e)})
                n += 1
                self.summary()
                self.post_done()
                if rounds and n >= rounds:
                    break
                self.wait_next(started)
        except KeyboardInterrupt:
            self.log({"interrupted": True})
        finally:
            self.summary(force=True)
            self.close()
            self.log({"stopped": True, "rounds": n})
        return 0

    def close(self):
        self.orca.close()
        if self.http is not None:
            try:
                self.http.shutdown()
                self.http.server_close()
            except Exception:  # noqa: BLE001  exiting anyway
                pass
            self.http = None
        if self.atlas is not None:
            try:
                self.atlas.close()   # the last changes to data/atlas.json
            except Exception:  # noqa: BLE001  exiting anyway
                pass
        if self.pool is not None:
            self.pool.shutdown(wait=True)
            self.pool = None
        for c in list(self.clients.values()):
            close = getattr(c, "close", None)
            if close:
                close()
        self.clients.clear()

    def _print(self, text):
        try:
            self.out(text)
        except (UnicodeEncodeError, OSError):
            pass


def line(rec):
    """One console line per round: who is attacked, how many mobs, who failed."""
    ms = rec["members"]
    hit = ", ".join(f"{n} x{len(m['attackers'])}" for n, m in ms.items() if m["attacked"])
    parts = [f"#{rec['seq']} {rec['time'][11:19]}", f"{len(rec['ok'])}/{len(ms)} ok", f"mobs {len(rec['mobs'])}",
             f"attacked: {hit or '-'}"]
    if rec["failed"]:
        parts.append("failed: " + ", ".join(f"{n}({ms[n]['error']})" for n in rec["failed"]))
    parts.append(f"{rec['round_ms']} ms")
    return " | ".join(parts)


# ---- processes -----------------------------------------------------------------------------------------------------
def pid_alive(pid):
    """True if process `pid` is running. Never signals it (on Windows os.kill(pid, 0) would terminate it)."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.get_last_error() == 5  # access denied: it exists
        try:
            code = ctypes.c_uint32()
            if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
                return True
            return code.value == 259  # STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def running_pid(pid_file):
    """The pid in a pid file ("<pid> ...") when that process is alive and is not this one, else None. The old
    teamfight team lock (.lock: "<holder pid> <utc> <mode>") reads the same way."""
    try:
        pid = int(Path(pid_file).read_text(encoding="utf-8").split()[0])
    except (OSError, ValueError, IndexError):
        return None
    return pid if pid != os.getpid() and pid_alive(pid) else None


def others_running(paths):
    """[(path, pid)] of the pid / lock files in `paths` (collector/config.json exclusive_with: the old teamfight
    poller, guards and team lock) whose process runs."""
    out = []
    for p in paths or []:
        pid = running_pid(p)
        if pid:
            out.append((str(p), pid))
    return out


def _k32():
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k32.WaitForSingleObject.restype = ctypes.c_uint32
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    return ctypes, k32


SYNCHRONIZE = 0x00100000
WAIT_OBJECT_0, WAIT_TIMEOUT = 0x0, 0x102


def open_process(pid):
    """Windows: a handle that can wait on process `pid`, or None (no such process, access denied, not Windows).
    While the handle is open the system does not give this pid to another process."""
    if os.name != "nt" or pid <= 0:
        return None
    try:
        _, k32 = _k32()
        return k32.OpenProcess(SYNCHRONIZE | 0x1000, False, pid) or None  # | PROCESS_QUERY_LIMITED_INFORMATION
    except (OSError, AttributeError):
        return None


def handle_alive(h):
    """True while the process behind an open_process() handle runs; None when the wait itself failed."""
    try:
        _, k32 = _k32()
        r = k32.WaitForSingleObject(h, 0)
    except (OSError, AttributeError):
        return None
    if r == WAIT_TIMEOUT:
        return True
    if r == WAIT_OBJECT_0:
        return False
    return None


class ParentWatch:
    """--parent-pid: heal-guard-app starts every module as its child, and a child must not outlive the app
    (user rule). check() is True once that process has exited; it asks the system at most every `every_s`
    seconds. With no parent pid it is never True.

    Windows (infra review item 10): the watch opens a handle to the parent when it is made (the module's start) and
    keeps it, then asks that handle. An open handle keeps the pid from being reused, so a new process that happens
    to get the app's pid cannot make a module believe its app is still there. When the handle cannot be opened
    (access denied) it falls back to asking whether the pid runs."""

    def __init__(self, pid=0, alive=None, every_s=1.0):
        self.pid = int(pid or 0)
        self.every_s = every_s
        self.t = None
        self.gone = False
        self.handle = None
        if alive is None and self.pid:
            self.handle = open_process(self.pid)   # None: asked by pid (pid_alive) instead
        self.alive = alive or self._alive

    def _alive(self, pid):
        if self.handle is not None:
            a = handle_alive(self.handle)
            if a is not None:
                return a
        return pid_alive(pid)

    def check(self, now=None):
        if not self.pid or self.gone:
            return self.gone
        now = time.monotonic() if now is None else now
        if self.t is not None and now - self.t < self.every_s:
            return False
        self.t = now
        self.gone = not self.alive(self.pid)
        return self.gone


def stopping(runner):
    """True when a module loop must end: its stop file is there, or its parent (runner.parent) is gone; the
    second is logged once as {"exit": "parent_gone"}."""
    if runner.stop_file.exists():
        return True
    was = runner.parent.gone
    if runner.parent.check():
        if not was:
            runner.log({"exit": "parent_gone", "parent_pid": runner.parent.pid})
        return True
    return False
