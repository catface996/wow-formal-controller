"""Drop mode of quest items, from what loot+ has seen: one per member ("每人一份") or one per corpse ("一只怪一份").

Asked for by the wow commander (2026-12-12, after Q1204): the quest filter takes a collect quest for all five only
when each member gets his own share; a one-per-corpse item (Q1204's Forked Mudrock Tongue under round robin) goes to
1-2 members. Evidence, from loot+'s own records (nothing is called):
  - data/lootplus/drops.json: per_person true (two members got one each from one corpse) -> per_person; the learning
    period ended without one (_learn misses >= plan.LEARN_CORPSES) -> single.
  - logs/lootplus.jsonl: the "start" lines' corpses (entry, name, can: who the server lets loot it) and the "corpse"
    lines (who got which items). An item two members took from one corpse -> per_person. A kind of mob that dropped it
    whose corpses each let at most one member loot (can, ROUND_ROBIN_CORPSES of them or more) -> single (round robin:
    only the member whose turn it is can loot, so the others never get one; 2026-12-12 15:44 the Q1204 tongue corpse
    let only Owenblade loot it while all five had the quest).
  - a "corpse" line's remaining with reason round_robin (the server kept that item for the member whose turn it is:
    gold is free for all, so every member's can is set; 2026-12-12 16:36 Witherbark Witch Doctor, the Medicine Pouch
    left by Owenlight and taken by Owentank alone while all five had Q691) and one member got it -> single.
  - else unknown; "round_robin" in the answer says the party's last corpses each let one member loot at most (so a new
    item is most likely one per corpse too).

  python3 -m lootplus.dropmode [--item 5883] [--json]

prints each open collect objective of the party (data/party_items.json) with its mode, the kinds of mob seen dropping
it and how many members still need it; --item: that item only (open or not)."""
import argparse
import json
import sys
from pathlib import Path

from . import plan

ROOT = Path(__file__).resolve().parents[1]
ROUND_ROBIN_CORPSES = 3      # corpses of a kind, each lootable by one member at most, that show round robin
TEXT = {"per_person": "每人一份", "single": "一只怪一份", "unknown": "未知"}


