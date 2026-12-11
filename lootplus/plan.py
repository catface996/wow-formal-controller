"""Who loots which corpse (docs/design-loot-plus-20261209.md 3.6, 3.7, 5.1, 5.2, 7.1 and section 11). Pure functions
over the collector's record (members, mobs, corpses), data/party_items.json and the learnt drop table; no game calls,
no files.

The record's corpses (3.6): [{id, entry, name, pos, map, level, rank, loot_owner, can: [members who see "can loot"],
looted: [members who see looted: true], seen_by: [members]}]. can is per viewer: after the first looter took the money
and the shared items, whoever still sees can is sent (5.2): he may have his own share (a quest item dropped once per
member) or what is left, or nothing (a single-drop item, Centaur Ear: one a corpse, the first looter's, Supervisor
msg_59bd0d12fb76).

loot+ never destroys an item (Supervisor msg_6391c15f140f, rule wow:team:owen-five:rule:loot-never-destroy:v1): a
member known to be short of room is never picked; his loot goes to one with room, or nobody (runner.py).

- filter_corpses: 3.6 (near the main, the party's, not done) and 3.7 around the corpse (enemy_reason).
- first_looter: 5.2's rules by the run's loot method (config.loot_method, Supervisor msg_bba252347100): a free for
  all never looks at the loot_owner (phase 1a: the first to hit) and picks among the members who see can and are
  not known to be short of room (5.3), one known to have room first: a single-drop quest item for the one with the
  lowest have / need, else the most free slots within NEAR_YD (15) of the corpse without an escort, and only when
  nobody is there the nearest of Owentank / Owenlight / Owenblade not drinking, then Owenheal / Owenfrost; the main
  keeps MAIN_KEEP_FREE (4) free slots (Supervisor msg_06691eefe720, msg_33068adefa11): his usable free slots are free
  - 4 (usable_free) in the gate and the ranking, a quest item aside (RAW_FREE_RULES); each pick with its
  why ("选 Owenheal：空格 22 最多（15 码内）；Owentank 空格 6，可用 2");
  nobody with room: no pick ("包满", full); master: the master looter of the config (master_looter, default
  Owentank; review-lootplus-1b item 2), never the loot_owner; group / round robin: the loot_owner (corpse_owner),
  not picked when he is short of room. reply_method / method_conflict: the method a loot reply shows (3.8) and
  whether it differs from the run's.
- after_looters: once the first looter is done, of who still sees can only one who needs a per-person item of this
  kind of mob (the drop table) or, while the kind is learnt (learning: 3 corpses in a row), one with an open collect
  objective goes (Supervisor msg_adabd22f49ee; not_sent: the others, each with why), a quest task (it cuts a drink) only
  with proof (the drop table or the first looter's remaining); a leftover whose item_info is still to come: wait; a
  leftover that would bind irreversibly (a known rare+ bind-on-pickup item, or one of unknown quality / binding)
  closes the corpse to everyone: manual entries with the suggested receiver and the quest shares given up (followup
  item 4).
- step_point / steps_of / at_point: the escort's step points (3.7); deviation: Y2 (b) / Y3 (b) by the target of the
  member's last move_to (3.4); gone_count: "the corpse is gone" counted on records with a viewer near it (3.6);
  saw_can / hand_looted: the "saw can" baseline and Y4 (3.4).
- with_trades / trading_members: a member in a water hand-off (data/trade/<m>.json still running) is not sent (review
  items 5 / 20).
- drink_step: a drinking member goes last and his drink is only cut for a quest item (11.1 item 6).
- escort_for: Owenheal / Owenfrost loot a corpse more than escort_yd from the main: the main walks along (3.7).
- plan_run: the corpses and the first looters' tasks of one run, drinkers last; summary_text: the run's summary line
  with quest progress as "Murloc Head（Q559 4→5/10）" (11.2), the "待人工分配" items and the need for a vendor; one part
  per corpse looted, "Owenblade 拾 Worg (L18)：Worg Fang x2、[绿] Feral Leggings" (who, the corpse with its level, the
  items with their counts, equipment with its quality; what is not known is left out: Supervisor msg_beb3531da368)."""
import math

from lootplus import bags
from lootplus.gear import capped_item
from lootplus.items import info_of, item_id, quality_of

MEMBERS = ("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade")
STILL = ("Owentank", "Owenlight", "Owenblade")   # their guards do not move them out of combat: no escort needed
FOLLOWERS = ("Owenheal", "Owenfrost")            # their guards pull them back within 5 yd of the main (shared.b_follow)
BIG_RANKS = ("elite", "rare_elite", "boss")      # twice the margins (longmove.engine.BIG_RANKS)
DRINK_AURAS = ("Drink", "Food", "Refreshment")   # as collector/drinks.py and decide/trees/shared.py
FFA = "free_for_all"                             # config.loot_method's free for all (wow-loot-method-free-for-all)
MASTER = "master"                                # ... master loot: the corpses are config.master_looter's
WHY_LABEL = {"auto": "自动", "longmove": "长途移动", "api": "按请求", "auto_retry": "自动重试"}


def pt(p):
    """[x, y, z] (z may be None) from a list or {x, y, z}; None when missing."""
    if isinstance(p, dict):
        p = [p.get("x"), p.get("y"), p.get("z")]
    if not isinstance(p, (list, tuple)) or len(p) < 2 or not all(isinstance(v, (int, float)) for v in p[:2]):
        return None
    z = p[2] if len(p) > 2 and isinstance(p[2], (int, float)) else None
    return [float(p[0]), float(p[1]), z]


def d3(a, b):
    """Yards between two points; z left out when either one lacks it."""
    dz = a[2] - b[2] if a[2] is not None and b[2] is not None else 0.0
    return math.hypot(a[0] - b[0], a[1] - b[1], dz)


def seg_dist(p, a, b):
    """Yards from p to the straight segment a-b (z as in d3)."""
    za = a[2] if a[2] is not None and b[2] is not None and p[2] is not None else None
    A = (a[0], a[1], za if za is not None else 0.0)
    B = (b[0], b[1], b[2] if za is not None else 0.0)
    P = (p[0], p[1], p[2] if za is not None else 0.0)
    ab = [B[i] - A[i] for i in range(3)]
    L = sum(v * v for v in ab)
    t = 0.0 if L == 0 else max(0.0, min(1.0, sum((P[i] - A[i]) * ab[i] for i in range(3)) / L))
    return math.dist(P, [A[i] + t * ab[i] for i in range(3)])


def drinking(m):
    """Eating or drinking now (the record's auras, or a "drinking" flag as longmove.live.member_view gives)."""
    if not isinstance(m, dict):
        return False
    return m.get("drinking") is True or any(isinstance(a, dict) and a.get("name") in DRINK_AURAS
                                            for a in m.get("auras") or [])


def member_reason(m):
    """Why this member cannot loot now (dead, unreadable, flying, aboard, in a water hand-off), or None."""
    if not isinstance(m, dict):
        return "不在记录里"
    if m.get("life", "alive" if m.get("alive") else None) != "alive":
        return str(m.get("life") or "读不到")
    if pt(m.get("pos")) is None:
        return "位置读不到"
    if m.get("flying") or m.get("transport"):
        return "在飞 / 在船上"
    if m.get("trading"):
        return "在交水"
    return None


