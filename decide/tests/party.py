"""Test helper (not a test module): the five real guards on one shared marks directory, one module-2 pipeline and a
fake game per character, so cross-character timing shows: a mark one guard writes is read by the others only on a
later pass, a cast can be refused for the global cooldown, a move can make the walker advance (or not).

Taken over from the review's C:\\Users\\Administrator\\AppData\\Local\\Temp\\review_trees\\party_sim.py (2026-12-04)
and used by test_party.py. Never reads the live decide/config.json (settings.of is patched)."""
import math
import tempfile
from pathlib import Path
from unittest import mock

from collector import mcp
from common import config as common_config
from common.pipeline import Pipeline
from decide import marks, runner, skills
from decide.execute import Executor
from decide.tests.spellbooks import PALADIN, ROGUE, WARRIOR
from decide.tests.test_healer import PRIEST
from decide.tests.test_mage import MAGE
from decide.trees import CAST_TIME, TREES

IDS = {"Owentank": "2136", "Owenlight": "2135", "Owenheal": "2137", "Owenfrost": "2138", "Owenblade": "2139"}
BOOKS = {"Owentank": WARRIOR, "Owenlight": PALADIN, "Owenheal": PRIEST, "Owenfrost": MAGE, "Owenblade": ROGUE}
POWER = {"Owentank": ("rage", 400, 1000), "Owenblade": ("energy", 100, 100)}
SPELL = {n: {s["name"]: s["id"] for s in b["spells"]} for n, b in BOOKS.items()}   # name -> top-rank-ish id


class Game:
    """Fake MCP server. gcd_s > 0: a cast within gcd_s of the last accepted one fails like the real server ("spell
    not ready (on cooldown)"). fail: {(tool, spell id) or tool: error}. lines: what the next `events` call answers
    (then empty, the queue is consumed)."""

    def __init__(self, book, clock, gcd_s=0.0, advance=None):
        self.book, self.clock, self.gcd_s = book, clock, gcd_s
        self.calls, self.fail, self.last_cast = [], {}, -1e9
        self.lines = []
        self.advance = advance   # called after every game call: the clock moves on as a real call takes ~90 ms

    def client(self, server):
        game = self

        class C:
            def call(self, tool, **args):
                try:
                    return self._call(tool, **args)
                finally:
                    if game.advance and tool != "spellbook":
                        game.advance()

            def _call(self, tool, **args):
                game.calls.append((round(game.clock(), 1), tool, args))
                if tool == "spellbook":
                    return game.book
                err = game.fail.get((tool, args.get("spell"))) or game.fail.get(tool)
                if err:
                    raise mcp.ToolError(f"{tool}: {err}")
                if tool == "events":
                    out, game.lines = list(game.lines), []
                    return {"events": out}
                if tool == "cast" and game.gcd_s and game.clock() - game.last_cast < game.gcd_s:
                    raise mcp.ToolError("cast: ERR spell not ready (on cooldown)")
                if tool == "cast":
                    game.last_cast = game.clock()
                return f"OK queued {tool}"

            def close(self):
                pass
        return C()

    def acts(self):
        """The calls that act (not the spellbook or events reads)."""
        return [c for c in self.calls if c[1] not in ("spellbook", "events")]

    def reads(self):
        """How many events calls were made."""
        return sum(1 for c in self.calls if c[1] == "events")


