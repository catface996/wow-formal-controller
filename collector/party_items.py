"""data/party_items.json (loot+ phase 0, docs/design-loot-plus-20261209.md section 4; Supervisor msg_2dcfee364331):
what each member carries, its quests' collect objectives, what it wears and its weapon skills, for loot+ and the
Supervisor (GET /api/party_items). Only the collector writes it (runner.py: temp file + rename, snapshot.write, one
try; held open by another process: again 30 s later), only in a round that brought a new reading or a failed one;
the every-second snapshot stays as it was.

Pure functions: one reply -> one section, or None when the reply cannot be used (an error, no reply in time, not the
list the tool gives). Every section carries t (epoch s: the start of the round that read it). A failed read keeps
the section's last reading and t, and adds err_t (the start of the round that failed) and error (the design's
section 4; a section never read yet is {t: None, err_t, error}); the next good read replaces it whole (runner.py
items_failed).

  inventory  (the bag read the collector already makes every bags_s, same reply, no extra call)
             {t, free, total, items: [{id, name, count, quality, container, slot} + suffix when the item has one],
              containers: [{container, id, name, size, free}]}: items / containers None when the reply lists none.
              The reply (orca inv.json, 2026-12-05): slots_free / slots_total / slots_used, items (each with container
              backpack / bag1..bag4 / keyring and slot), containers (each with container, free, size, and id + name
              for a bag; its items again, left out here)
  quests     (quest_log, every quests_s) {t, collect: [{quest, title, item, name, have, need, done, status}],
              log: [{quest, title, status}]}: the collect objectives of every quest in the log (done ones too: an
              item of a full but not handed-in objective is still the quest's); log: every quest in it (questrate:
              one that was complete and is gone was handed in)
  equipment  (equipment, every equip_s) {t, slots: {slot: {id, name, quality, suffix}}}: empty slots are not in it
  skills     (skills, every skills_s) {t, weapons: {skill name: value}}: the weapon skills (WEAPON_SKILLS) trained,
              value > 0 (orca gear_optimizer.py: "a weapon class only counts if the character has actually TRAINED
              the skill")"""

SCHEMA = 1
# read_one's key -> (tool, the config key of its period, the file's section); keys of their own, not "quest" (that is
# the NPC-only look) (review-lootplus-design-20261209 item 9). The bag read's inventory is not here (bags_s, "bags").
READS = {"qlog": ("quest_log", "quests_s", "quests"), "equip": ("equipment", "equip_s", "equipment"),
         "skills": ("skills", "skills_s", "skills")}
ORDER = ("qlog", "equip", "skills")   # the order they take turns in (runner.items_due)
ITEM_KEYS = ("id", "name", "count", "quality", "container", "slot")
CONTAINER_KEYS = ("container", "id", "name", "size", "free")
# the 1.12 weapon skills as the skills tool names them (orca gear_optimizer.py SKILL_SUBCLASS, read live)
WEAPON_SKILLS = ("Axes", "Two-Handed Axes", "Bows", "Guns", "Maces", "Two-Handed Maces", "Polearms", "Swords",
                 "Two-Handed Swords", "Staves", "Fist Weapons", "Daggers", "Thrown", "Crossbows", "Wands")


def _whole(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _list_of(reply, key):
    """reply[key] when the reply is a usable dict with that list, else None (an error reply, ok false, no list)."""
    if not isinstance(reply, dict) or reply.get("_error") or reply.get("ok") is False:
        return None
    v = reply.get(key)
    return v if isinstance(v, list) else None


def inventory(reply, t):
    """An inventory reply -> the inventory section; None without slot counts (a failed bag read)."""
    if not isinstance(reply, dict):
        return None
    free, total = reply.get("slots_free"), reply.get("slots_total")
    if not (_whole(free) and _whole(total)):
        return None
    items = reply.get("items")
    if isinstance(items, list):
        items = [dict({k: it.get(k) for k in ITEM_KEYS}, **({"suffix": it["suffix"]} if it.get("suffix") else {}))
                 for it in items if isinstance(it, dict)]
    else:
        items = None
    conts = reply.get("containers")
    conts = [{k: c.get(k) for k in CONTAINER_KEYS} for c in conts if isinstance(c, dict)] \
        if isinstance(conts, list) else None
    return {"t": round(t, 3), "free": free, "total": total, "items": items, "containers": conts}


def quests(reply, t):
    """A quest_log reply -> the quests section; None without a quests list."""
    qs = _list_of(reply, "quests")
    if qs is None:
        return None
    collect, log = [], []
    for q in qs:
        if not isinstance(q, dict):
            continue
        log.append({"quest": q.get("id"), "title": q.get("title"), "status": q.get("status")})
        for o in q.get("objectives_progress") or []:
            if isinstance(o, dict) and o.get("type") == "collect":
                collect.append({"quest": q.get("id"), "title": q.get("title"), "item": o.get("item"),
                                "name": o.get("name"), "have": o.get("have"), "need": o.get("need"),
                                "done": bool(o.get("done")), "status": q.get("status")})
    return {"t": round(t, 3), "collect": collect, "log": log}


def equipment(reply, t):
    """An equipment reply -> the equipment section; None without its slots."""
    if not isinstance(reply, dict) or reply.get("_error") or reply.get("ok") is False \
            or not isinstance(reply.get("slots"), dict):
        return None
    slots = {str(s): {"id": it.get("id"), "name": it.get("name"), "quality": it.get("quality"),
                      "suffix": it.get("suffix") or None}
             for s, it in reply["slots"].items() if isinstance(it, dict)}
    return {"t": round(t, 3), "slots": slots}


def skills(reply, t):
    """A skills reply -> the skills section; None without a skills list."""
    sk = _list_of(reply, "skills")
    if sk is None:
        return None
    weapons = {s["name"]: s["value"] for s in sk
               if isinstance(s, dict) and s.get("name") in WEAPON_SKILLS and _whole(s.get("value")) and s["value"] > 0}
    return {"t": round(t, 3), "weapons": weapons}


PARSE = {"qlog": quests, "equip": equipment, "skills": skills}   # read_one's key -> its parser


def document(members, items, ts, time_text, every):
    """The whole file: {schema, ts, time, every_s, members: {member: {section: ...}}} (every member, {} before its
    first reading)."""
    return {"schema": SCHEMA, "ts": round(ts, 3), "time": time_text, "every_s": dict(every),
            "members": {n: dict(items.get(n) or {}) for n in members}}


def view(members, items, now, every, written):
    """GET /api/party_items: the same as the file, each section with its age_s now (None for a section never read:
    t None, only err_t / error); written: when the file was last written (None: not yet)."""
    out = {}
    for n in members:
        secs = items.get(n) or {}
        out[n] = {k: dict(s, age_s=None if s.get("t") is None else round(now - s["t"], 1)) for k, s in secs.items()}
    return {"ok": True, "schema": SCHEMA, "every_s": dict(every), "written_ts": written, "members": out}