TRADE_BUSY = ("opening", "offered", "accepted", "seen", "opened")   # decide/trade.py: a hand-off still running


def trading_members(trades):
    """Review items 5 / 20: the members in a water hand-off now, from the guards' data/trade/<member>.json files
    ({member: parsed file}): the file's own member while its state is one of TRADE_BUSY, and the other side it names
    (to / from), who may not have written his own file yet."""
    out = set()
    for name, doc in (trades or {}).items():
        t = (doc or {}).get("trade") if isinstance(doc, dict) else None
        if not isinstance(t, dict) or t.get("state") not in TRADE_BUSY:
            continue
        out.add(doc.get("self") or name)
        out |= {t[k] for k in ("to", "from") if isinstance(t.get(k), str)}
    return out & set(MEMBERS)


def with_trades(record, trades):
    """The record with members[m]["trading"] = True for each member in a hand-off (trading_members): they are not
    sent to loot (member_reason)."""
    busy = trading_members(trades)
    if not busy:
        return record
    rec = dict(record or {})
    rec["members"] = {n: (dict(m, trading=True) if n in busy and isinstance(m, dict) else m)
                      for n, m in ((record or {}).get("members") or {}).items()}
    return rec


def retreat_recent(retreat, retreat_end_ts, now, cfg):
    """A big retreat runs now or ended within retreat_recent_s (3.7: the enemy margin doubles)."""
    if retreat not in (None, "idle"):
        return True
    return isinstance(retreat_end_ts, (int, float)) and now - retreat_end_ts <= cfg["retreat_recent_s"]


def _hostiles(mobs):
    """The record's living hostile mobs (creatures and hostile NPCs) whose target is not a party member."""
    out = []
    for m in mobs or []:
        if not isinstance(m, dict) or m.get("reaction") != "hostile" or m.get("alive") is False:
            continue
        if m.get("attacking") in MEMBERS or ((m.get("target") or {}).get("name") in MEMBERS):
            continue
        p = pt(m.get("pos"))
        if p is not None:
            out.append((p, m.get("rank") in BIG_RANKS, m))
    return out


def enemy_reason(pos, mobs, cfg, recent=False):
    """3.7 around the corpse: a living hostile within enemy_yd (enemy_retreat_yd after a recent big retreat), an
    elite / rare elite / boss within twice that -> why not, else None."""
    base = cfg["enemy_retreat_yd"] if recent else cfg["enemy_yd"]
    for p, big, m in _hostiles(mobs):
        r = base * (2 if big else 1)
        if d3(p, pos) <= r:
            return f"{r:.0f} 码内有活着的敌人 {m.get('name') or m.get('id')}" + ("（精英）" if big else "")
    return None


def line_reason(start, end, mobs, cfg, recent=False):
    """3.7's new check: such a mob within line_yd of the straight walk start -> end (twice for an elite / rare elite /
    boss, twice again after a recent big retreat) -> why not, else None."""
    for p, big, m in _hostiles(mobs):
        r = cfg["line_yd"] * (2 if big else 1) * (2 if recent else 1)
        if seg_dist(p, start, end) <= r:
            return f"路上 {r:.0f} 码内有活着的敌人 {m.get('name') or m.get('id')}" + ("（精英）" if big else "")
    return None


def reach_reason(m, corpse, cfg):
    """3.6 for one looter: within walk_yd of him and at most max_dz_yd above / below him (another floor), else why."""
    mp, cp = pt(m.get("pos")), pt(corpse.get("pos"))
    if mp is None or cp is None:
        return "位置读不到"
    d = d3(mp, cp)
    if d > cfg["walk_yd"]:
        return f"离他 {d:.0f} 码"
    if mp[2] is not None and cp[2] is not None and abs(mp[2] - cp[2]) > cfg["max_dz_yd"]:
        return f"高度差 {abs(mp[2] - cp[2]):.0f} 码（别的楼层）"
    return None


def needs_of(party_items, name, now, max_age_s):
    """5.2: a member's needs = his collect objectives not done -> {item id: [{"quest", "title", "name", "have",
    "need"}]}; {} when he needs nothing; None when not known (no quest read, or older than max_age_s)."""
    q = (((party_items or {}).get("members") or {}).get(name) or {}).get("quests")
    if not isinstance(q, dict) or not isinstance(q.get("collect"), list):
        return None
    t = q.get("t")
    if not isinstance(t, (int, float)) or now - t > max_age_s:
        return None
    out = {}
    for c in q["collect"]:
        if not isinstance(c, dict) or c.get("done") is not False:
            continue
        iid = item_id(c.get("item"))
        if iid is not None:
            out.setdefault(iid, []).append({k: c.get(k) for k in ("quest", "title", "name", "have", "need")})
    return out


def _ratio(e):
    have, need = e.get("have"), e.get("need")
    if not isinstance(have, (int, float)) or not isinstance(need, (int, float)) or need <= 0:
        return 1.0
    return have / need


def need_ratio(e):
    """One needs_of entry's have / need (1.0 when not known): the lowest goes first (5.2; runner._give_left)."""
    return _ratio(e)


def single_drops(drops, entry):
    """The item ids the learnt drop table (data/lootplus/drops.json: {entry: {item id: {"per_person": bool}}}) has
    seen this kind of mob drop once per corpse (not one per member)."""
    seen = (drops or {}).get(str(entry)) or {}
    return {i for i in (item_id(k) for k, v in seen.items() if isinstance(v, dict) and v.get("per_person") is False)
            if i is not None}


# Supervisor msg_adabd22f49ee (b): a later looter only with the drop table's proof, or while the kind of mob is learnt
LEARN_CORPSES = 3      # the learning period ends after this many corpses in a row tried without a per-person item
LEARN_KEY = "_learn"   # drops.json {entry: {..., "_learn": {"misses": n, "open"?: [...], "reopened"?: [...]}}}: no item
#                        id, single_drops / drop_ids skip it; "open": open_set when it closed, "reopened": learn_new


def per_person_ids(drops, entry):
    """The item ids the drop table has seen this kind of mob drop once per member (two members got one each from one
    corpse)."""
    seen = (drops or {}).get(str(entry)) or {}
    return {i for i in (item_id(k) for k, v in seen.items() if isinstance(v, dict) and v.get("per_person") is True)
            if i is not None}


def learn_misses(drops, entry):
    """How many corpses of this kind in a row the learning period's later looters tried without anyone getting a
    per-person item (drops.json's "_learn")."""
    v = (((drops or {}).get(str(entry)) or {}).get(LEARN_KEY) or {}).get("misses")
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def learning(drops, entry, sent=0):
    """(b): this kind of mob is still learnt: an entry known, no per-person item in the drop table, fewer than
    LEARN_CORPSES corpses in a row tried without one, counting the corpses of this kind already sent for learning in
    this run (sent: the runner's count, review-small5-small6-20261210 low 4: a run with 5 corpses of a new kind sends
    for 3 of them at most, fewer by the misses so far)."""
    return entry is not None and not per_person_ids(drops, entry) \
        and learn_misses(drops, entry) + sent < LEARN_CORPSES


