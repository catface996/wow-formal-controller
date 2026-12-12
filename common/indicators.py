"""Stage 1: basic indicators from one collector record (pure: no memory, no files).

Only facts that are in the record, no rules or thresholds:
  per member: state (alive / dead / ghost / unreadable), id, hp_pct, power_type, power_pct, combat, attacked,
              attackers (how many), pos, map;
  party: who is alive / dead / unreadable, combat (any member in combat or attacked), who is attacked, how many
         different mobs attack the party, how many hostile / neutral mobs are around."""


def member(m):
    if not isinstance(m, dict) or not m.get("ok"):
        state = "unreadable"
    elif m.get("alive") is True:
        state = "alive"
    elif m.get("alive") is False:
        state = "ghost" if m.get("life") == "ghost" else "dead"
    else:
        state = "unreadable"
    m = m if isinstance(m, dict) else {}
    ok = state != "unreadable"
    power = m.get("power") if isinstance(m.get("power"), dict) else {}
    hp = m.get("hp") if isinstance(m.get("hp"), dict) else {}
    return {"state": state, "id": m.get("id"),
            "hp_pct": hp.get("pct") if ok else None,
            "power_type": power.get("type") if ok else None, "power_pct": power.get("pct") if ok else None,
            "combat": m.get("combat") if ok else None, "attacked": m.get("attacked") if ok else None,
            "attackers": len(m.get("attackers") or []) if ok else None,
            "pos": m.get("pos") if ok else None, "map": m.get("map") if ok else None,
            "flying": bool(m.get("flying")) if ok else None,  # on a flight path: the server takes no moves or casts
            "transport": bool(m.get("transport")) if ok else None,  # aboard a ship / zeppelin / tram / elevator
            "swimming": (m.get("swimming") is True) if ok else None}  # in water (status; the retreat skips it)


def compute(rec):
    """-> {"members": {name: indicators}, "party": {...}}"""
    members = {name: member(m) for name, m in (rec.get("members") or {}).items()}
    raw = rec.get("members") or {}
    by_state = lambda s: [n for n, i in members.items() if i["state"] == s]  # noqa: E731
    attackers = {str(a.get("id")) for m in raw.values() if isinstance(m, dict) and m.get("ok")
                 for a in m.get("attackers") or [] if isinstance(a, dict)}
    mobs = [x for x in rec.get("mobs") or [] if isinstance(x, dict)]
    party = {"alive": by_state("alive"), "dead": by_state("dead") + by_state("ghost"), "unreadable": by_state("unreadable"),
             "combat": any(i["combat"] or i["attacked"] for i in members.values()),
             "attacked": [n for n, i in members.items() if i["attacked"]],
             "attackers": len(attackers),
             "mobs_hostile": sum(1 for x in mobs if x.get("reaction") == "hostile"),
             "mobs_neutral": sum(1 for x in mobs if x.get("reaction") == "neutral")}
    return {"members": members, "party": party}
