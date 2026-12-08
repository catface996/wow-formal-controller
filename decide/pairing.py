"""A second action in the same round, when the role and the spells allow it (user 2026-12-06: "如果来的及做两个，可以考虑
做两个"; "不是所有角色在1s内都可以做两个动作"; "所以要根据角色，以及决策出的技能，来判断要不要做两个"; and "在不违背角色定位的情况下
... 决策出动作应该是尽可能高的输出").

Time is not the limit: a game call takes ~90 ms (p90 107 ms) and a round 1 s. The game is: only one spell can start
the global cooldown, a cast bar breaks when the character moves, and two movement orders replace each other. So after
the round's first action was accepted, the guard runs its tree once more on the same data (the tree first learns the
first action, so its own rules already see the global cooldown, the follow that ended, the attack that started), and
sends what it decides only when `allowed` says the pair works:

  role       decide/config.json {"<member>": {"second_action": true}}; off when the setting is missing
  first      accepted by the server (a dry run counts); not use_item (potions, drinking) or anything unknown
  cast bar   the first action is a spell with a cast bar (the one the server took): nothing else
  spells     two spells: no (one global cooldown)
  short gcd  a spell second, for a role whose global cooldown is one round (tank, rogue: shared.gcd_s < LONG_GCD_S):
             no. It goes out ~0.1 s after the round's usual moment, so the next round's spell meets the server's 1 s
             cooldown and slips a round: a Taunt or a Kick that next round needed comes 1-2 s late (review-second-
             action-20261206 item 1). Their second action is a move / attack / follow after an instant instead.
  moving     a cast bar after a move / follow / stop_follow / attack (also in its fallback list): no. stop_follow then
             a bar 0.1 s later is not verified in game (the old design waits a round, shared.unfollow_first)
  movement   two of move / follow / stop_follow / attack / stop_attack: no (the second replaces the first)
  repeat     the same action twice: no
Allowed then, e.g.: an instant then a move (Frost Nova + walk off, Renew + to the safe spot), an instant then a follow
(the healer in the travel hold), a seal then an attack, and for the paladin / healer / mage an attack or move then an
instant (Judgement, Renew). Cast bars come from the tree's own cast-time table (decide/trees CAST_TIME, else the skill
file's cast_s) and BAR_NAMES; a spell that cannot be looked up counts as having one."""

MOVES = ("move", "follow", "stop_follow", "attack")    # what a cast bar must not come right after
MOVEMENT = ("move", "follow", "stop_follow", "attack", "stop_attack")
KNOWN = MOVEMENT + ("cast",)
LONG_GCD_S = 1.5   # a role with a global cooldown this long or longer (shared.gcd_s) may cast in the second slot
# spells with a cast bar (or a channel) on these characters, for the trees without a cast-time table of their own
BAR_NAMES = {"Heal", "Lesser Heal", "Greater Heal", "Flash Heal", "Smite", "Mind Blast", "Mind Flay", "Holy Light",
             "Flash of Light", "Fireball", "Frostbolt", "Polymorph", "Flamestrike", "Arcane Missiles", "Scorch",
             "Pyroblast", "Blizzard", "Evocation", "Hearthstone", "Drink", "Food", "Resurrection", "Redemption",
             "Conjure Water", "Shoot"}   # Shoot: a wand keeps shooting until a move stops it (the mage, 2026-12-08)


def enabled(settings):
    return bool((settings or {}).get("second_action"))


def _accepted(result):
    r = result or {}
    return bool(r.get("ok")) or (r.get("ok") is None and bool(r.get("dry_run")))


def _spells(action):
    """The spells an action may cast: its own and its fallbacks'."""
    if (action or {}).get("do") != "cast":
        return []
    return [action.get("spell")] + [f.get("spell") for f in action.get("fallback") or [] if isinstance(f, dict)]


def has_bar(spell, book, ctx, cast_time):
    """Spell name or id -> True when it has a cast bar (or cannot be looked up: the safe side)."""
    entry = (book(spell) if book else None) or {}
    name = entry.get("name") or (spell if isinstance(spell, str) else None)
    if name in BAR_NAMES:
        return True
    if not entry:
        return True
    try:
        return (cast_time(ctx, entry) or 0.0) > 0.0
    except Exception:  # noqa: BLE001  a table that cannot answer: count it as a cast bar
        return True


def allowed(first, result, second, ctx, book=None, cast_time=lambda c, e: 0.0, gcd_s=LONG_GCD_S):
    """-> (True, None) or (False, why). first / second: the actions; result: the server's answer to the first;
    book(spell) -> spellbook entry; cast_time(ctx, entry) -> seconds; gcd_s: this role's global cooldown in the tree."""
    if not second:
        return False, "nothing"
    if not _accepted(result):
        return False, "first_failed"
    a, b = first.get("do"), second.get("do")
    if a not in KNOWN or b not in KNOWN:
        return False, "other"
    if a == b and {k: v for k, v in first.items() if k != "why"} == {k: v for k, v in second.items() if k != "why"}:
        return False, "repeat"
    if a == "cast":
        r = result or {}
        took = r.get("spell_id") or (r.get("args") or {}).get("spell") or first.get("spell")
        if has_bar(took, book, ctx, cast_time):
            return False, "cast_bar"
    if a == "cast" and b == "cast":
        return False, "two_spells"
    if b == "cast" and gcd_s < LONG_GCD_S:
        return False, "short_gcd"
    if a in MOVES and any(has_bar(s, book, ctx, cast_time) for s in _spells(second)):
        return False, "moving_breaks_cast_bar"
    if a in MOVEMENT and b in MOVEMENT:
        return False, "two_movements"
    return True, None
