"""A fake world for the runner tests (not a test module): five members walking at 7 yd/s toward their last move_to,
corpses with each member's can, mobs, module 2's travel / retreat, the collector's backoff (Live's pace), and a fake
Live with call_once / call_now / pace_wait / record / view as longmove.live.Live has them. A fake guard (follow=True)
sends Owenheal / Owenfrost after the main by decide/trees/shared.b_follow's distances (5 yd, 10 yd, 3 s) and writes
its follow actions to logs/decide_<m>.jsonl, as the real guards do."""
import json
import math
import tempfile
from pathlib import Path

from longmove.live import Deferred, GameError
from lootplus import runner

MEMBERS = ("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade")
T0 = 1_796_000_000.0
FOLLOW_MAX_YD, FOLLOW_RESEND_YD, REFOLLOW_S = 5.0, 10.0, 3.0   # decide/trees/shared.py b_follow


def d3(a, b):
    return math.dist([float(v or 0) for v in a[:3]], [float(v or 0) for v in b[:3]])


class World:
    def __init__(self, root=None, positions=None):
        self.root = Path(root or tempfile.mkdtemp(prefix="lootplus-world-"))
        self.t, self.m = T0, 100.0
        self.pos = {n: list(p) for n, p in (positions or {"Owentank": (0, 0, 0), "Owenlight": (2, 0, 0),
                                                          "Owenheal": (-3, 0, 0), "Owenfrost": (-3, 2, 0),
                                                          "Owenblade": (1, 2, 0)}).items()}
        self.target = {n: None for n in MEMBERS}
        self.following = {n: None for n in MEMBERS}
        self.life = {n: "alive" for n in MEMBERS}
        self.combat, self.attacked = set(), set()
        self.auras = {n: [] for n in MEMBERS}
        self.maps = {n: 0 for n in MEMBERS}
        self.corpses = {}
        self.mobs = []
        self.travel, self.retreat, self.main = "idle", False, "Owentank"
        self.corpse_view = {n: True for n in MEMBERS}   # None: no key (an old collector)
        self.look_full = {}
        # an "age_s" set here stays as it is; Owentank (the main) 14: his usable 10 (free - 4, Supervisor
        # msg_33068adefa11) as the others' 10, so a test's equal room is equal under the main's 4 kept slots too
        self.bags = {n: {"free": 14 if n == "Owentank" else 10, "total": 54} for n in MEMBERS}
        self.bag_read = {n: T0 - 10.0 for n in MEMBERS}   # else age_s grows as the collector's does
        self.backoff = None                              # pace_s while the collector backs off
        self.view_ok, self.rec_ok = True, True
        self.unread = set()
        self.call_s = 0.0                                # how long each fake call takes (the tick's budget)
        self.speed = {n: 7.0 for n in MEMBERS}            # yd/s
        self.guard_follow = False
        self.follow_log = []
        self.still_since = {n: self.t for n in MEMBERS}
        self.items = {}                                  # item_info replies
        self.assign_fail = {}                            # player -> error text
        self.replies = {}                                # (member, tool) -> [replies / exceptions], popped
        self.inv_items = {}                              # member -> what his inventory read answers (else empty bags)
        self.quest_logs = {}                             # member -> his quest_log reply (else no quests)
        self.sightings = []
        self.can_stays = False                           # True: a loot takes nobody out of can (a server that
        #                                                  keeps showing it; review-lootplus-1b-fixround low 3)
        (self.root / "logs").mkdir(parents=True, exist_ok=True)

    # --- the world
    def corpse(self, cid, pos, can=MEMBERS, entry=100, name="Bluegill Forager", owner=None, loot=None, after=(),
               rank="normal", level=20):
        """loot: {member: loot reply}; after: who still sees can once the first loot is done (their own share); level:
        the record's (None: the look gave none)."""
        self.corpses[cid] = {"id": cid, "entry": entry, "name": name, "pos": list(pos), "can": set(can),
                             "looted": set(), "loot": dict(loot or {}), "after": set(after), "owner": owner,
                             "rank": rank, "level": level, "first_done": False}
        return self.corpses[cid]

    def advance(self, dt=1.0):
        """Everyone walks dt at 7 yd/s toward his move_to target (or the main he follows)."""
        for n in MEMBERS:
            tgt = self.target[n]
            if self.following[n]:
                tgt = self.pos[self.following[n]]
                if d3(self.pos[n], tgt) <= 2.0:
                    tgt = None
            if tgt is None:
                continue
            d = d3(self.pos[n], tgt)
            step = self.speed[n] * dt
            if d <= step:
                self.pos[n] = [float(v) for v in tgt[:3]]
                if not self.following[n]:
                    self.target[n] = None
            else:
                f = step / d
                self.pos[n] = [self.pos[n][i] + (tgt[i] - self.pos[n][i]) * f for i in range(3)]
            self.still_since[n] = self.t + dt
        self.t += dt
        self.m += dt
        if self.guard_follow:
            self._guards()

    def _guards(self):
        """shared.b_follow: > 10 yd from the main, or > 5 yd and standing 3 s: follow (a logged action)."""
        main = self.main
        for n in ("Owenheal", "Owenfrost"):
            if n == main or self.following[n]:
                continue
            d = d3(self.pos[n], self.pos[main])
            moving = self.target[n] is not None
            if d > FOLLOW_RESEND_YD or (d > FOLLOW_MAX_YD and not moving and self.t - self.still_since[n] >= REFOLLOW_S):
                self.following[n], self.target[n] = main, None
                self.follow_log.append((self.t, n))
                self.log_action(n, "follow")

    def log_action(self, n, do):
        with (self.root / "logs" / f"decide_{n}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": runner.utc(self.t), "action": {"do": do}, "by": f"{n}/B_out_of_combat"}) + "\n")

    def record(self):
        if not self.rec_ok:
            return None
        members = {}
        for n in MEMBERS:
            if n in self.unread:
                members[n] = {"ok": False, "error": "timeout", "pos": None, "life": None}
                continue
            m = {"ok": True, "pos": [round(v, 3) for v in self.pos[n]], "map": self.maps[n], "life": self.life[n],
                 "alive": self.life[n] == "alive", "combat": n in self.combat, "attacked": n in self.attacked,
                 "attackers": [], "auras": [{"name": a} for a in self.auras[n]], "flying": False,
                 "transport": False, "bags": dict({"age_s": round(self.t - self.bag_read[n], 1)}, **self.bags[n]),
                 "level": 25}
            if self.corpse_view.get(n) is not None:
                m["corpse_view"] = self.corpse_view[n]
            if self.look_full.get(n):
                m["look_full"] = True
            members[n] = m
        corpses = []
        for c in self.corpses.values():
            seen = sorted(n for n in MEMBERS if self.corpse_view.get(n) and n not in self.unread
                          and d3(self.pos[n], c["pos"]) <= 40)
            if not seen:
                continue
            corpses.append({"id": c["id"], "entry": c["entry"], "name": c["name"], "pos": list(c["pos"]), "map": 0,
                            "level": c["level"], "rank": c["rank"], "loot_owner": c["owner"],
                            "can": sorted(n for n in seen if n in c["can"]),
                            "looted": sorted(n for n in seen if n in c["looted"]), "seen_by": seen})
        ok = [n for n in MEMBERS if n not in self.unread]
        return {"ts": self.t, "poll_s": 1, "members": members, "mobs": [dict(x) for x in self.mobs],
                "corpses": corpses, "backoff": {"on": True, "pace_s": self.backoff} if self.backoff else None,
                "ok": ok, "failed": [n for n in MEMBERS if n in self.unread]}

    def view(self):
        if not self.view_ok:
            return None
        rec = self.record() or {"members": {}}
        return {"ts": self.t, "members": {n: {"pos": m.get("pos"), "life": m.get("life"), "map": m.get("map"),
                                              "combat": bool(m.get("combat")), "attacked": bool(m.get("attacked")),
                                              "drinking": False} for n, m in rec["members"].items()},
                "mobs": [], "main": self.main, "travel": self.travel, "retreat": self.retreat, "retreat_why": None}

    def handle(self, m, tool, a):
        q = self.replies.get((m, tool))
        if q:
            r = q.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        if tool == "move_to":
            self.target[m] = [a["x"], a["y"], a.get("z", 0)]
            self.following[m] = None
            return {"ok": True}
        if tool == "loot":
            c = self.corpses.get(a["target"])
            if c is None:
                raise GameError("loot: no such corpse")
            if d3(self.pos[m], c["pos"]) > 5.0:
                raise GameError("loot: you are not next to it")
            reply = c["loot"].get(m) or {"gold": 0, "items": [], "remaining": []}
            c["looted"].add(m)
            if self.can_stays:
                c["first_done"] = True
                return reply
            c["can"].discard(m)
            if not c["first_done"]:
                c["first_done"] = True
                c["can"] = set(c["after"]) - {m}
            return reply
        if tool == "item_info":
            if a["item"] in self.items:
                return self.items[a["item"]]
            raise GameError("item_info: unknown item")
        if tool == "loot_assign":
            if a["player"] in self.assign_fail:
                raise GameError(f"loot_assign: {self.assign_fail[a['player']]}")
            return {"ok": True, "item": a["item"], "to": a["player"]}
        if tool == "inventory":                          # his bags as the record has them, inv_items in them
            b = self.bags[m]
            return {"slots_free": b["free"], "slots_total": b["total"],
                    "items": [dict(x) for x in self.inv_items.get(m, [])],
                    "containers": [{"container": c, "id": 5573, "size": 8} for c in ("bag1", "bag2", "bag3", "bag4")]}
        if tool == "quest_log":
            return self.quest_logs.get(m, {"quests": []})
        return {"ok": True}