def open_need(e):
    """One needs_of entry still open: have < need (when both are known numbers; needs_of keeps done false only)."""
    have, need = (e or {}).get("have"), (e or {}).get("need")
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    return not (num(have) and num(need) and have >= need)


def open_needs(nd):
    """needs_of's {item id: [entries]} with only the open entries (open_need); None (not known) stays None."""
    if nd is None:
        return None
    return {i: es for i, es in ((i, [e for e in es if open_need(e)]) for i, es in nd.items()) if es}


def open_set(needs):
    """The party's open collect objectives now, {member: needs_of(...)} -> sorted ["member:quest:item"] (a member
    whose quest log is not known adds none). drops.json's _learn "open" holds this set from the time a learning period
    closed (runner._learn_end)."""
    return sorted({f"{n}:{e.get('quest')}:{iid}" for n in MEMBERS
                   for iid, es in (open_needs((needs or {}).get(n)) or {}).items() for e in es})


def learn_new(drops, entry, needs):
    """Supervisor msg_32f5906e5ee8 A (msg_499b7a04d9e2: reopen, 3 more corpses): a learning period closed by its
    misses (LEARN_CORPSES in a row, no per-person item known) opens again when a member has taken a new collection
    quest since: "new" is an open collect objective "member:quest:item" (open_set: a quest id or an objective item he
    did not have open then, the same quest taken by another member too) that is not in the set recorded when it closed
    (drops.json _learn "open"), and only for an item this kind's drop table has already shown (drop_ids; Supervisor
    msg_73237288b14f, review-small5-small6-followup-20261210 low 4: a mob with no record of the item does not
    reopen). -> the new ones, sorted; [] when the period is not closed by misses, nothing is new for an item this
    kind has dropped, or no set was recorded (closed before this rule: it stays closed)."""
    if entry is None or per_person_ids(drops, entry) or learn_misses(drops, entry) < LEARN_CORPSES:
        return []
    was = (((drops or {}).get(str(entry)) or {}).get(LEARN_KEY) or {}).get("open")
    if not isinstance(was, list):
        return []
    seen = drop_ids(drops, entry)                    # the items this kind has dropped ("member:quest:item")
    return sorted(o for o in set(open_set(needs)) - set(was) if item_id(o.rsplit(":", 1)[-1]) in seen)


def learn_reopened(drops, entry):
    """The new objectives the learning period of this kind was opened again for (drops.json _learn "reopened"), while
    that period runs; else None."""
    v = (((drops or {}).get(str(entry)) or {}).get(LEARN_KEY) or {}).get("reopened")
    return v if isinstance(v, list) and v else None


def escort_for(who, corpse_pos, main, record, cfg):
    """3.7: Owenheal / Owenfrost loot a corpse more than escort_yd from the main -> the main walks along (its name);
    else None."""
    if who not in FOLLOWERS or who == main:
        return None
    mp = pt((((record or {}).get("members") or {}).get(main) or {}).get("pos"))
    cp = pt(corpse_pos)
    if mp is None or cp is None:
        return None
    return main if d3(mp, cp) > cfg["escort_yd"] else None


def _free(m, cfg):
    return bags.free_slots((m or {}).get("bags"), cfg["bags_max_age_s"])


# ---------------------------------------------------------------- the escort's steps, deviations, gone corpses (3.4, 3.6, 3.7)

ARRIVE_YD = 2.0        # 3.7: "at the step point" = this close to it
RUN_YD_S = 7.0         # 3.4: the expected time to walk to a target: its distance at the send / this + 1 s
ARRIVE_SLACK_S = 1.0
AWAY_YD = 2.0          # 3.4 Y2 (b) / Y3 (b): a record farther from the target than the one before by this much
STILL_YD = 0.5         # ... or between two records it moved less than this, outside reach_yd, after the expected time
GONE_ROUNDS = 3        # 3.6: a corpse not seen in this many counting records is gone


def step_point(main_pos, corpse_pos, step_yd):
    """3.7 item 1: the escort's next step point: step_yd from the main toward the corpse along the straight line, z
    interpolated between the two ends (None when either lacks one); the corpse itself when it is step_yd away or
    less (the last step). -> ([x, y, z], last)."""
    a, b = pt(main_pos), pt(corpse_pos)
    d = d3(a, b)
    if d <= step_yd:
        return [b[0], b[1], b[2]], True
    f = step_yd / d
    z = a[2] + (b[2] - a[2]) * f if a[2] is not None and b[2] is not None else None
    return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, z], False


def steps_of(main_pos, corpse_pos, step_yd):
    """3.7 item 1: about ceil(distance / step_yd) steps (at least 1)."""
    return max(1, math.ceil(d3(pt(main_pos), pt(corpse_pos)) / step_yd - 1e-9))


def at_point(pos, point, yd=ARRIVE_YD):
    """3.7 item 2: within yd (2) of the step point."""
    p, q = pt(pos), pt(point)
    return p is not None and q is not None and d3(p, q) <= yd


def deviation(order, readings, cfg):
    """3.4 Y2 (b) / Y3 (b): is the member loot+ sends walking off the target of ITS last move_to (the step point while
    escorting, else the corpse), by records only. order: {"t": when it went out, "target": T, "d0": his distance to T
    then}; readings: [(record ts, pos)] of the records after it, oldest first (one per record). -> "away" (from the
    second record on, two records in a row each >= AWAY_YD farther from T than the one before), "stopped" (the
    expected time d0 / 7 + 1 s is up, he moved < STILL_YD between the last two records and is farther than reach_yd
    from T) or None. A member standing at his step point (<= 2 yd, 3.7: waiting for the other) is never "stopped"."""
    T = pt((order or {}).get("target"))
    rs = [(t, pt(p)) for t, p in readings or () if pt(p) is not None]
    if T is None or len(rs) < 2:
        return None
    ds = [d3(p, T) for _, p in rs]
    farther = [ds[i] - ds[i - 1] >= AWAY_YD for i in range(1, len(ds))]   # farther[k]: record k+1 vs record k
    if any(farther[k] and farther[k + 1] for k in range(len(farther) - 1)):
        return "away"
    t_due = order["t"] + (order.get("d0") or 0.0) / RUN_YD_S + ARRIVE_SLACK_S
    (t1, p1), (t2, p2) = rs[-2], rs[-1]
    if t2 >= t_due and d3(p1, p2) < STILL_YD and ds[-1] > cfg["reach_yd"]:
        return "stopped"
    return None


def gone_count(count, corpse, record, cfg):
    """3.6 / 7.4: the count of records in a row in which nobody who could see this corpse saw it. A record counts only
    when at least one member with corpse_view true is within loot_yd of the corpse: then the corpse in its corpses
    (somebody's look showed it) sets the count to 0, else it goes up by one; a record without such a member leaves
    the count as it is (alternating rounds, everyone walked off). Gone at GONE_ROUNDS."""
    cid = str((corpse or {}).get("id"))
    if any(str((c or {}).get("id")) == cid for c in (record or {}).get("corpses") or []):
        return 0
    cp = pt((corpse or {}).get("pos"))
    for m in ((record or {}).get("members") or {}).values():
        if isinstance(m, dict) and m.get("corpse_view") is True and cp is not None and pt(m.get("pos")) is not None \
                and d3(pt(m["pos"]), cp) <= cfg["loot_yd"]:
            return count + 1
    return count


