"""What a decision tree sees: one guard file of module 2 (data/guards/<member>.json), with short names, plus what
the guard process itself knows (spellbook, the previous action and its result, the clock, settings).

The area (2026-12-04, live 14:30): a guard sees only its own part of the party. The collector merges five looks,
and once the party was split about 11 000 yd apart: Owenheal and Owenfrost kept "following" the tank that far away
(walking toward coordinates 11 km off, into Defias Workers; the healer died alone), and the tank and the paladin
attacked mobs they could not see. Now, for this guard:
  - a member farther than AREA_YD from it, on another map, or on a flight path, counts as "away" (not alive here);
  - mobs farther than AREA_YD from it are left out;
  - the main is the party's main (module 2) when it is here; when it is away, the first of the lead chain that is
    alive and here (this guard itself included), else none (local main, marked "local": True)."""
import math

from common import config as common_config
from common import trail
from . import skills as skills_mod

AREA_YD = 100.0


def _dist(a, b):
    if not a or not b:
        return math.inf
    dz = a[2] - b[2] if len(a) > 2 and len(b) > 2 and a[2] is not None and b[2] is not None else 0.0
    return math.hypot(a[0] - b[0], a[1] - b[1], dz)


def _same_map(a, b):
    return a is None or b is None or a == b


class Context:
    def __init__(self, info, memory=None, book=None, last=None, now=None, settings=None, skills=None, marks=None,
                 trades=None, peer=None, cast_failed=None):
        self.info = info
        self.name = info["self"]
        self.memory = memory if memory is not None else {}  # kept by the guard between passes (timers, last target)
        self.last = last          # the previous action this guard sent: {"action", "result", "t"} or None
        # this round's events read found that an accepted cast failed (decide/castwatch.py): {"spell", "reason",
        # "kind", "t" (the cast's time, = last["t"] then), ...} or None; the trees' prepare takes its waits back
        # (shared.undo_failed_cast)
        self.cast_failed = cast_failed
        self.now = now if now is not None else float(info.get("ts") or 0.0)
        self.settings = settings or {}   # this character's part of decide/config.json
        self.flags = {}           # scratch space for this one pass (prepare -> the rules)
        self._book = book         # the guard's executor: its spellbook and which spells failed lately
        self._trail = None
        self.skills = skills or {}   # this character's decide/skills/<name>.json ({} when missing)
        self.marks = marks or {}     # every guard's mob marks still valid (decide/marks.py): {kind: {mob id: until}}
        self.trades = trades or {}   # every guard's water hand-off file (decide/trade.py): {member: {"ts", "trade"}}
        self._peer = peer            # name -> that guard's last decision record (data/decisions/<name>.json) or None
        self.away = set()            # members not here (AREA_YD, another map): see the module docstring
        self._members = None
        self._main = None
        self._area()

    def _area(self):
        ind = (self.info.get("indicators") or {}).get("members") or {}
        me = ind.get(self.name) or {}
        here, mymap = me.get("pos"), me.get("map")
        if not here:
            return  # where this character is is not known: nothing can be judged away
        for n, i in ind.items():
            if n != self.name and isinstance(i, dict) and i.get("pos") and \
                    (not _same_map(i.get("map"), mymap) or _dist(i["pos"], here) > AREA_YD):
                self.away.add(n)
            elif n != self.name and isinstance(i, dict) and (i.get("flying") or i.get("transport")):
                self.away.add(n)  # on a flight path or aboard a transport: no follow, heal or rescue until it is off
        col = self.info.get("collected") or {}
        mobs = col.get("mobs")
        if isinstance(mobs, list):
            keep = [x for x in mobs if not x.get("pos") or _dist(x["pos"], here) <= AREA_YD]
            if len(keep) != len(mobs):
                col["mobs"] = keep  # this round's own copy of the guard file

    def peer(self, name):
        """Another guard's last decision record (its ts, dry_run ...), read when asked; None when there is none."""
        try:
            return self._peer(name) if self._peer is not None else None
        except Exception:  # noqa: BLE001  a file being replaced: not known this round
            return None

    def skill(self, name):
        """This skill's entry in the character's skill file ({} when it is not listed)."""
        return skills_mod.entry(self.skills, name)

    def skill_value(self, name, table, default=None):
        """A rank table of the skill file (cast_s, damage, heal, duration_s ...) at the rank the character knows."""
        e = self.skill(name)
        if table not in e:
            return default
        return skills_mod.rank_value(e[table], skills_mod.rank_num(self.spell(name)), default)

    def marked(self, *kinds):
        """Mob ids that carry any of these marks (sheep, gouge, stun, dot, focus)."""
        return {k for kind in kinds for k in (self.marks.get(kind) or {})}

    def setting(self, key, default=None):
        return self.settings.get(key, default)

    def spell(self, name):
        """This character's spell by name (highest rank) or by id (that rank): {id, name, rank, cost, power, range,
        cooldown_ms}, or None."""
        return self._book.spell(name) if self._book is not None else None

    def ranks(self, name):
        """Every rank of a spell this character knows, lowest first."""
        return self._book.ranks(name) if self._book is not None else []

    def ready(self, name):
        """True when the character knows the spell and no recent failure (cooldown, no power) marked it unavailable."""
        return self._book.ready(name) if self._book is not None else False

    def item_ready(self, item):
        """No recent use_item refusal marked this bag item off (not in the bags, the potions' cooldown)."""
        return self._book.item_ready(item) if self._book is not None else False

    def usable_on(self, name, target):
        """False when the server called mob `target` an invalid target for this type-restricted spell (its skill file's
        "type_restricted": Polymorph ...), or that many mobs of its name (decide/execute.py Executor.usable_on); the
        executor skips such a spell at it ("invalid_on"), so a rule offering it alone would lose the round. True
        otherwise, and without an executor."""
        fn = getattr(self._book, "usable_on", None)
        return True if fn is None else bool(fn(name, target))

    def path_plan(self, to):
        """The server's route from where this character stands to `to` (decide/execute.py Executor.path_plan:
        read-only, at most one call per PATH_EVERY_S per guard, answers cached per point): {"reachable", "status",
        "total_yd", "cached"} or {"error", "cached"}; None when nothing was asked (no executor, a dry run, the rate
        limit). Only realspots' fallback asks it (switch spot_path_check). Never raises."""
        fn = getattr(self._book, "path_plan", None)
        if fn is None:
            return None
        try:
            return fn(self.my["pos"], to, self.now)
        except Exception as e:  # noqa: BLE001  a bad point or answer: as a failed call
            return {"error": f"{type(e).__name__}: {str(e)[:120]}", "cached": False}

    @property
    def my(self):
        """This character's basic indicators: state, hp_pct, hp_loss_per_s, power_pct, combat, attacked, pos, ..."""
        return self.info["indicators"]["members"][self.name]

    @property
    def me(self):
        """This character as collected: attackers (id, name, pos, distance, seen), hp, power, auras, life, cast (its own
        cast bar as the teammates' looks show it; cast_seen False: nobody sees it, unknown; collector/README.md), ..."""
        return self.info["collected"]["members"][self.name]

    @property
    def members(self):
        """Every member's basic indicators, by name; a member that is away (module docstring) reads state "away"."""
        if self._members is None:
            raw = self.info["indicators"]["members"]
            self._members = {n: (dict(i, state="away") if n in self.away and isinstance(i, dict)
                                 and i.get("state") == "alive" else i) for n, i in raw.items()}
        return self._members

    @property
    def collected(self):
        """Every member as collected, by name."""
        return self.info["collected"]["members"]

    @property
    def party(self):
        return self.info["indicators"]["party"]

    @property
    def main(self):
        """{"name", "id", "pos", "since"} or None: the party's main when it is here, else the local main (the first of
        the lead chain alive and here, this guard included; "local": True), else None."""
        if self._main is None:
            m = self.info.get("main")
            if m and m.get("name") not in self.away:
                self._main = m
            else:
                self._main = False
                order = common_config.defaults()["lead_order"]
                for n in order:
                    i = self.members.get(n) or {}
                    if i.get("state") == "alive" and i.get("pos"):
                        self._main = {"name": n, "id": i.get("id"), "pos": i.get("pos"), "since": None, "local": True}
                        break
        return self._main or None

    @property
    def mobs(self):
        return self.info["collected"]["mobs"]

    @property
    def trail(self):
        """This character's position queue (common.trail.Trail)."""
        if self._trail is None:
            self._trail = trail.of(self.info)
        return self._trail

    def party_trail(self, name):
        """Another member's position queue on the map this guard is on (common.trail.Trail; empty when the guard file has
        none)."""
        pts = (self.info.get("party_trails") or {}).get(name) or []
        s = self.info.get("trail_settings") or {}
        return trail.Trail(s.get("same_yd", trail.SAME_YD), s.get("max_points", trail.MAX_POINTS),
                           s.get("jump_yd", trail.JUMP_YD), pts, climb_yd=s.get("climb_yd", trail.CLIMB_YD),
                           return_yd=s.get("return_yd", trail.RETURN_YD))