class FakeLive:
    """longmove.live.Live's surface for loot+: never sleeps; call_once raises Deferred when the pace is not due."""

    def __init__(self, world):
        self.w = world
        self.sent_t = {}
        self.calls, self.now_calls = [], []
        self.once_limits = []                         # call_now_once's limit_s, one per send
        self.reads = 0
        self.locked = set()
        self.members = {n: f"wow_{n.lower()}" for n in MEMBERS}

    def mono(self):
        return self.w.m

    def backoff(self):
        return {"on": True, "pace_s": self.w.backoff} if self.w.backoff else {"on": False}

    def pace_wait(self, m):
        last = self.sent_t.get(m)
        if not self.w.backoff or last is None:
            return 0.0
        return max(0.0, last + self.w.backoff - self.mono())

    def record(self):
        self.reads += 1
        return self.w.record()

    def view(self):
        self.reads += 1
        return self.w.view()

    def _get(self, path, **q):
        return {"items": list(self.w.sightings)}

    def call_once(self, m, tool, **a):
        if m in self.locked:
            raise Deferred(m, tool, "lock")
        wt = self.pace_wait(m)
        if wt > 0:
            raise Deferred(m, tool, "pace", wt)
        old = self.sent_t.get(m)
        self.sent_t[m] = self.mono()
        self.calls.append((round(self.w.t - T0, 2), m, tool, dict(a)))
        self.w.m += self.w.call_s
        try:
            return self.w.handle(m, tool, a)
        except Deferred:
            self.calls.pop()                          # a scripted Deferred: as Live, nothing was sent, no mark
            self.sent_t[m] = old
            raise

    def call_now(self, m, tool, **a):
        self.sent_t[m] = self.mono()
        self.now_calls.append((round(self.w.t - T0, 2), m, tool, dict(a)))
        return self.w.handle(m, tool, a)

    def call_now_once(self, m, tool, limit_s=None, **a):
        """Live.call_now_once: never paced, sent once (a scripted exception is raised as it comes, never sent again);
        each send takes call_s of the monotonic clock, as call_once's."""
        self.sent_t[m] = self.mono()
        self.now_calls.append((round(self.w.t - T0, 2), m, tool, dict(a)))
        self.once_limits.append(limit_s)
        self.w.m += self.w.call_s
        return self.w.handle(m, tool, a)