def saw_can(record, now_ts=None):
    """3.4's baseline: [(corpse id, member)] for each member who sees a corpse's can in this record with his own
    corpse_view true (corpses[].can only comes from such looks, 3.6)."""
    members = (record or {}).get("members") or {}
    out = []
    for c in (record or {}).get("corpses") or []:
        for n in (c or {}).get("can") or []:
            if (members.get(n) or {}).get("corpse_view") is True:
                out.append((str(c.get("id")), n))
    return out


def hand_looted(cid, who, record, seen_can_t, our_loot_t):
    """3.4 Y4: somebody looted by hand the corpse loot+ plans for `who`: he saw its can before (seen_can_t: the time
    of that record, None: never -> never Y4), loot+ has had nobody loot it since (our_loot_t None or older than that),
    and in this record, with his corpse_view true, he sees the corpse without can or with looted true. A record
    without his corpse_view, or in which he does not see it at all (line of sight), says nothing."""
    if seen_can_t is None or (our_loot_t is not None and our_loot_t >= seen_can_t):
        return False
    m = ((record or {}).get("members") or {}).get(who) or {}
    if m.get("corpse_view") is not True:
        return False
    c = next((c for c in (record or {}).get("corpses") or [] if str((c or {}).get("id")) == str(cid)), None)
    if c is None or who not in (c.get("seen_by") or []):
        return False
    return who not in (c.get("can") or []) or who in (c.get("looted") or [])


def _looter_reason(name, corpse, record, main, cfg, recent):
    """Why `name` cannot loot this corpse now (member state, reach, the walk past a mob, his escort's walk), or None."""
    members = (record or {}).get("members") or {}
    m = members.get(name)
    why = member_reason(m) or reach_reason(m, corpse, cfg)
    if why:
        return why
    mobs = (record or {}).get("mobs")
    why = line_reason(pt(m["pos"]), pt(corpse["pos"]), mobs, cfg, recent)
    if why:
        return why
    esc = escort_for(name, corpse["pos"], main, record, cfg)
    if esc:
        em = members.get(esc)
        why = member_reason(em) or line_reason(pt(em["pos"]), pt(corpse["pos"]), mobs, cfg, recent)
        if why:
            return f"陪走的 {esc}：{why}"
    return None


FULL_WHY = "包满：没有空格够的人能捡"      # 5.3: everyone who could loot it is known to be short of room
# Supervisor msg_06691eefe720 (small-6, the free for all's first looter only):
NEAR_YD = 15.0         # 1: among the members within this of the corpse (and no escort needed) the most free slots
MAIN_KEEP_FREE = 4     # 2: the main keeps this many free slots (Supervisor msg_33068adefa11: usable_free)
# Supervisor msg_33068adefa11 ("quest items exempt"; the reviewer's reading, Supervisor: every loot loot+ sends the
# main because he himself needs a quest item): the rules whose loot takes the main's free slots as they are, his 4
# kept ones too: the first looter's quest rule (a single-drop quest item for the lowest have / need), a later
# looter's per-person quest item he needs (his own share: nobody else can take it), and a corpse that is his anyway
# (master / group / round robin: nobody else may loot it). The runner's hand-over of what did not fit (_give_left)
# marks its step 1 task the same way when it picks one who needs a quest item of it (for_quest). learn, rest and the
# hand-over's step 2 keep free - 4.
RAW_FREE_RULES = ("drops", "per_person", "master", "owner")


def usable_free(n, main, f):
    """Supervisor msg_33068adefa11: the free slots loot+ may fill for a member: the run's main keeps MAIN_KEEP_FREE
    (4) of his, so his are f - 4 (0 at least); anyone else's are f; None (not known) stays None. Every loot loot+
    gives the main goes by this (the first looter's gate and ranking, his learning-period share, the rest, the
    hand-over of what did not fit by the most free slots, the need for a vendor), but for RAW_FREE_RULES and the
    hand-over's quest step (the main sent because he himself needs a quest item: his free slots as they are)."""
    if f is None or n != main:
        return f
    return max(0, f - MAIN_KEEP_FREE)


def main_free_text(n, f, need=None):
    """The why's words for the main's free slots: "Owentank 空格 10，可用 6"; with need and too few usable: "Owentank
    空格 5，可用 1 < 2，主力不拾"."""
    u = max(0, f - MAIN_KEEP_FREE)
    return f"{n} 空格 {f}，可用 {u}" + (f" < {need}，主力不拾" if need is not None and u < need else "")