def mem(name, hp=100, pos=(0.0, 0.0, 0.0), combat=False, attackers=(), target=None, alive=True, ok=True,
        auras=(), seen_by=None, mana_pct=90):
    if not ok:
        return {"server": "x", "id": IDS[name], "ok": False, "error": "timeout", "attackers": [], "attacked": None,
                "seen_by": [], "target": None}
    t, cur, mx = POWER.get(name, ("mana", mana_pct * 10, 1000))
    return {"server": "x", "id": IDS[name], "ok": True, "error": None, "level": 22, "map": 0, "zone": "Z",
            "pos": [float(v) for v in pos], "hp": {"cur": hp * 4, "max": 400, "pct": hp},
            "power": {"type": t, "cur": cur, "max": mx, "pct": round(100 * cur / mx)},
            "alive": alive, "life": "alive" if alive else "dead", "combat": combat, "attacked": bool(attackers),
            "attackers": [{"id": a, "name": "Mob " + a, "seen": True} for a in attackers],
            "auras": [{"name": a, "type": "buff", "remaining_sec": 290} if isinstance(a, str) else a for a in auras],
            "status_age_s": 0.2, "target": {"id": target, "name": "Mob " + target} if target else None,
            "seen_by": seen_by, "hostile_aoe": []}


def mob(mid, pos, attacking=None, hp=100, reaction="hostile", cast=None, facing=0.0):
    t = {"id": IDS[attacking], "name": attacking} if attacking else None
    return {"id": mid, "name": "Mob " + mid, "level": 22, "rank": "normal", "reaction": reaction,
            "pos": [float(v) for v in pos], "hp_pct": hp, "target": t, "attacking": attacking, "cast": cast,
            "facing": facing, "distance": 5.0, "nearest": "Owentank", "seen_by": {n: 5.0 for n in IDS}}


BUFFS = {"Owentank": ["Blessing of Might"], "Owenheal": ["Blessing of Wisdom"],
         "Owenlight": [{"name": "Devotion Aura", "type": "buff", "remaining_sec": None}, "Blessing of Might",
                       {"name": "Seal of Righteousness", "type": "buff", "remaining_sec": 25}],
         "Owenfrost": ["Blessing of Wisdom"], "Owenblade": ["Blessing of Might"]}


