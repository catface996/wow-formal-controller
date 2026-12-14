"""A small fake game world for the loot+ phase 0 tests (test_loot_window.py, test_party_items.py; design
docs/design-loot-plus-20261209.md 3.6, 4 and 11.1 item 2). Not a test module itself.

One list of units (living mobs, corpses) and each member's own state; the party's players are made from the
members' states. look answers the way the server does (tool help, look): every unit of the asked kinds and reactions,
nearest first, at most limit; alive: true drops the units with alive: false (the corpses). A unit's "per" gives what
one viewer sees differently (a corpse's can / looted are per viewer: "can:['loot'] only while it holds money or an
item you can take now"); its "only" the viewers that see it at all. The corpse fields are the ones the server's look
replies carry (34576 corpses in the old
teamfight mcp-debug.jsonl of 2026-12-03 .. 12-08: aggressive, alive false, can ['loot'] / [] / ['gather'], difficulty,
distance, facing, hp {pct 0}, id, kind creature, level, loot_owner (text), looted, name, pos, reaction, roles).

scenario() is the same nine rounds for the window off and on: calm, a fight, two kills, calm, one corpse looted. The
records it gives with the window off are pinned in window_off_records.jsonl, written by the collector before loot+
(commit 1345a3a): with the window off the record must stay as it was, byte for byte but the times."""
import json
import math
from pathlib import Path

from collector import runner

MEMBERS = {"Owentank": {"server": "wow_owenzb", "id": "2136"}, "Owenheal": {"server": "wow_owenzc", "id": "2137"},
           "Owenfrost": {"server": "wow_owenzd", "id": "2138"}}
TIME_KEYS = ("time", "ts", "written_ts", "round_ms", "pid")   # what changes from run to run in a record
GOLDEN = Path(__file__).with_name("window_off_records.jsonl")


def uid(entry, n):
    """A creature id the way the server makes them (0xF130 unit, the entry in the next 24 bits: sightings.entry_of)."""
    return str((0xF130 << 48) | (entry << 24) | n)


BOAR, MURLOC, BANDIT, THUG = uid(1190, 1), uid(126, 2), uid(116, 3), uid(38, 4)


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


class World:
    def __init__(self, members=MEMBERS):
        self.members = members
        self.by_server = {m["server"]: n for n, m in members.items()}
        self.selfs = {n: {"pos": [2.0 * i, 0.0, 0.0], "hp_pct": 100, "combat": False} for i, n in enumerate(members)}
        self.units = []      # [{id, kind, name, reaction, alive, pos, ..., "per": {viewer: what it sees instead}}]
        self.status = {}     # member -> its status reply (default: alive, map 0, Westfall)
        self.replies = {}    # (member, tool) -> the reply of any other tool (inventory, quest_log ...)
        self.fail = {}       # (member, tool) -> the exception its call raises
        self.calls = []      # (member, tool, args), in call order

    def unit(self, eid):
        return next(u for u in self.units if u["id"] == eid)

    def look(self, name, args):
        me = self.selfs[name]
        units = [dict(u) for u in self.units]
        for n, s in self.selfs.items():
            if n != name:
                units.append({"id": self.members[n]["id"], "kind": "player", "name": n, "reaction": "friendly",
                              "alive": True, "level": 22, "hp": {"pct": s["hp_pct"]}, "pos": list(s["pos"])})
        out = []
        for u in units:
            u.update((u.pop("per", None) or {}).get(name, {}))
            only = u.pop("only", None)      # seen by these viewers only (e.g. one member's crowded look)
            if only is not None and name not in only:
                continue
            if args.get("alive") and u.get("alive") is False:
                continue
            if "kinds" in args and u.get("kind") not in args["kinds"]:
                continue
            if "reaction" in args and u.get("reaction") not in args["reaction"]:
                continue
            u["distance"] = round(math.dist(me["pos"], u["pos"]), 1)
            out.append(u)
        out.sort(key=lambda u: (u["distance"], u["id"]))
        return {"self": {"level": 22, "pos": list(me["pos"]), "hp_pct": me["hp_pct"],
                         "hp": {"cur": 5 * me["hp_pct"], "max": 500},
                         "power": {"type": "mana", "cur": 100, "max": 200, "pct": 50}, "combat": me["combat"]},
                "entities": out[:args.get("limit", 40)]}

    def client(self, server):
        world, name = self, self.by_server[server]

        class Client:
            def call(self, tool, **args):
                world.calls.append((name, tool, args))
                if (name, tool) in world.fail:
                    raise world.fail[(name, tool)]
                if tool == "look":
                    return world.look(name, args)
                if tool == "status":
                    return world.status.get(name, {"life": {"state": "alive"}, "map": 0, "zone": "Westfall"})
                return world.replies.get((name, tool), {"ok": False})

        return Client()

    def looks(self):
        """The every-round looks since the last call, {member: args}; the calls forgotten."""
        out = {n: a for n, t, a in self.calls if t == "look" and a.get("kinds") == runner.LOOK_ARGS["kinds"]}
        self.calls = []
        return out


