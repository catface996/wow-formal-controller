"""Who loots which corpse (docs/design-loot-plus-20261209.md 3.6, 3.7, 5.1, 5.2, 7.1 and section 11). Pure functions
over the collector's record (members, mobs, corpses), data/party_items.json and the learnt drop table; no game calls,
no files.

The record's corpses (3.6): [{id, entry, name, pos, map, level, rank, loot_owner, can: [members who see "can loot"],
looted: [members who see looted: true], seen_by: [members]}]. can is per viewer: after the first looter took the money
and the shared items, whoever still sees can has his own share (a quest item dropped once per member) or what is
left.

- filter_corpses: 3.6 (near the main, the party's, not done) and 3.7 around the corpse (enemy_reason).
- first_looter: 5.2's three rules (loot_owner; a single-drop quest item for the one with the lowest have / need; the
  nearest of Owentank / Owenlight / Owenblade with room and not drinking, then Owenheal / Owenfrost).
- after_looters: once the first looter is done, who still sees can goes (5.2); nobody goes when a leftover would bind
  irreversibly (a known rare+ bind-on-pickup item, or one of unknown quality / binding: reported for people, 11.4 and
  review item 7).
- with_trades / trading_members: a member in a water hand-off (data/trade/<m>.json still running) is not sent (review
  items 5 / 20).
- drink_step: a drinking member goes last and his drink is only cut for a quest item (11.1 item 6).
- escort_for: Owenheal / Owenfrost loot a corpse more than escort_yd from the main: the main walks along (3.7).
- plan_run: the corpses and the first looters' tasks of one run, drinkers last; summary_text: the run's summary line
  with quest progress as "Murloc Head（Q559 4→5/10）" (11.2), the sellable stacks and the "待人工分配" items."""
import math

from lootplus import bags
from lootplus.gear import capped_item
from lootplus.items import info_of, item_id