def first_looter(corpse, record, main, cfg, needs=None, drops=None, recent=False, method=None, free=None):
    """5.2: the first looter of a corpse (takes the money and the shared items).
    -> {"who", "rule" ("master" / "owner" / "drops" / "near_free" / "nearest"), "quest", "why"} or {"who": None,
    "why", "full"?}. needs: {member: needs_of(...)}. why: the text of the pick for the start line's tasks and the
    summary (Supervisor msg_06691eefe720 3), e.g. "选 Owenheal：空格 22 最多（15 码内）".
    method (the run's loot method, config.loot_method; Supervisor msg_bba252347100): on a free for all (the default)
    the corpse's loot_owner is not looked at (phase 1a: it is the first to hit, on a free for all too); only a member
    who sees its "can loot" (corpse["can"]: from his own corpse_view looks, 3.6) is picked (one who does not see can
    has nothing to take there, review-lootplus-design-followup item 3). Supervisor msg_06691eefe720: a single-drop
    quest item's lowest have / need first (rule "drops", as before), else the most free slots among the members within
    NEAR_YD of the corpse who need no escort there (escort_for; rule "near_free"; free not known after every one
    known; equal free: the rule of before, Owentank / Owenlight / Owenblade first, then the nearest), not drinking;
    only when that leaves nobody, the rule of before: the nearest of
    Owentank / Owenlight / Owenblade (not drinking), then Owenheal / Owenfrost, an escort as needed (rule "nearest").
    The main keeps MAIN_KEEP_FREE (4) free slots (Supervisor msg_33068adefa11): his usable free slots (usable_free:
    free - 4) are what the gate (min_free) and the ranking look at, but for a quest item (rule "drops": his free slots
    as they are, the why says so: "（Owentank 空格 4，可用 0，任务物品不留 4 格）"); too few usable: no first looter
    ("Owentank 空格 5，可用 1 < 2，主力不拾"); his free and usable slots are added to every other why ("；Owentank 空格 6，
    可用 2"); nobody else: no pick with that why, full (the corpse is given up for room: the runner looks at the
    party's room, need_vendor). Room first (5.3): tier 0 free slots
    known and enough, then 1 not known, each rule tried in tier order, the rule of before ("nearest") included: one
    within NEAR_YD whose free slots are not known comes after one known to have room outside it or needing an escort
    (review-small5-small6-20261210 low 2; "选 Owenblade：15 码内不用陪走的人空格都读不到，选空格读得到的里最近的（26 码）");
    one known to be short of room is never picked
    (loot+ never destroys an item, msg_6391c15f140f): when that leaves nobody, "why" is FULL_WHY and "full" True.
    free: {member: free slots now} over the record's (runner: what loot+ made him take since).
    Another method: the corpse's owner (corpse_owner) is the first looter (the corpse is his), can or not: on master
    loot the config's master looter (rule "master"), on group / round robin its loot_owner (rule "owner"); known to
    be short of room: nobody ("包满：尸体归 X", full)."""
    members = (record or {}).get("members") or {}
    need = bags.need_free("first", cfg)
    owner = corpse_owner(corpse, method, cfg)
    if owner:
        if owner not in MEMBERS:
            return {"who": None, "why": f"拾取者 {owner} 不在队伍里"}
        why = _looter_reason(owner, corpse, record, main, cfg, recent)
        if why:
            return {"who": None, "why": f"{owner}：{why}"}
        f = _free_of(owner, members, cfg, free)
        if f is not None and f < need:
            return {"who": None, "why": f"包满：尸体归 {owner}", "full": True}
        return dict(_task_head(owner, "master" if method == MASTER else "owner", "first", quest=False, record=record),
                    why=f"选 {owner}：尸体归他（{method}）")
    can = set(corpse.get("can") or ())
    single = single_drops(drops, corpse.get("entry"))
    picks, late, short, kept, note = [], [], False, None, None
    for n in MEMBERS:
        if n not in can or _looter_reason(n, corpse, record, main, cfg, recent) is not None:
            continue
        f = _free_of(n, members, cfg, free)
        if f is not None and f < need:
            short = True
            continue
        u = usable_free(n, main, f)            # msg_33068adefa11: the main's free - 4
        tier = 1 if f is None else 0
        d = d3(pt(members[n]["pos"]), pt(corpse["pos"]))
        i = MEMBERS.index(n)
        nd = (needs or {}).get(n) or {}
        # msg_adabd22f49ee (a): only who needs it, his quest not full (have < need); his free slots as they are, the
        # main's 4 kept ones too (msg_33068adefa11: a quest item, RAW_FREE_RULES)
        hits = [e for iid in single if iid in nd for e in nd[iid] if open_need(e)]
        if hits:
            e = min(hits, key=_ratio)
            picks.append((tier, 0, _ratio(e), d, i, n, "drops",
                          f"选 {n}：任务物品 Q{e.get('quest')} {e.get('have')}/{e.get('need')} 最低"
                          + (f"（{main_free_text(n, f)}，任务物品不留 {MAIN_KEEP_FREE} 格）"
                             if n == main and f is not None else "")))
        if drinking(members.get(n)):
            continue
        if n == main and f is not None:
            note = main_free_text(n, f, need)
            if u < need:
                kept = note                     # msg_06691eefe720 2, msg_33068adefa11: "可用 1 < 2，主力不拾"
                continue
        esc = escort_for(n, corpse["pos"], main, record, cfg)
        if d <= NEAR_YD and esc is None:      # equal free: the rule of before (the tank side first, the nearest)
            picks.append((tier, 1, -u if u is not None else 0, 0 if n in STILL else 1, d, i, n, "near_free",
                          f"选 {n}：空格 {f}" + (f"，可用 {u}" if n == main else "") + f" 最多（{NEAR_YD:.0f} 码内）"
                          if u is not None else f"选 {n}：空格读不到（{NEAR_YD:.0f} 码内）"))
        late.append((tier, 2, 0 if n in STILL else 1, d, i, n, "nearest", (d, esc)))
    if not picks and not late:
        if kept:          # msg_33068adefa11 item 4: the corpse is given up for room (his kept slots): full
            return {"who": None, "why": kept + (f"；{FULL_WHY}" if short else ""), "full": True}
        return {"who": None, "why": FULL_WHY, "full": True} if short else {"who": None, "why": "没有能拾取的人"}
    # the free-slot tier first across all three (review-small5-small6 low 2): one within 15 yd whose free slots are
    # not known never beats one known to have room outside it or needing an escort
    best = min(picks + late)
    who, rule, why = best[-3], best[-2], best[-1]
    if rule == "nearest":
        d, esc = why
        why = (f"选 {who}：" + (f"{NEAR_YD:.0f} 码内不用陪走的人空格都读不到，选空格读得到的里最近的"
                               if any(p[1] == 1 for p in picks) else f"{NEAR_YD:.0f} 码内没有不用陪走的人能拾，选最近的")
               + f"（{d:.0f} 码" + (f"，{esc} 陪走" if esc else "") + "）")
    # the main's free and usable slots in every why but the quest rule's (msg_33068adefa11): who else was picked, or
    # him by the rule of before; his near_free why has them already
    if note and rule != "drops" and not (who == main and rule == "near_free"):
        why += f"；{note}"
    return dict(_task_head(who, rule, "first", quest=rule == "drops", record=record), why=why)


def corpse_owner(corpse, method, cfg):
    """Whose a corpse is under the run's loot method (12.6) -> a name, or None (nobody's: the first looter is picked by
    can). A free for all (the default): nobody's (the record's loot_owner is the first to hit, phase 1a). Master loot
    (review-lootplus-1b item 2): the master looter of the config (master_looter, default Owentank), not the
    loot_owner (the first to hit there too); a live loot reply of his with master_loot checks it (runner: the corpse
    line's master_checked). Group / round robin / need before greed: the loot_owner (whether he is the one with the
    right to loot there is not checked on the server yet: phase 1b's list)."""
    method = method or FFA
    if method == FFA:
        return None
    if method == MASTER:
        return (cfg or {}).get("master_looter") or None
    return corpse.get("loot_owner") or None


def _free_of(n, members, cfg, free=None):
    """His free slots: free[n] when given (the runner's count now), else the record's bag read (None: not known)."""
    if free is not None and n in free:
        return free[n]
    return _free(members.get(n), cfg)


def _task_head(who, rule, kind, quest, record=None, partial=False):
    """A task: partial (an own share with a stack of it not full) needs no free slot (5.3)."""
    m = ((record or {}).get("members") or {}).get(who) or {}
    return {"who": who, "rule": rule, "kind": kind, "quest": quest, "partial": partial or None,
            "drinking": drinking(m)}


def reply_method(reply):
    """3.8 / 12.6: the loot method one loot reply shows (loot_reply's dict): master_loot -> "master", rolling ->
    "group", a round_robin leftover -> "round_robin"; nothing of these -> None (a free for all shows nothing)."""
    r = reply or {}
    if r.get("master_loot"):
        return "master"
    if r.get("rolling"):
        return "group"
    if any(isinstance(x, dict) and x.get("reason") == "round_robin" for x in r.get("remaining") or ()):
        return "round_robin"
    return None


# what a loot reply shows under each configured method too: rolls under need before greed; round robin leftovers
# below the threshold of group, need before greed and master loot (3.8)
SHOWN_UNDER = {"group": ("group", "need_before_greed"),
               "round_robin": ("round_robin", "group", "need_before_greed", "master"),
               "master": ("master",)}


def method_conflict(method, shown):
    """The loot method a reply showed (reply_method) is not what the run takes (the config's, or what an earlier
    reply showed) -> True (a method warning; the run goes on by the reply's)."""
    return shown is not None and method not in SHOWN_UNDER.get(shown, (shown,))