class Party:
    """party = {name: collected member}; mobs = [collected mob]; round() runs each guard once on the same record (in
    `order`), executes its action and advances the clock. walkers: {name: yd a round} makes a member's accepted moves
    advance it toward the destination (0: it stays where it is, a stuck walk)."""

    def __init__(self, who=tuple(IDS), gcd_s=0.0, call_dt=0.0):
        self.tmp = Path(tempfile.mkdtemp())
        self.now = [1000.0]
        self.seq = 0
        self.call_dt = call_dt   # > 0: every game call moves the clock on this much (a real call takes ~90 ms)
        # the trees' tests lay their trail points out exactly (walked(), walk-ins 5 yd a round): every point counts here,
        # also one that comes back near an older one; how module 2 spaces the points it records (10 yd, 5 yd up / down)
        # and drops an out-and-back is tested in common/tests/test_common.py
        # each member's own trail back (retreat_one_route 0): the guards' retreat scenarios here are laid out on their
        # own trails; common/tests/test_retreat.py covers the one-route way back (the default since 2026-12-12)
        self.pipe = Pipeline({**common_config.defaults(), "trail_same_yd": 2.0, "trail_return_yd": 0.0,
                              "retreat_one_route": 0})
        self.guards, self.games = {}, {}
        self.walkers, self.dest = {}, {}
        for n in who:
            g = Game(BOOKS[n], lambda: self.now[0], gcd_s,
                     advance=(lambda: self.now.__setitem__(0, self.now[0] + self.call_dt)) if call_dt else None)
            ex = Executor("x", client_factory=g.client, clock=lambda: self.now[0], party_ids=IDS.values())
            ex.load_spellbook()
            sk, err = skills.load(n)
            if not err:
                ex.allowed = set(skills.enabled(sk))
                ex.type_restricted = set(skills.type_restricted(sk))   # as python -m decide does
                ex.schools = skills.schools(sk)
            self.games[n] = g
            self.guards[n] = runner.Guard(n, TREES[n], ex, in_path=self.tmp / f"{n}.json",
                                          out_path=self.tmp / "out" / f"{n}.json", log_dir=self.tmp / "logs",
                                          clock=lambda: self.now[0], sleep=lambda s: None, out=lambda s: None,
                                          skills=sk, marks_dir=self.tmp / "marks", cast_time=CAST_TIME.get(n))
        self.party = {n: mem(n, auras=BUFFS[n]) for n in IDS}
        self.mobs = []
        self.settings = {}   # {member: its decide/config.json section} for the round (never the live file)

    def walked(self, name, points):
        """Trail points `name` walked before (into module 2's queue, oldest first): the real points a walk may use
        (decide/trees/realspots.py; user 2026-12-04 "优先用真实的点位，不要自己算")."""
        q = self.pipe.queue(name)
        for k, p in enumerate(points):
            q.add([float(v) for v in p], self.now[0] - len(points) + k, 0)

    def set(self, name, **kw):
        cur = self.party[name]
        if not cur.get("ok", True) and "ok" not in kw:
            kw["ok"] = True
        base = {"hp": (cur.get("hp") or {}).get("pct", 100), "pos": cur.get("pos") or (0, 0, 0),
                "combat": cur.get("combat", False), "attackers": [a["id"] for a in cur.get("attackers") or []],
                "alive": cur.get("alive", True), "target": (cur.get("target") or {}).get("id"),
                "auras": cur.get("auras") or [], "seen_by": cur.get("seen_by")}
        base.update(kw)
        self.party[name] = mem(name, **base)

    def pos(self, name):
        return self.party[name]["pos"]

    def round(self, order=None, dt=1.0):
        """dt: seconds from this round's start to the next one's (the game calls inside it move the clock with
        call_dt, the next round still starts at start + dt)."""
        self.seq += 1
        t0 = self.now[0]
        rec = {"schema": 1, "seq": self.seq, "ts": self.now[0], "pid": 1, "poll_s": 1,
               "members": {n: dict(m) for n, m in self.party.items()}, "mobs": [dict(x) for x in self.mobs]}
        outs = self.pipe.process(rec, self.now[0])["outputs"]
        res = {}
        for n in order or self.guards:
            g = self.guards[n]
            before = len(self.games[n].calls)
            with mock.patch("decide.runner.settings.of", lambda name: self.settings.get(name, {})):  # never the live file
                d = g.step(outs[n])
            d["sent"] = [c for c in self.games[n].calls[before:] if c[1] not in ("spellbook", "events")]
            d["reads"] = sum(1 for c in self.games[n].calls[before:] if c[1] == "events")   # events reads this round
            res[n] = d
            for a in (d["action"] or {}, (d.get("second") or {}).get("action") or {}):
                r = d["result"] if a is d["action"] else (d.get("second") or {}).get("result")
                if a.get("do") == "move" and (r or {}).get("ok"):
                    self.dest[n] = a["pos"]
        self.now[0] = max(self.now[0], t0 + dt) if self.call_dt else self.now[0] + dt
        for n, speed in self.walkers.items():
            to = self.dest.get(n)
            if to and speed:
                p = self.party[n]["pos"]
                d = math.dist(p[:2], to[:2])
                step = min(d, speed)
                q = p if d < 1e-6 else [p[0] + (to[0] - p[0]) / d * step, p[1] + (to[1] - p[1]) / d * step, p[2]]
                self.set(n, pos=tuple(q))
                if d <= speed:
                    self.dest.pop(n)
        return res

    def marks(self):
        return marks.read_all(self.now[0], self.tmp / "marks")


def act(d):
    return d["action"] or {}


def node(d):
    return (d["by"] or "").split("/")[-1]


def dmg_targets(res, sheep_id=None):
    """{member: mob id} of the members that damage a mob this round (attack, or a cast at it that is not Polymorph)."""
    out = {}
    for n, d in res.items():
        a = act(d)
        if a.get("do") == "attack" or (a.get("do") == "cast" and a.get("target") is not None
                                       and a.get("spell") != SPELL["Owenfrost"]["Polymorph"]):
            out[n] = str(a.get("target"))
    return out