def collector(tmp, world, clock, **tun):
    """A collector on the fake world: 1 s rounds, status every round, no sightings port, no bag reads unless asked."""
    cfg = {"poll_s": 1, "status_s": 1, "sightings_port": 0, "bags_s": 0, **tun, "members": world.members}
    path = Path(tmp) / "config.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    return runner.Collector(path, Path(tmp) / "data" / "snapshot.json", Path(tmp) / "logs",
                            client_factory=world.client, clock=clock, sleep=lambda s: None, out=lambda s: None)


def corpse(u, **per_viewer):
    """A living unit of the world dead now: alive false, hp 0, no target; per viewer what it sees (can, looted)."""
    u.update(alive=False, hp={"pct": 0}, can=["loot"], looted=False, loot_owner="")
    u.pop("target", None)
    if per_viewer:
        u["per"] = per_viewer
    return u


STEPS = 9


def scenario(world, k):
    """Round k of the scenario: change the world before it."""
    if k == 0:
        world.units = [
            {"id": BOAR, "kind": "creature", "name": "Stonetusk Boar", "reaction": "neutral", "alive": True,
             "level": 10, "rank": "normal", "hp": {"pct": 100}, "pos": [30.0, 0.0, 0.0], "facing": 1.0},
            {"id": MURLOC, "kind": "creature", "name": "Murloc Coastrunner", "reaction": "hostile", "alive": False,
             "level": 11, "rank": "normal", "hp": {"pct": 0}, "pos": [8.0, 3.0, 0.0], "can": [], "looted": True,
             "loot_owner": "Owentank", "facing": 2.0}]
        world.replies[("Owentank", "inventory")] = {"slots_free": 3, "slots_total": 54, "items": [
            {"id": 6948, "name": "Hearthstone", "count": 1, "quality": 1, "container": "backpack", "slot": 0}]}
    elif k == 1:      # the fight: a bandit on Owenheal
        world.units.append({"id": BANDIT, "kind": "creature", "name": "Defias Bandit", "reaction": "hostile",
                            "alive": True, "level": 12, "rank": "normal", "hp": {"pct": 100},
                            "pos": [5.0, 0.0, 0.0], "facing": 3.1, "target": {"id": "2137", "name": "Owenheal"}})
        world.selfs["Owentank"]["combat"] = world.selfs["Owenheal"]["combat"] = True
    elif k == 2:      # a thug on Owentank
        world.unit(BANDIT)["hp"] = {"pct": 40}
        world.units.append({"id": THUG, "kind": "creature", "name": "Defias Thug", "reaction": "hostile",
                            "alive": True, "level": 12, "rank": "elite", "hp": {"pct": 100},
                            "pos": [6.0, 2.0, 0.0], "facing": 0.5, "target": {"id": "2136", "name": "Owentank"}})
        world.selfs["Owenfrost"]["combat"] = True
    elif k == 3:      # the bandit dies: Owentank's loot; Owenfrost has nothing on it
        u = corpse(world.unit(BANDIT), Owenfrost={"can": []})
        u["loot_owner"] = "Owentank"
    elif k == 4:      # the thug dies: free for all, nobody owns it
        corpse(world.unit(THUG))
    elif k == 5:      # out of combat
        for s in world.selfs.values():
            s["combat"] = False
    elif k == 6:      # Owentank looted the bandit: his share is gone, Owenheal still sees his own (a quest item)
        world.unit(BANDIT)["per"] = {"Owentank": {"can": [], "looted": True},
                                     "Owenfrost": {"can": [], "looted": True}}
    elif k == 8:
        world.unit(BOAR)["pos"] = [12.0, 0.0, 0.0]


def run_scenario(tmp, **tun):
    """The nine rounds on a new world -> (records, world, collector, clock); bag reads every 60 s."""
    world, clock = World(), Clock()
    c = collector(tmp, world, clock, **{"bags_s": 60, **tun})
    recs = []
    try:
        for k in range(STEPS):
            scenario(world, k)
            recs.append(c.round())
            clock.t += 1.0
    finally:
        c.close()
    return recs, world, c, clock


WINDOW_KEYS = ("corpses", "loot_window")   # what the corpse window adds to a record (and each member's corpse_view)
MEMBER_WINDOW_KEYS = ("corpse_view", "look_full")   # each member's, in every record while loot_window_s > 0


# wow commander msg_0e06f5859ea9: what collector/blind.py adds to every record (how long the party / each member has
# been unseen); additive, checked in test_blind.py, so the golden records stay as before
BLIND_KEYS = ("blind_s",)
MEMBER_BLIND_KEYS = ("last_ok_s",)


def strip(rec, window=False):
    """A record without what changes from run to run (TIME_KEYS); window: also without what the corpse window adds
    (WINDOW_KEYS, MEMBER_WINDOW_KEYS)."""
    out = {k: v for k, v in rec.items() if k not in TIME_KEYS and k not in BLIND_KEYS
           and not (window and k in WINDOW_KEYS)}
    out["members"] = {n: {k: v for k, v in m.items() if k not in MEMBER_BLIND_KEYS
                          and not (window and k in MEMBER_WINDOW_KEYS)}
                      for n, m in rec["members"].items()}
    return out


def line(rec, window=False):
    """A record as snapshot.write writes it (json.dumps, ensure_ascii False), without the times (strip)."""
    return json.dumps(strip(rec, window), ensure_ascii=False)
