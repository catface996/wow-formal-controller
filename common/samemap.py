"""Which mobs are on the main's map: one rule for the travel hold (travel.py, stage 4) and the retreat (retreat.py,
stage 5). Pure: no memory, no files.

2026-12-08 10:51, Shadowfang Keep: the helmsman walked Owentank (the main) out of the instance to map 0 while the
other four fought Rethilgore's group inside on map 33, about 480 yd away by raw coordinates; the retreat scored those
mobs and started on map 0. The Supervisor: "撤退跨地图混算 ... 只按同一张地图算", then (msg_7bcc777453c9) the travel hold
too, the attackers seen from beyond range_yd and the retreat's end as well: "都一起改成只看同一张地图，规则要统一".

The rule (collector/record.py writes what it reads):
  members  a member is on the main's map when its map (its last status's) is the main's; one whose map is unknown is
           not. With no main, or the main's map unknown (unreadable this round, its status not read yet), there is no
           filter: everything counts as before (members_on returns None).
  mobs     a mob the record lists (somebody's look shows it within range_yd) is on the maps of the members whose look
           sees it (its seen_by): a look lists only its own map's units, while the mob's target is only an id and may
           still name a member who walked to another map.
  attackers  an entry of a member's attackers is on the main's map
           - for a mob the record lists: by that mob's seen_by, as above (not by the member it attacks);
           - seen: false (nobody's look shows it, only this member's own status lists it, no sighting): on this
             member's map;
           - seen: true but not in the record's mobs (seen only from beyond range_yd, 100 yd: the record keeps no
             seen_by for it, so its viewers and its map are unknown): not on the main's map, as a member whose map is
             unknown. It used to go by its target, which may still name a member on another map (follow-up review
             review-retreat-same-map-followup-20261208 item 1).
A member is attacked on the main's map when one of its attackers is (attackers_on): the record's own attacked flag
also counts a mob on another map whose target still names it (follow-up review item 2)."""


def members_on(members, main):
    """The members on the main's map (members: name -> {"map", ...}, the indicators' or the record's), or None when
    nothing is filtered: no main, or the main's map unknown."""
    mi = members.get(main) if main else None
    mmap = mi.get("map") if isinstance(mi, dict) else None
    if mmap is None:
        return None
    return {n for n, i in members.items() if isinstance(i, dict) and i.get("map") == mmap}


def mob_on(mob, on):
    """A mob the record lists is on the main's map: one of the members on it sees it (on None: every mob)."""
    return on is None or bool(set(on) & set(mob.get("seen_by") or ()))


def attackers_on(rec, on):
    """{member: [its attackers entries on the main's map]} for every member of the record (on None: all of them)."""
    listed = {str(x.get("id")): x for x in rec.get("mobs") or [] if isinstance(x, dict)}
    out = {}
    for n, m in (rec.get("members") or {}).items():
        entries = [a for a in (m.get("attackers") or [] if isinstance(m, dict) else [])
                   if isinstance(a, dict) and a.get("id") is not None]
        if on is not None:
            entries = [a for a in entries if (mob_on(listed[str(a["id"])], on) if str(a["id"]) in listed
                                              else a.get("seen") is False and n in on)]
        out[n] = entries
    return out