MEMBERS = ("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade")
STILL = ("Owentank", "Owenlight", "Owenblade")   # their guards do not move them out of combat: no escort needed
FOLLOWERS = ("Owenheal", "Owenfrost")            # their guards pull them back within 5 yd of the main (shared.b_follow)
BIG_RANKS = ("elite", "rare_elite", "boss")      # twice the margins (longmove.engine.BIG_RANKS)
DRINK_AURAS = ("Drink", "Food", "Refreshment")   # as collector/drinks.py and decide/trees/shared.py
WHY_LABEL = {"auto": "自动", "longmove": "长途移动", "api": "按请求"}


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
    sent to loot (member_reason) nor cleared."""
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


def single_drops(drops, entry):
    """The item ids the learnt drop table (data/lootplus/drops.json: {entry: {item id: {"per_person": bool}}}) has
    seen this kind of mob drop once per corpse (not one per member)."""
    seen = (drops or {}).get(str(entry)) or {}
    return {i for i in (item_id(k) for k, v in seen.items() if isinstance(v, dict) and v.get("per_person") is False)
            if i is not None}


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


def _sees_nothing(name, corpse):
    """He sees this corpse and it shows no "can loot" to him: nothing there for him now."""
    return name in (corpse.get("seen_by") or []) and name not in (corpse.get("can") or [])


def first_looter(corpse, record, main, cfg, needs=None, drops=None, recent=False):
    """5.2: the first looter of a corpse (takes the money and the shared items).
    -> {"who", "rule" ("owner" / "drops" / "nearest"), "clear": slots to free first (None: not known), "quest"} or
    {"who": None, "why"}. needs: {member: needs_of(...)}. Without a loot_owner, a member who sees the corpse without
    "can loot" is not picked."""
    members = (record or {}).get("members") or {}
    owner = corpse.get("loot_owner")
    if owner:
        if owner not in MEMBERS:
            return {"who": None, "why": f"拾取者 {owner} 不在队伍里"}
        why = _looter_reason(owner, corpse, record, main, cfg, recent)
        if why:
            return {"who": None, "why": f"{owner}：{why}"}
        return _task_head(owner, "owner", "first", corpse, record, cfg, quest=False)
    single = single_drops(drops, corpse.get("entry"))
    wants = []
    for n in MEMBERS:
        nd = (needs or {}).get(n) or {}
        hits = [e for iid in single if iid in nd for e in nd[iid]]
        if hits and not _sees_nothing(n, corpse) and _looter_reason(n, corpse, record, main, cfg, recent) is None:
            d = d3(pt(members[n]["pos"]), pt(corpse["pos"]))
            wants.append((min(_ratio(e) for e in hits), d, MEMBERS.index(n), n))
    if wants:
        wants.sort()
        return _task_head(wants[0][3], "drops", "first", corpse, record, cfg, quest=True)
    best = []
    for group, names in enumerate((STILL, FOLLOWERS)):
        for n in names:
            if _sees_nothing(n, corpse) or drinking(members.get(n)) or \
                    _looter_reason(n, corpse, record, main, cfg, recent) is not None:
                continue
            free = _free(members[n], cfg)
            short = free is None or free < bags.need_free("first", cfg)
            best.append((short, group, d3(pt(members[n]["pos"]), pt(corpse["pos"])), MEMBERS.index(n), n))
    if not best:
        return {"who": None, "why": "没有能拾取的人"}
    best.sort()
    return _task_head(best[0][4], "nearest", "first", corpse, record, cfg, quest=False)


def _task_head(who, rule, kind, corpse, record, cfg, quest, partial=False):
    m = ((record or {}).get("members") or {}).get(who) or {}
    free = _free(m, cfg)
    need = bags.need_free(kind, cfg, partial)
    return {"who": who, "rule": rule, "kind": kind, "quest": quest, "drinking": drinking(m),
            "clear": None if free is None else max(0, need - free)}


def capped_left(remaining, items):
    """Review item 7: the leftovers whose loot would bind something irreversibly to the looter (bind on pickup and
    rare or better, or quality / binding not known: gear.capped_item) -> their ids."""
    return [i for i in (item_id(x) for x in remaining or ()) if i is not None and capped_item(info_of(items, i))]


def after_looters(corpse, first, record, main, cfg, needs=None, done=(), remaining=(), items=None, quest_ids=(),
                  inventories=None, drops=None, recent=False):
    """5.2, after the first looter is done (corpse: as the next record shows it): who still sees can goes when his
    needs are not empty (his own share) or not known; of those whose needs are known to be empty, only the one with
    the most free slots goes, and only when what is left (remaining: item ids from the first looter's loot reply)
    falls under the forbidden list's kinds (bags.kept_kind). When what is left holds a capped item (capped_left: a
    known rare+ bind-on-pickup one, or one of unknown quality / binding), nobody else loots this corpse: it is only
    reported (11.4, review item 7). -> ([task], [{"who", "why"}], [manual entry {"item", "corpse", "suggest", "why"}])."""
    members = (record or {}).get("members") or {}
    tasks, skipped, idle = [], [], []
    locked = capped_left(remaining, items)
    if locked:
        why = "剩下有蓝色拾取绑定（或品质 / 绑定读不到）：待人工分配"
        skipped = [{"who": n, "why": why} for n in MEMBERS if n in (corpse.get("can") or []) and n != first
                   and n not in done]
        manual = [{"item": i, "name": (info_of(items, i) or {}).get("name"), "corpse": corpse.get("id"),
                   "suggest": None, "why": why} for i in locked]
        return [], skipped, manual
    single = single_drops(drops, corpse.get("entry"))
    for n in MEMBERS:
        if n not in (corpse.get("can") or []) or n == first or n in done:
            continue
        why = _looter_reason(n, corpse, record, main, cfg, recent)
        if why:
            skipped.append({"who": n, "why": why})
            continue
        nd = (needs or {}).get(n)
        if nd is None or nd:
            own = [iid for iid in (nd or {}) if iid not in single]
            partial = bool(own) and bags.partial_stack((inventories or {}).get(n), own, items)
            t = _task_head(n, "can", "own", corpse, record, cfg, quest=bool(nd), partial=partial)
            tasks.append(t)
        else:
            idle.append(n)
    if idle and any(bags.kept_kind(i, items, quest_ids) for i in remaining or ()):
        free = {n: _free(members[n], cfg) for n in idle}
        n = max(idle, key=lambda k: (free[k] if free[k] is not None else -1, -MEMBERS.index(k)))
        tasks.append(_task_head(n, "rest", "own", corpse, record, cfg, quest=False))
        idle.remove(n)
    for n in idle:
        skipped.append({"who": n, "why": "不需要（剩下的东西不在禁止名单的类别里）"})
    return tasks, skipped, []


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


def plan_run(record, main, cfg, party_items=None, now=0.0, drops=None, done_ids=(), recent=False, trades=None):
    """5.1: one run's plan. -> {"corpses": [...], "tasks": [{"corpse", "name", "entry", "pos", "who", "rule", "kind",
    "quest", "drinking", "clear", "escort"}], "skipped": [...]}; tasks nearest the main first, a drinking member's last.
    The second looters of a corpse come later from after_looters, once its first looter is done. trades: the guards'
    data/trade/<member>.json files (with_trades: a member in a water hand-off is not sent)."""
    record = with_trades(record, trades)
    corpses, skipped = filter_corpses(record, main, cfg, done_ids, recent)
    needs = {n: needs_of(party_items, n, now, cfg["quests_max_age_s"]) for n in MEMBERS}
    tasks = []
    for c in corpses:
        h = first_looter(c, record, main, cfg, needs, drops, recent)
        if h.get("who") is None:
            skipped.append({"id": c["id"], "name": c.get("name"), "why": h["why"]})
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
        return quest_text(name, q.get("quest"), q.get("have"), q.get("need"), cnt)
    return f"{name} x{cnt}" if cnt > 1 else name


def summary_text(run):
    """7.1 / 11.2: one run's summary line, e.g. "拾取 #12（自动，3 具，8.4 秒）：Owentank 37 铜、Murloc Eye x2；Owenheal
    Murloc Head（Q559 4→5/10）；清理 Owentank：Fist-sized Spinneret x3（灰）；没拾取：Bluegill Forager（Owenblade：20 码内有活着
    的敌人）". run: {"n", "why", "corpses", "secs", "dry_run", "got": [{"who", "gold", "items": [{"id", "name",
    "count", "quest"?}]}], "destroyed": [{"who", "name", "count", "rule", "tier"}], "sell": [{"who", "name", "count"}],
    "unsure": [{"name", "to", "why"}], "manual": [gear.manual_entry / after_looters' entries], "skipped": [{"name",
    "who", "why"}]}."""
    head = [WHY_LABEL.get(run.get("why"), str(run.get("why") or ""))]
    if run.get("dry_run"):
        head.insert(0, "演练")
    head.append(f"{run.get('corpses', 0)} 具")
    if isinstance(run.get("secs"), (int, float)):
        head.append(f"{run['secs']:.1f} 秒")
    parts = []
    for g in run.get("got") or []:
        bits = [money_text(g.get("gold"))] + [_item_text(i) for i in g.get("items") or []]
        bits = [b for b in bits if b]
        if bits:
            parts.append(f"{g.get('who')} " + "、".join(bits))
    verb = "会清理" if run.get("dry_run") else "清理"
    by = {}
    for d in run.get("destroyed") or []:
        label = bags.KIND_LABEL.get(d.get("rule"), d.get("rule")) + ("，值钱" if d.get("tier") == "sell" else "")
        by.setdefault(d.get("who"), []).append(f"{_item_text(d)}（{label}）")
    parts += [f"{verb} {w}：" + "、".join(xs) for w, xs in by.items()]
    sell = {}
    for s in run.get("sell") or []:
        sell.setdefault(s.get("who"), []).append(_item_text(s))
    parts += [f"可以卖 {w}：" + "、".join(xs) for w, xs in sell.items()]
    for u in run.get("unsure") or []:
        parts.append(f"拿不准：{u.get('name')} 给 {u.get('to')}（{u.get('why')}）")
    for m in run.get("manual") or []:
        where = [f"尸体 {m['corpse']}" if m.get("corpse") else None,
                 f"建议给 {m['suggest']}" if m.get("suggest") else None]
        where = "，".join(w for w in where if w)
        parts.append(f"待人工分配：{m.get('name') or m.get('item')}" + (f"（{where}）" if where else ""))
    sk = [f"{s.get('name')}（" + (f"{s['who']}：" if s.get("who") else "") + f"{s.get('why')}）"
          for s in run.get("skipped") or []]
    if sk:
        parts.append("没拾取：" + "、".join(sk))
    return f"拾取 #{run.get('n')}（{'，'.join(head)}）：" + ("；".join(parts) if parts else "没捡到东西")
