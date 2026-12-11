"""The no-target watch (Supervisor msg_a988fd77cfd8 F2): one log line, never an action, when a guard's own character
is in a fight and its tree has had nothing to hit for WATCH_S.

Why: Gnomeregan 2026-12-11 03:55:28-03:57:03 UTC a Caverndeep Burrower read 0 % hit Owentank ~95 s while all five
trees had left it out of their mob lists (shared.drop_dead, fixed in F1); nothing in the guards' logs said so (a hold
line is written once, when the node changes) until the user typed "反击". With this watch such a case shows within
WATCH_S of its start.

A round of a guard in NODES is
  - out of the fight: the character neither in combat nor attacked (its indicators), or no member here (not away,
    alive) has attackers (the record's lists, look and status, NOT filtered by the tree: a mob the tree dropped still
    shows), or a stop of the no-action gate (Watch.reset)                                    -> the clock is cleared
  - no target: its pass ended in the tree's own nothing-to-hit node and the tree's target flag is empty
                                                                         -> the clock starts (or runs on)
  - with a target: the tree's target flag is set, or the round's action (or second action) is an attack or a cast at
    a mob (a target id that is no party member's), or its auto-attack order (memory["attacking"]) is on a mob of the
    round's list                                                                             -> the clock is cleared
  - anything else (a buff, a heal on a member, a follow ...)                     -> the clock is left as it is
Once the clock is WATCH_S old: {"no_target": {"since_s", "node", "why", "combat", "attacked", "attackers": [{"id",
"name", "on" (the member it attacks), "seen" (somebody's look shows it), "listed" (in the tree's mob list this
round), "dead" (the server called it dead: shared.drop_dead)}]}}, then at most one every EVERY_S while it lasts.

Owenheal is not watched: its rules hit a mob only with Shadow Word: Pain on the main's attacker, so standing between
heals while the party fights is its normal round, not a sign."""

WATCH_S = 5.0
EVERY_S = 10.0
MAX_ATTACKERS = 6
# guard -> (the node of its tree that says "in the fight, nothing to hit", the ctx.flags key of the target the tree
# chose this pass (None: none), the flags key of its reason or None)
NODES = {
    "Owentank": ("Owentank/C_fight/no_target", "lock", "lock_why"),
    "Owenblade": ("Owenblade/C_fight/C5_assist/no_target", "assist", None),
    "Owenfrost": ("Owenfrost/C_fight/C6_nothing", "tgt", "tgt_hold"),
    "Owenlight": ("Owenlight/assist/idle", "tgt", "tgt_hold"),
}


def attackers(ctx):
    """[{"id", "name", "on", "seen"}] of the attackers the record lists for the members here (alive, not away), each
    mob once (the first member listing it), as module 1 wrote them: nothing the tree dropped is left out."""
    out, ids = [], set()
    away = getattr(ctx, "away", ())
    for name, m in (ctx.collected or {}).items():
        if name in away or not isinstance(m, dict) or not m.get("ok"):
            continue
        if ((ctx.members.get(name) or {}).get("state")) != "alive":
            continue
        for a in m.get("attackers") or []:
            if not isinstance(a, dict) or a.get("id") is None or str(a["id"]) in ids:
                continue
            ids.add(str(a["id"]))
            out.append({"id": str(a["id"]), "name": a.get("name"), "on": name, "seen": a.get("seen")})
    return out


def has_target(ctx, actions, target_flag):
    """The guard has something it hits this round (module docstring, "with a target")."""
    if target_flag and ctx.flags.get(target_flag) is not None:
        return True
    party = {str(i.get("id")) for i in (ctx.members or {}).values() if isinstance(i, dict) and i.get("id")}
    mobs = {str(x.get("id")) for x in ctx.mobs or []}
    for a in actions:
        if not isinstance(a, dict):
            continue
        if a.get("do") == "attack":
            return True
        if a.get("do") == "cast" and a.get("target") is not None and str(a["target"]) not in party:
            return True
    att = ctx.memory.get("attacking")
    return att is not None and str(att) in mobs


class Watch:
    """One guard's clock (decide/runner.py keeps one per guard)."""

    def __init__(self, name):
        self.row = NODES.get(name)
        self.since = None     # the first round of this no-target spell
        self.logged = None    # when its last line was written

    def reset(self):
        self.since = self.logged = None

    def round(self, ctx, by, actions, now):
        """One decided round (the gate let it through) -> the line to log, or None."""
        if self.row is None or ctx is None:
            return None
        node, tflag, wflag = self.row
        my = ctx.my or {}
        att = attackers(ctx)
        if not (my.get("combat") or my.get("attacked")) or not att:
            self.reset()
            return None
        if by == node and ctx.flags.get(tflag) is None:
            if self.since is None:
                self.since = now
        elif has_target(ctx, actions, tflag):
            self.reset()
            return None
        if self.since is None:
            return None
        age = now - self.since
        if age < WATCH_S or (self.logged is not None and now - self.logged < EVERY_S):
            return None
        self.logged = now
        listed = {str(x.get("id")) for x in ctx.mobs or []}
        # the server called it dead: flags["dead"] has the listed ones shared.drop_dead took out, memory["dead"] also
        # the ones only a status lists
        dead = {str(k) for k in ctx.flags.get("dead") or ()} | {str(k) for k in ctx.memory.get("dead") or {}}
        why = ctx.flags.get(wflag) if wflag else None
        return {"no_target": {
            "since_s": round(age, 1), "node": by, "why": why if isinstance(why, str) else None,
            "combat": bool(my.get("combat")), "attacked": bool(my.get("attacked")),
            "attackers": [dict(a, listed=a["id"] in listed, dead=a["id"] in dead) for a in att[:MAX_ATTACKERS]]}}
