"""The water hand-off (2026-12-08, docs/design-water-handoff-20261208.md; Supervisor for the user, msg_91887208d47a:
"1) 同意加开交易/放物品/核对后接受/取消四个动作，收方核对规则照你写的；2) 每次给 4 瓶、收方 <2 瓶触发、法师自留 4 瓶，可以；3) 先牧师
后骑士，可以；4) 要演练：上线前在城里人工演练一次 ... 演练通过再开自动交接。"): the files the guards hand it over with, and the check
of the trade window (trade_status) the executor runs before it accepts. Pure apart from the files: no game calls.

FILES. Each guard writes only its own data/trade/<member>.json (one writer per file, as data/marks):

    {"schema": 1, "self": "Owenfrost", "ts": 1796364240.8, "trade": {...} or null}

  the giver (Owenfrost):   {"id", "to", "to_id", "item" (item id), "name", "count", "whole", "state", "t0", "t",
                            "why"?, "unsure"?, "last"?}
                           state opening / offered / accepted while it runs; done / cancel / timeout after (unsure:
                           ended after its own accept, counted as given); last: the previous hand-off's end ({id, to,
                           state, count, name, why?, unsure?}), so a receiver still learns how its one ended when the
                           mage starts the next one in the same round (review-water-handoff-20261208 item 6)
  a receiver (Owenheal, Owenlight): {"id" (the giver's), "from", "from_id", "state", "t0", "t", "why"?}
                           state seen / opened / accepted while it runs; declined / done / end after
A guard in dry run (--dry-run) writes data/trade-dry instead and reads both directories: the live guards never act on
what a dry run only decided. A file that cannot be used (not JSON, wrong shape, "self" not its file name) is skipped on
its own. The guard rewrites its file when its part changes (the runner, decide/runner.py publish_trade).

THE TRADE WINDOW. trade_status is documented as "who you're trading with, whether the window is open, and both sides'
offered items + gold + whether each has accepted ... Returns trading:false if you're not in a trade"; only
{"trading": false} has been seen on this server (the old teamfight gear trades, 2026-11-28..12-02). The shape of an
open window is ASSUMED here and must be checked in the manual trial (docs/trial-water-handoff.md) before the switch
goes on:

    {"trading": true, "partner": {"id": "2137", "name": "Owenheal"},
     "you":  {"items": [{"id": 2136, "name": "Conjured Purified Water", "count": 4}], "gold": 0, "accepted": false},
     "them": {"items": [], "gold": 0, "accepted": false}}

  partner: under PARTNER_KEYS, a dict with "id" / "guid" and "name" (or a bare id / name); sides under MINE_KEYS /
  THEIRS_KEYS, each with a list "items" (each item "id" / "item" / "entry", "name" and a whole "count" >= 1), a gold
  key ("gold" / "money" / "copper", a number) and "accepted"; an item in a side's "not_traded" slot counts as an item
  of that side. A key that is missing is NOT given a default (review-water-handoff-20261208 item 3: a count named
  "quantity" read as 1 bottle let 20 through): no "items" list, an item without "count", a side without a gold key,
  a window-level "not_traded", anything else that cannot be read makes view() None, and None never lets a trade
  through: check() answers "unreadable" and the executor neither accepts nor cancels (it cannot tell whose trade that
  is). So a real reply whose shape differs makes every hand-off fail (and the reply text is in the action's log line,
  result "calls"); it never hands over something unchecked."""
import json
import time
from pathlib import Path

from collector import snapshot

TRADE_DIR = snapshot.ROOT / "data" / "trade"
DRY_DIR = snapshot.ROOT / "data" / "trade-dry"
SCHEMA = 1
PARTNER_KEYS = ("partner", "with", "trader")
MINE_KEYS = ("you", "mine", "self", "me")
THEIRS_KEYS = ("them", "theirs", "other", "partner_offer")
GOLD_KEYS = ("gold", "money", "copper")
ITEM_ID_KEYS = ("id", "item", "entry")
MAX_COUNT = 20     # a water stack; an expected count above this is a bad action
GIVE_ACTIVE = ("opening", "offered", "accepted")   # the giver's part while a hand-off runs
TAKE_ACTIVE = ("seen", "opened", "accepted")       # a receiver's