def make(cfg=None, positions=None, items=None, **kw):
    """-> (world, live, looter) with lootplus/config.json in the world's temp root."""
    w = World(positions=positions)
    c = {"mode": "live", "auto": True, "parts": {"loot": "live", "clear": "dryrun", "gear": "dryrun"}}
    c.update(cfg or {})
    path = w.root / "lootplus.json"
    path.write_text(json.dumps(c), encoding="utf-8")
    live = FakeLive(w)
    from lootplus.tests.support import ITEMS, PROFILES
    lp = runner.Looter(live, kw.pop("walker", None), cfg_path=path, root=w.root, clock=lambda: w.t,
                       mono=lambda: w.m, items=ITEMS if items is None else items, profiles=PROFILES,
                       drops=kw.pop("drops", {}))
    return w, live, lp


def set_cfg(w, lp, **c):
    """Rewrite the config file (a later mtime / size: the next tick reads it)."""
    path = lp.cfg_path
    d = json.loads(path.read_text(encoding="utf-8"))
    d.update(c)
    path.write_text(json.dumps(d), encoding="utf-8")
    lp.cfg_key = None                                    # read again at the next tick (as a changed mtime would)


def lines(lp, kind=None):
    p = lp.log_path
    out = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []
    return [x for x in out if kind is None or x["loot"] == kind]


def step(w, lp, n=1, dt=1.0):
    for _ in range(n):
        w.advance(dt)
        lp.tick()


def calm(w, lp, s=6):
    """A fight, then s seconds of calm (an automatic run may start once calm_s is over)."""
    w.combat.add("Owentank")
    step(w, lp)
    w.combat.discard("Owentank")
    step(w, lp, s)