def capped_left(remaining, items):
    """Review item 7: the leftovers whose loot would bind something irreversibly to the looter (bind on pickup and
    rare or better, or quality / binding not known: gear.capped_item) -> their ids."""
    return [i for i in (item_id(x) for x in remaining or ()) if i is not None and capped_item(info_of(items, i))]


def drop_ids(drops, entry):
    """Every item id the learnt drop table has seen this kind of mob drop (once per corpse or once per member)."""
    seen = (drops or {}).get(str(entry)) or {}
    return {i for i in (item_id(k) for k in seen) if i is not None}


def forgone_shares(corpse, first, needs, done=(), remaining=(), drops=None):
    """5.2: the quest shares given up when a corpse is closed: each member who sees its can (not the first looter, not
    done) and whose needs are known and not empty, with the items of his needs the drop table has seen this entry drop
    or the first looter's remaining holds ([] when not known: only the member is written)."""
    known = drop_ids(drops, corpse.get("entry")) | {i for i in (item_id(x) for x in remaining or ()) if i is not None}
    out = []
    for n in MEMBERS:
        nd = (needs or {}).get(n)
        if n not in (corpse.get("can") or []) or n == first or n in done or not nd:
            continue
        out.append({"who": n, "items": sorted(i for i in nd if i in known)})
    return out


def after_looters(corpse, first, record, main, cfg, needs=None, done=(), remaining=(), items=None, quest_ids=(),
                  inventories=None, drops=None, recent=False, pending=(), suggest=None, free=None, learn_sent=0):
    """5.2, after the first looter is done (corpse: as the next record shows it, can from the corpse_view looks only).
    Supervisor msg_adabd22f49ee (b): seeing can is no longer enough; of those who still see it only these go for a
    share of their own: one who needs (open_need: have < need) an item the drop table has seen this kind of mob drop
    once per member (rule "per_person"), or, while this kind is still learnt (learning: no per-person item known, fewer
    than LEARN_CORPSES corpses in a row tried without one, learn_sent: this run's corpses of this kind already sent for
    learning counted too, review-small5-small6-20261210 low 4), one with an open collect objective (rule "learn"); nobody
    else ("not_sent", each with why). Of those not sent, the one with the most usable free slots goes when what is left
    (remaining: item ids from the first looter's loot reply) is of a kind worth keeping (bags.kept_kind; rule "rest",
    as before). The main's usable free slots are free - 4 (usable_free, Supervisor msg_33068adefa11): the rest's
    ranking, and his own share's and the rest's why say them ("；Owentank 空格 6，可用 2"); his per-person quest share
    takes his free slots as they are (RAW_FREE_RULES: a quest item he himself needs), its why says so ("；Owentank 空格
    4，可用 0，任务物品不留 4 格"); free: {member: free slots
    now} over the record's (runner: what loot+ made him take since); whether his share fits is the runner's _room.
    A later looter's task is "quest" (a quest item: it cuts his drink, 5.2) when the drop table has seen
    this entry drop an item of his needs or the first looter's remaining holds one; "partial" when he has a stack not
    full of every item of his share (no slot needed). Each task has its why ("派 Owenheal：..."). A leftover not in
    the item cache whose item_info is still to come (pending): nobody goes yet ("wait"). When what is
    left holds a capped item (capped_left: a known rare+ bind-on-pickup one, or one of unknown quality / binding),
    the corpse is closed to everyone (review-lootplus-design-followup item 4, msg_7de0ed53b6b9): nobody else loots it,
    a quest share included; each capped item gives a manual entry {"item", "name", "corpse", "suggest" (suggest(item
    id) -> who 5.5 would give it to, or None), "why", "forgone" (forgone_shares)}.
    -> {"tasks", "skipped": [{"who", "why"}] (who cannot go: state, reach, a mob on the way), "not_sent": [{"who",
    "why"}], "manual", "wait": [item ids still to come] or [], "closed": bool}."""
    members = (record or {}).get("members") or {}
    out = {"tasks": [], "skipped": [], "not_sent": [], "manual": [], "wait": [], "closed": False}
    left = [i for i in (item_id(x) for x in remaining or ()) if i is not None]
    waiting = [i for i in left if info_of(items, i) is None and i in set(pending or ())]
    if waiting:
        out["wait"] = waiting
        return out
    locked = capped_left(left, items)
    if locked:
        why = "剩下有蓝色拾取绑定（或品质 / 绑定读不到）：这具尸体对所有人关闭，待人工分配"
        out["closed"] = True
        out["skipped"] = [{"who": n, "why": why} for n in MEMBERS if n in (corpse.get("can") or []) and n != first
                          and n not in done]
        forgone = forgone_shares(corpse, first, needs, done, left, drops)
        out["manual"] = [{"item": i, "name": (info_of(items, i) or {}).get("name"), "corpse": corpse.get("id"),
                          "corpse_name": corpse.get("name"), "suggest": suggest(i) if suggest else None, "why": why,
                          "forgone": forgone} for i in locked]
        return out
    entry = corpse.get("entry")
    single = single_drops(drops, entry)
    per = per_person_ids(drops, entry)
    learn = learning(drops, entry, learn_sent)
    proof = drop_ids(drops, entry) | set(left)
    fm = _free_of(main, members, cfg, free)              # msg_33068adefa11: the main's free and usable slots
    mnote = f"；{main_free_text(main, fm)}" if fm is not None else ""
    idle = []                                            # [(member, why not sent)]
    for n in MEMBERS:
        if n not in (corpse.get("can") or []) or n == first or n in done:
            continue
        why = _looter_reason(n, corpse, record, main, cfg, recent)
        if why:
            out["skipped"].append({"who": n, "why": why})
            continue
        op = open_needs((needs or {}).get(n))
        mine = sorted(i for i in op or {} if i in per)
        if mine:
            e = min((x for i in mine for x in op[i]), key=_ratio)
            partial = bags.partial_stack((inventories or {}).get(n), mine, items)
            t = _task_head(n, "per_person", "own", quest=True, record=record, partial=partial)
            t["why"] = (f"派 {n}：掉落表记着这种怪按人掉 {e.get('name') or mine[0]}，他需要"
                        f"（Q{e.get('quest')} {e.get('have')}/{e.get('need')}）"
                        + (f"{mnote}，任务物品不留 {MAIN_KEEP_FREE} 格" if n == main and mnote else ""))
            out["tasks"].append(t)
        elif learn and op:
            own = [iid for iid in op if iid not in single]
            partial = bool(own) and bags.partial_stack((inventories or {}).get(n), own, items)
            t = _task_head(n, "learn", "own", quest=any(i in proof for i in op), record=record, partial=partial)
            t["why"] = (f"派 {n}：学习期（" + ("重开（有人接了新的收集任务），" if learn_reopened(drops, entry) else "")
                        + f"这种怪还没学到按人掉的东西，已连续 {learn_misses(drops, entry)}/{LEARN_CORPSES}"
                        " 具没人拾到" + (f"，这一轮已派 {learn_sent} 具" if learn_sent else "")
                        + "），他有没完成的收集任务" + (mnote if n == main else ""))
            out["tasks"].append(t)
        elif op is None:
            idle.append((n, "不派：任务日志读不到"))
        elif not op:
            idle.append((n, "不派：没有没完成的收集任务"))
        elif per:
            idle.append((n, "不派：掉落表里这种怪按人掉的东西他都不需要"))
        elif entry is None:
            idle.append((n, "不派：不知道是哪种怪（没有 entry），学不了掉落表"))
        elif learn_misses(drops, entry) < LEARN_CORPSES:     # review low 4: this run's corpses used the period up
            idle.append((n, f"不派：学习期的 {LEARN_CORPSES} 具这一轮已派满（连续 {learn_misses(drops, entry)} 具没人拾到，"
                            f"这一轮又派了 {learn_sent} 具）"))
        else:
            idle.append((n, f"不派：这种怪没有按人掉的东西（连续 {LEARN_CORPSES} 具没人拾到，学习期已过）"))
    rest = None
    if idle and any(bags.kept_kind(i, items, quest_ids) for i in left):
        room = {n: usable_free(n, main, _free_of(n, members, cfg, free)) for n, _ in idle}
        rest = max(room, key=lambda k: (room[k] if room[k] is not None else -1, -MEMBERS.index(k)))
        t = _task_head(rest, "rest", "own", quest=False, record=record)
        t["why"] = (f"派 {rest}：剩下的东西值得捡，他" + ("可用" if rest == main and fm is not None else "") + "空格最多"
                    + (mnote if main in room else ""))
        out["tasks"].append(t)
    for n, why in idle:
        if n == rest:
            continue
        if left:
            why += f"（剩下的东西给了 {rest}）" if rest else "（剩下的东西不在禁止名单的类别里）"
        out["not_sent"].append({"who": n, "why": why})
    return out