def _lines(path):
    try:
        with Path(path).open(encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    yield r
    except OSError:
        return


def scan(lines):
    """loot+ log records -> {"kinds": {entry: {"name", "corpses", "max_can", "one_can"}}, "got": {(corpse id, item id):
    {member, ...}}, "entry_of": {corpse id: entry}, "names": {item id: name}, "cans": [len(can) per corpse, in order;
    a 1 for a corpse whose items went by turn], "rr": {item id: {corpse id, ...} it was left "round_robin" on}}. Dry-run corpse lines are skipped."""
    kinds, got, entry_of, names, seen, cans, rr = {}, {}, {}, {}, set(), [], {}
    for r in lines:
        if r.get("loot") == "start":
            for c in r.get("corpses") or []:
                cid, e = str(c.get("id")), c.get("entry")
                if not isinstance(e, int) or cid in seen:
                    continue
                seen.add(cid)
                entry_of[cid] = e
                k = kinds.setdefault(e, {"name": c.get("name"), "corpses": 0, "max_can": 0, "one_can": 0})
                n = len(c.get("can") or [])
                cans.append(n)
                k["corpses"] += 1
                k["max_can"] = max(k["max_can"], n)
                k["one_can"] += n <= 1
        elif r.get("loot") == "corpse" and r.get("ok") and not r.get("dry_run"):
            for it in r.get("remaining") or []:
                iid = plan.item_id(it.get("id"))
                if iid is not None and it.get("reason") == "round_robin":
                    rr.setdefault(iid, set()).add(str(r.get("id")))
                    names.setdefault(iid, it.get("name"))
                    cans.append(1)        # the items of this corpse went by turn: round robin
            for it in r.get("items") or []:
                iid = plan.item_id(it.get("id"))
                if iid is None:
                    continue
                names.setdefault(iid, it.get("name"))
                got.setdefault((str(r.get("id")), iid), set()).add(r.get("who"))
    return {"kinds": kinds, "got": got, "entry_of": entry_of, "names": names, "cans": cans, "rr": rr}


def round_robin(seen, last=ROUND_ROBIN_CORPSES * 5):
    """The party loots by turn: an item was seen left "round_robin" on a corpse, or the party's last `last` corpses
    (all kinds) each let one member loot at most, ROUND_ROBIN_CORPSES of them or more."""
    if seen.get("rr"):               # an item kept for the member whose turn it is: the server loots by turn
        return True
    cans = seen.get("cans") or []
    tail = cans[-last:]
    return len(tail) >= ROUND_ROBIN_CORPSES and max(tail) <= 1


def mode(item, drops, seen):
    """One item -> {"mode": per_person | single | unknown, "why", "kinds": [{"entry", "name", "corpses", "max_can"}],
    "round_robin"}."""
    item = plan.item_id(item)
    entries = {e for e in ((drops or {}).keys()) if item in plan.drop_ids(drops, e)}
    entries = {int(e) for e in entries if str(e).isdigit()}
    entries |= {seen["entry_of"][c] for (c, i) in seen["got"] if i == item and c in seen["entry_of"]}
    kinds = [dict({"entry": e}, **{k: v for k, v in (seen["kinds"].get(e) or {}).items() if k != "one_can"})
             for e in sorted(entries)]
    for e in sorted(entries):
        if item in plan.per_person_ids(drops, e):
            return {"mode": "per_person", "why": f"掉落表：{e} 一具尸体两个人各拿到一个", "kinds": kinds}
    for (c, i), who in seen["got"].items():
        if i == item and len(who) >= 2:
            return {"mode": "per_person", "why": f"日志：尸体 {c} 上 {'、'.join(sorted(who))} 各拿到一个", "kinds": kinds}
    for c in sorted((seen.get("rr") or {}).get(item) or ()):
        who = seen["got"].get((c, item)) or set()
        if len(who) == 1:
            k = seen["kinds"].get(seen["entry_of"].get(c)) or {}
            return {"mode": "single", "why": f"轮流拾取：{k.get('name') or '尸体'} {c[-4:]} 上它只留给轮到的人，"
                                             f"只有 {next(iter(who))} 拿到", "kinds": kinds}
    for e in sorted(entries):
        if plan.learn_misses(drops, e) >= plan.LEARN_CORPSES:
            return {"mode": "single", "why": f"掉落表：{e} 学习期连续 {plan.learn_misses(drops, e)} 具没人拿到第二份",
                    "kinds": kinds}
    for e in sorted(entries):
        k = seen["kinds"].get(e) or {}
        if k.get("corpses", 0) >= ROUND_ROBIN_CORPSES and k.get("max_can", 0) <= 1:
            return {"mode": "single", "why": f"轮流拾取：{k.get('name') or e} 的 {k['corpses']} 具尸体每具最多一人能拾",
                    "kinds": kinds}
    rr = round_robin(seen)
    why = ("没见过它掉" if not entries else "尸体太少") + ("；队伍现在是轮流拾取，大概率一只怪一份" if rr else "")
    return {"mode": "unknown", "why": why, "kinds": kinds, "round_robin": rr}


def open_items(party):
    """data/party_items.json -> {item id: {"name", "quests": {id: title}, "need": [member, ...]}} (not done ones)."""
    out = {}
    for n, m in ((party or {}).get("members") or {}).items():
        for c in ((m or {}).get("quests") or {}).get("collect") or []:
            iid = plan.item_id(c.get("item"))
            if iid is None or c.get("done"):
                continue
            o = out.setdefault(iid, {"name": c.get("name"), "quests": {}, "need": []})
            o["quests"][c.get("quest")] = c.get("title")
            if n not in o["need"]:
                o["need"].append(n)
    return out


def report(root=ROOT, item=None):
    """-> [{"item", "name", "quests", "need", "mode", "why", "kinds"}] (open objectives, or just `item`)."""
    root = Path(root)
    try:
        drops = json.loads((root / "data" / "lootplus" / "drops.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        drops = {}
    try:
        party = json.loads((root / "data" / "party_items.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        party = {}
    seen = scan(_lines(root / "logs" / "lootplus.jsonl"))
    want = open_items(party)
    if item is not None:
        iid = plan.item_id(item)
        want = {iid: want.get(iid) or {"name": seen["names"].get(iid), "quests": {}, "need": []}}
    out = []
    for iid, o in sorted(want.items()):
        m = mode(iid, drops, seen)
        out.append(dict({"item": iid, "name": o["name"] or seen["names"].get(iid), "quests": o["quests"],
                         "need": o["need"]}, **m))
    return out


def main(argv=None, root=ROOT):
    ap = argparse.ArgumentParser(prog="python3 -m lootplus.dropmode", description=__doc__.split("\n\n")[0])
    ap.add_argument("--item", type=int, help="one item id (open or not)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows = report(root, a.item)
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0
    for r in rows:
        qs = "、".join(f"Q{q} {t}" for q, t in r["quests"].items()) or "-"
        ks = "、".join(f"{k.get('name') or k['entry']}({k.get('corpses', 0)} 具)" for k in r["kinds"]) or "-"
        print(f"{r['item']} {r['name']}：{TEXT[r['mode']]}（{r['why']}）；任务 {qs}；需要 {len(r['need'])} 人；掉它的怪 {ks}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