# ---------- the files ----------
def path_for(name, base=None):
    return Path(base or TRADE_DIR) / f"{name}.json"


def dry_dir_for(base=None):
    """Where a dry-run guard writes, next to the live directory `base`: data/trade -> data/trade-dry."""
    b = Path(base or TRADE_DIR)
    return DRY_DIR if b == TRADE_DIR else b.with_name(b.name + "-dry")


def clean(rec):
    """This guard's part (a dict of JSON values) or None."""
    if not isinstance(rec, dict):
        return None
    return json.loads(json.dumps(rec, default=str))


def write(name, rec, now=None, base=None):
    """Write this member's part (None: nothing going on). -> True when written."""
    now = time.time() if now is None else now
    return snapshot.write({"schema": SCHEMA, "self": name, "ts": round(now, 3), "trade": clean(rec)},
                          path_for(name, base))


def _read(f):
    """One file -> its JSON, None when it is gone or busy (being replaced right now); bad text raises ValueError."""
    for i in range(3):
        try:
            return json.loads(Path(f).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except PermissionError:  # Windows: being replaced
            time.sleep(0.01 * (i + 1))
    return None


def read_all(base=None, problems=None):
    """-> {member: {"ts", "trade"}} of every member's file (`base`: a directory or a list of them; a member in two of
    them: the newer file). A file that cannot be used is skipped; when `problems` (a dict) is given, file -> why."""
    out = {}
    bases = base if isinstance(base, (list, tuple)) else [base]
    for b in bases:
        d = Path(b or TRADE_DIR)
        try:
            files = sorted(d.glob("*.json"))
        except OSError:
            continue
        for f in files:
            try:
                rec = _read(f)
                if rec is None:
                    continue
                if not isinstance(rec, dict) or rec.get("self") != f.stem:
                    raise ValueError("not a trade file of this member")
                ts, part = rec.get("ts"), rec.get("trade")
                if not isinstance(ts, (int, float)) or isinstance(ts, bool) or not (part is None or isinstance(part, dict)):
                    raise ValueError("no ts / trade")
            except Exception as e:  # noqa: BLE001  one bad file must not blind every guard
                if problems is not None:
                    problems[str(f)] = f"{type(e).__name__}: {str(e)[:120]}"
                continue
            if f.stem not in out or ts > out[f.stem]["ts"]:
                out[f.stem] = {"ts": float(ts), "trade": part}
    return out


# ---------- the trade window ----------
def gid(v):
    """A unit id as text, numbers normalised ("2137", 2137, "0x859" -> "2137"); None when there is none."""
    if v is None or isinstance(v, bool) or v == "":
        return None
    if isinstance(v, int):
        return str(v)
    s = str(v).strip()
    try:
        return str(int(s, 0))
    except ValueError:
        return s or None


def _count(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _items(raw):
    """A side's item list -> [{"id", "name", "count"}], None when it cannot be read (an item without a whole count
    included: no default)."""
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return None
    out = []
    for it in raw:
        if not isinstance(it, dict):
            return None
        iid = next((it[k] for k in ITEM_ID_KEYS if it.get(k) is not None), None)
        n = it.get("count")
        if _count(n) is None or n < 1:
            return None
        name = it.get("name")
        out.append({"id": gid(iid), "name": name if isinstance(name, str) else None, "count": n})
    return out


def _side(d):
    if not isinstance(d, dict):
        return None
    items = _items(d.get("items")) if "items" in d else None
    extra = _items(d.get("not_traded")) if d.get("not_traded") not in (None, False, [], {}) else []
    if items is None or extra is None:
        return None
    gold = next((d[k] for k in GOLD_KEYS if d.get(k) is not None), None)   # no gold key: unreadable, not 0
    if not isinstance(gold, (int, float)) or isinstance(gold, bool):
        return None
    acc = d.get("accepted")
    return {"items": items + extra, "gold": gold, "accepted": acc if isinstance(acc, bool) else None}


def view(reply):
    """A trade_status reply -> {"trading": False} or {"trading": True, "partner": {"id", "name"}, "mine": side,
    "theirs": side} (side: {"items", "gold", "accepted"}); None when it cannot be read (module docstring)."""
    if isinstance(reply, str):
        try:
            reply = json.loads(reply)
        except ValueError:
            return None
    if not isinstance(reply, dict):
        return None
    if reply.get("trading") is False:
        return {"trading": False}
    if reply.get("trading") is not True:
        return None
    if reply.get("not_traded") not in (None, False, [], {}):
        return None   # a window-level "will not be traded" slot: whose it is cannot be told
    p = next((reply[k] for k in PARTNER_KEYS if reply.get(k) not in (None, "")), None)
    if isinstance(p, dict):
        pid, pname = gid(p.get("id", p.get("guid"))), p.get("name")
    elif isinstance(p, (int, str)) and not isinstance(p, bool):
        pid, pname = (gid(p), None) if gid(p) and gid(p).isdigit() else (None, str(p))
    else:
        return None
    mine = _side(next((reply[k] for k in MINE_KEYS if k in reply), None))
    theirs = _side(next((reply[k] for k in THEIRS_KEYS if k in reply), None))
    if mine is None or theirs is None:
        return None
    return {"trading": True, "partner": {"id": pid, "name": pname if isinstance(pname, str) else None},
            "mine": mine, "theirs": theirs}


def summary(v):
    """A short form of a view for the logs."""
    if v is None:
        return None
    if not v.get("trading"):
        return {"trading": False}
    s = lambda d: {"items": [[i["id"], i["name"], i["count"]] for i in d["items"]], "gold": d["gold"],  # noqa: E731
                   "accepted": d["accepted"]}
    return {"trading": True, "partner": v["partner"], "mine": s(v["mine"]), "theirs": s(v["theirs"])}


def _side_reasons(label, side, want):
    """Why this side is not what was agreed: want = [] (nothing) or [{"item", "name"?, "count"}] (that water only, at
    least one, at most count)."""
    out = []
    if side["gold"]:
        out.append(f"{label}_gold {side['gold']}")
    if not want:
        if side["items"]:
            out.append(f"{label}_items " + ", ".join(f"{i['name'] or i['id']} x{i['count']}" for i in side["items"]))
        return out
    w = want[0]
    wid, wname = gid(w.get("item")), w.get("name")
    for i in side["items"]:
        same_id = i["id"] is not None and wid is not None and i["id"] == wid
        same_name = i["name"] is not None and wname is not None and i["name"] == wname
        bad_id = i["id"] is not None and wid is not None and i["id"] != wid
        bad_name = i["name"] is not None and wname is not None and i["name"] != wname
        if bad_id or bad_name or not (same_id or same_name):
            out.append(f"{label}_item {i['name'] or i['id']}")
    total = sum(i["count"] for i in side["items"])
    if total > int(w.get("count") or 0):
        out.append(f"{label}_count {total} > {w.get('count')}")
    if total < 1:
        out.append(f"{label}_empty")
    return out


def check(v, expect):
    """Is the open window the agreed trade? expect = {"partner": id, "partner_name"?, "give": [...], "get": [...]}
    (give: what this side offers, get: what the other side offers; [] = nothing). -> (verdict, reasons):
      "unreadable"  the reply could not be read, or names no partner id: touch nothing
      "closed"      not in a trade
      "other"       a trade with someone else (another hand's): touch nothing
      "mismatch"    our partner, but not what was agreed (another item, more than the count, gold, anything on the
                    side that offers nothing): cancel it
      "ok"          accept"""
    if v is None:
        return "unreadable", ["trade_status unreadable"]
    if not v.get("trading"):
        return "closed", []
    want, pid = gid(expect.get("partner")), v["partner"]["id"]
    if pid is None:
        return "unreadable", ["no partner id"]
    if pid != want:
        return "other", [f"partner {v['partner']['name'] or pid}"]
    pname, wname = v["partner"]["name"], expect.get("partner_name")
    if pname and wname and pname != wname:
        return "other", [f"partner {pname}"]
    reasons = _side_reasons("mine", v["mine"], expect.get("give") or []) + \
        _side_reasons("theirs", v["theirs"], expect.get("get") or [])
    return ("mismatch" if reasons else "ok"), reasons