def drink_step(task, drinking_now, others_busy, waited_s, cfg):
    """5.2 / 11.1 item 6 for a member's next task: "go", "wait" or "skip". A drinking member goes last: he waits while
    anyone else still has work, then up to drink_wait_s; after that only a quest item cuts his drink (go), money and
    the rest do not (skip)."""
    if not drinking_now:
        return "go"
    if others_busy or waited_s < cfg["drink_wait_s"]:
        return "wait"
    return "go" if task.get("quest") else "skip"


def filter_corpses(record, main, cfg, done_ids=(), recent=False):
    """3.6 / 3.7 -> (corpses to loot, nearest the main first, each with "yd"; skipped [{"id", "name", "why"}]).
    Left out without a line: corpses done this run (done_ids), not the party's (no loot_owner of ours and nobody of
    us sees can), nothing left for us. Skipped with a reason: another map, farther than loot_yd from the main, a living
    hostile near it (enemy_reason)."""
    members = (record or {}).get("members") or {}
    mm = members.get(main)
    mp = pt((mm or {}).get("pos"))
    if mp is None:
        return [], [{"id": None, "name": None, "why": "主力位置读不到"}]
    done = {str(i) for i in done_ids or ()}
    out, skipped = [], []
    for c in (record or {}).get("corpses") or []:
        if not isinstance(c, dict) or c.get("id") is None:
            continue
        cid = str(c["id"])
        if cid in done:
            continue
        can = [n for n in c.get("can") or [] if n in MEMBERS]
        owner = c.get("loot_owner")
        if owner not in MEMBERS and not can:
            continue                                   # not the party's kill
        if not can and (owner in (c.get("seen_by") or []) or c.get("looted")):
            continue                                   # nothing left for us
        cp = pt(c.get("pos"))
        name = c.get("name")
        why = None
        if cp is None:
            why = "位置读不到"
        elif c.get("map") is not None and mm.get("map") is not None and c.get("map") != mm.get("map"):
            why = "别的地图"
        elif d3(cp, mp) > cfg["loot_yd"]:
            why = f"离主力 {d3(cp, mp):.0f} 码"
        else:
            why = enemy_reason(cp, record.get("mobs"), cfg, recent)
        if why:
            skipped.append({"id": cid, "name": name, "why": why})
            continue
        out.append(dict(c, id=cid, can=can, pos=cp, yd=round(d3(cp, mp), 1)))
    out.sort(key=lambda c: (c["yd"], c["id"]))
    return out, skipped


def plan_run(record, main, cfg, party_items=None, now=0.0, drops=None, done_ids=(), recent=False, trades=None,
             method=None, free=None):
    """5.1: one run's plan. -> {"corpses": [...], "tasks": [{"corpse", "name", "entry", "pos", "who", "rule", "kind",
    "quest", "drinking", "escort"}], "skipped": [{"id", "name", "why", "full"?}]}; tasks nearest the main first, a
    drinking member's last. full: nobody who could loot that corpse has room (5.3).
    The second looters of a corpse come later from after_looters, once its first looter is done. trades: the guards'
    data/trade/<member>.json files (with_trades: a member in a water hand-off is not sent). method / free: as
    first_looter (the run's loot method; each member's free slots now)."""
    record = with_trades(record, trades)
    corpses, skipped = filter_corpses(record, main, cfg, done_ids, recent)
    needs = {n: needs_of(party_items, n, now, cfg["quests_max_age_s"]) for n in MEMBERS}
    tasks = []
    for c in corpses:
        h = first_looter(c, record, main, cfg, needs, drops, recent, method=method, free=free)
        if h.get("who") is None:
            skipped.append({"id": c["id"], "name": c.get("name"), "why": h["why"], **({"full": True} if h.get("full")
                                                                                     else {})})
            continue
        tasks.append(dict(h, corpse=c["id"], name=c.get("name"), entry=c.get("entry"), pos=c["pos"],
                          escort=escort_for(h["who"], c["pos"], main, record, cfg)))
    tasks.sort(key=lambda t: t["drinking"])              # stable: nearest first, drinkers last
    return {"corpses": corpses, "tasks": tasks, "skipped": skipped}


def queues(tasks):
    """The plan's tasks per member, in plan order (members work at the same time)."""
    out = {}
    for t in tasks:
        out.setdefault(t["who"], []).append(t)
    return out


# ---------------------------------------------------------------- the summary line (7.1, 11.2)

def money_text(copper):
    """37 -> "37 铜", 12345 -> "1 金 23 银 45 铜"."""
    if not isinstance(copper, int) or isinstance(copper, bool) or copper <= 0:
        return ""
    g, s, c = copper // 10000, copper // 100 % 100, copper % 100
    return " ".join(f"{v} {u}" for v, u in ((g, "金"), (s, "银"), (c, "铜")) if v)


def quest_text(name, quest, have, need, count=1):
    """11.2: "Murloc Head（Q559 4→5/10）" (have before → after / need)."""
    after = have + count if isinstance(have, int) and isinstance(count, int) else have
    if isinstance(need, int) and isinstance(after, int):
        after = min(after, need)
    return f"{name}（Q{quest} {have}→{after}/{need}）"


def match_quests(got, needs):
    """The items one member got, each with the quest it counts for (the lowest have / need first) -> [{"id",
    "name", "count", "quest"?: {"quest", "have", "need"}}]."""
    out = []
    for it in got or []:
        iid = item_id((it or {}).get("id"))
        e = dict(it)
        hits = (needs or {}).get(iid) or []
        if hits:
            q = min(hits, key=_ratio)
            e["quest"] = {"quest": q.get("quest"), "have": q.get("have"), "need": q.get("need")}
        out.append(e)
    return out


def _item_text(it):
    name = it.get("name") or str(it.get("id"))
    cnt = it.get("count") if isinstance(it.get("count"), int) else 1
    q = it.get("quest")
    if q:
        return quality_tag(it) + quest_text(name, q.get("quest"), q.get("have"), q.get("need"), cnt)
    return quality_tag(it) + (f"{name} x{cnt}" if cnt > 1 else name)


# Supervisor msg_beb3531da368 (display only): each looted corpse says who looted it, the corpse with its level and the
# items with their counts, equipment with its quality: "Owenblade 拾 Worg (L18)：Worg Fang x2、[绿] Feral Leggings".
# A value not known is left out (no "(L?)", no "[?]").
QUALITY_TAG = {0: "灰", 1: "白", 2: "绿", 3: "蓝", 4: "紫"}     # poor / common / uncommon / rare / epic
GEAR_CLASSES = ("armor", "weapon")                             # equipment (item_info's class): its quality is said


def level_of(v):
    """A mob's level as the record (corpses[].level, from the look) or the sightings cache gives it -> an int above
    0, else None (not known)."""
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None


def corpse_text(name, level=None, cid=None):
    """Which corpse, for the text: its mob name with its level when known, "Worg (L18)"; the level not known: "Worg"
    (never "(L?)"); no name: its id."""
    n = name if name else (cid if cid is not None else "?")
    lv = level_of(level)
    return f"{n} (L{lv})" if lv is not None else str(n)


def item_marks(it, items):
    """What is known of a looted item beyond its name and count, for the text and the corpse line -> {"quality": 0-6,
    "class": item_info's class} with the keys known only ({} when nothing is). The quality: the item's own (a loot
    reply's, should it carry one; the tool's description lists none) else the item cache's (items: data/lootplus/
    items.json, the orca import and the item_info replies loot+ already asks for each item it has not seen); the
    class: the item's own else the cache's. No game call here."""
    it = it if isinstance(it, dict) else {}
    info = info_of(items, it.get("id"))
    q = quality_of(it)
    if q is None:
        q = quality_of(info)
    c = it.get("class") if isinstance(it.get("class"), str) and it.get("class") else (info or {}).get("class")
    out = {}
    if q is not None:
        out["quality"] = q
    if isinstance(c, str) and c:
        out["class"] = c
    return out


def quality_tag(it):
    """"[绿] " for a piece of equipment (class armor / weapon) whose quality is known and one of poor .. epic; "" for
    anything else (not equipment, or its quality not known: no "[?]")."""
    q = (it or {}).get("quality")
    if (it or {}).get("class") not in GEAR_CLASSES or not isinstance(q, int) or isinstance(q, bool) \
            or q not in QUALITY_TAG:
        return ""
    return f"[{QUALITY_TAG[q]}] "


def merged_items(items):
    """One corpse's items, those of the same id (and name) put together with their counts added (how many)."""
    out, at = [], {}
    for it in items or []:
        if not isinstance(it, dict):
            continue
        cnt = it.get("count") if isinstance(it.get("count"), int) and not isinstance(it.get("count"), bool) else 1
        key = (it.get("id"), it.get("name")) if it.get("id") is not None else None
        if key is not None and key in at:
            at[key]["count"] += cnt
            continue
        e = dict(it, count=cnt)
        out.append(e)
        if key is not None:
            at[key] = e
    return out


def summary_text(run):
    """7.1 / 11.2: one run's summary line, e.g. "拾取 #12（自动，3 具，8.4 秒）：Owentank 拾 Murloc (L10)：37 铜、Murloc Eye x2；
    Owenheal 拾 Murloc (L10)：Murloc Head（Q559 4→5/10）；没拾取：Bluegill Forager (L9)（Owenblade：20 码内有活着的敌人）；
    需要卖店：五个人的背包都满了".
    run: {"n", "why", "corpses", "secs", "dry_run", "got": [{"who", "corpse" (its name), "id", "level", "gold",
    "items": [{"id", "name", "count", "quest"?, "quality"?, "class"?}], "pick"? (why he was its first looter,
    first_looter's why: Supervisor msg_06691eefe720 3)}] (one per member and corpse looted, in loot
    order; an entry without corpse and id: the older form "Owentank 37 铜、..."), "unsure": [{"name", "to", "why"}],
    "manual": [gear.manual_entry / after_looters' entries, "corpse_name" and "level" when known], "skipped": [{"name",
    "level", "who", "why"}], "vendor": the need-a-vendor text or None (5.3)}. Supervisor msg_beb3531da368: one part per
    corpse looted, "<who> 拾 <corpse_text>：<money>、<items>", the items of one id together (merged_items), equipment
    with its quality (quality_tag). small-10 c: "retry" {"n", "max", "after_run", "after_yield"} (an automatic run's
    retry after a yield) -> "自动重试 1/2，#1 让位 Y3 之后" at the head."""
    head = [WHY_LABEL.get(run.get("why"), str(run.get("why") or ""))]
    r = run.get("retry")
    if isinstance(r, dict):
        head = [f"{head[0]} {r.get('n')}/{r.get('max')}", f"#{r.get('after_run')} 让位 {r.get('after_yield')} 之后"]
    if run.get("dry_run"):
        head.insert(0, "演练")
    head.append(f"{run.get('corpses', 0)} 具")
    if isinstance(run.get("secs"), (int, float)):
        head.append(f"{run['secs']:.1f} 秒")
    parts = []
    for g in run.get("got") or []:
        bits = [money_text(g.get("gold"))] + [_item_text(i) for i in merged_items(g.get("items"))]
        bits = [b for b in bits if b]
        if not bits:
            continue
        if g.get("corpse") or g.get("id") is not None:
            parts.append(f"{g.get('who')} 拾 {corpse_text(g.get('corpse'), g.get('level'), g.get('id'))}："
                         + "、".join(bits) + (f"（{g['pick']}）" if g.get("pick") else ""))
        else:
            parts.append(f"{g.get('who')} " + "、".join(bits))
    for u in run.get("unsure") or []:
        parts.append(f"拿不准：{u.get('name')} 给 {u.get('to')}（{u.get('why')}）")
    for m in run.get("manual") or []:
        body = m.get("corpse_name") or m.get("corpse")
        where = [f"尸体 {corpse_text(body, m.get('level'))}" if body else None,
                 f"建议给 {m['suggest']}" if m.get("suggest") else None]
        where = "，".join(w for w in where if w)
        parts.append(f"待人工分配：{m.get('name') or m.get('item')}" + (f"（{where}）" if where else ""))
    sk = [f"{corpse_text(s.get('name'), s.get('level'), s.get('id'))}（" + (f"{s['who']}：" if s.get("who") else "")
          + f"{s.get('why')}）" for s in run.get("skipped") or []]
    if sk:
        parts.append("没拾取：" + "、".join(sk))
    if run.get("vendor"):
        parts.append(str(run["vendor"]))
    return f"拾取 #{run.get('n')}（{'，'.join(head)}）：" + ("；".join(parts) if parts else "没捡到东西")
