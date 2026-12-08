"""The water hand-off: Owenfrost gives conjured water to Owenheal and Owenlight by trade (2026-12-08,
docs/design-water-handoff-20261208.md; Supervisor for the user, msg_d1a875f0464e "法师造水时多造一些，给牧师和骑士也备一份",
the design approved in msg_91887208d47a: "1) 同意加开交易/放物品/核对后接受/取消四个动作，收方核对规则照你写的；2) 每次给 4 瓶、
收方 <2 瓶触发、法师自留 4 瓶，可以；3) 先牧师后骑士，可以；4) 要演练：上线前在城里人工演练一次（我安排舵手在下次进城时配合），演练
通过再开自动交接。").

THE SWITCH. Off by default: decide/config.json {"Owenfrost": {"water_handoff": true}} turns it on (decide/settings.py,
re-read when the file changes, no restart). Only the giver reads it: the receivers act on nothing but an offer in
Owenfrost's file (data/trade/Owenfrost.json), which the mage writes only while the switch is on. Turned off during a
hand-off: the mage cancels it (mage.GIVE_CANCEL "switch_off").

THE STEPS (each guard writes only its own file, decide/trade.py; one step a round, one action a round):
  giver (decide/trees/mage.py)                    receiver (this module: Owenheal, Owenlight)
  1 all of mage.GIVE_START hold -> file "opening",
    trade_open (interact the receiver)       ->   2 the offer is to it, new, fresh -> "seen", trade_open (the
                                                    executor reads trade_status first: open already -> no interact)
                                                    -> "opened"
  3 the receiver's file "opened" -> trade_offer
    (the water, count: split; none: whole stack)
    -> "offered"                               ->   4 "offered" -> trade_accept_if: the executor checks trade_status
                                                    (partner = Owenfrost by id, only that water, at most the count,
                                                    nothing of its own, no gold); agreed -> trade_accept -> "accepted";
                                                    else trade_cancel -> "declined" with the reasons
  5 the receiver's file "accepted" -> trade_accept_if (the same check of its own side) -> "accepted"; the next rounds
    the same action again: the window closed after both accepted -> "done" (its count of water -4, no gift to him
    again before his next bag read); still open -> it waits
  Any of mage.GIVE_CANCEL (a fight, a retreat, the travel hold, the main walking, a 3 yd move, a drink, the receiver
  gone or declining, 10 s without the next step, 20 s in all) -> trade_cancel; a failure keeps that receiver off 60 s,
  twice as long each failure in a row, at most 10 min. Waiting rounds hold (no follow, no buffs, no casts).
The receivers never put anything in the window, never accept gold or anything but the named water, and never act on
a trade the mage did not offer them in its file; the executor never touches a trade with anyone else.

Lines {"trade": ...} go to flags["trade_log"] (written by the runner after the action): the giver's start / opened /
offered / done / cancel / timeout / skip, the receiver's seen / opened / accepted / declined / done / end."""
from collector import drinks as drinks_mod
from decide import trade as trade_mod
from decide.tree import HOLD, Group, Rule

GIVER = "Owenfrost"
TO = ("Owenheal", "Owenlight")   # who gets water, in this order ("先牧师后骑士")
SETTING = "water_handoff"        # decide/config.json, Owenfrost's section; missing = off
GIVE_MAX = 4                     # bottles a hand-off ("每次给 4 瓶")
KEEP = 4                         # the mage keeps this many ("法师自留 4 瓶")
NEED_BELOW = 2                   # a receiver with fewer usable drinks than this gets some ("收方 <2 瓶触发")
TRADE_YD = 8.0                   # both this close (the engine's trade range is ~11 yd; no walk for a trade)
STILL_YD = 1.0                   # both moved less than this since the round before: standing
MOVED_YD = 3.0                   # either this far from where it stood at the start: cancel
HP_OK = 70                       # nobody living nearby below this (the healer heals first out of combat)
OPEN_S, ACCEPT_S, TOTAL_S = 10.0, 10.0, 20.0   # no window / no acceptance this long, the whole hand-off: cancel
OFFER_TTL_S = TOTAL_S + 5.0      # an offer older than this is from a mage that is gone (guard stopped): ignored
BACKOFF_S, BACKOFF_MAX_S = 60.0, 600.0
SKIP_LOG_S = 60.0                # one skip line a receiver and reason in this long
GIVE_ACTIVE, TAKE_ACTIVE = trade_mod.GIVE_ACTIVE, trade_mod.TAKE_ACTIVE
PEER_FRESH_S = 5.0               # a receiver's decision file this fresh and not a dry run: its guard runs live
TRADE_DOS = ("trade_open", "trade_offer", "trade_accept_if", "trade_cancel")


def trade_log(c, line):
    c.flags.setdefault("trade_log", []).append(line)


def switch_on(c):
    """The giver's switch (decide/config.json Owenfrost water_handoff)."""
    return c.setting(SETTING) is True


def part(c, name):
    """A member's part of its hand-off file (decide/trade.py), or None."""
    p = (c.trades.get(name) or {}).get("trade")
    return p if isinstance(p, dict) else None


def bags(c, name):
    b = (c.collected.get(name) or {}).get("bags")
    return b if isinstance(b, dict) else {}


def bag_read_t(c, name):
    """When a member's last bag read was (the record's time less its age), None without one."""
    age = bags(c, name).get("age_s")
    if not isinstance(age, (int, float)) or isinstance(age, bool):
        return None
    src = (c.info.get("source") or {}).get("ts")
    return float(src if src is not None else c.now) - float(age)


def usable_water(c, name):
    """How many drinks a member's level allows it carries, by its last bag read (collector/drinks.py); None when no
    read with an item list is known."""
    d = bags(c, name).get("drinks")
    if not isinstance(d, dict):
        return None
    lvl = (c.collected.get(name) or {}).get("level")
    return sum(int(d.get(n) or 0) for n, *_ in drinks_mod.usable(lvl))


def free_slots(c, name):
    f = bags(c, name).get("free")
    return f if isinstance(f, int) and not isinstance(f, bool) else None


def drinking(c, name):
    auras = (c.collected.get(name) or {}).get("auras") or []
    return any((a.get("name") or "") in ("Drink", "Food", "Refreshment") for a in auras if isinstance(a, dict))


def peer_live(c, name):
    """The member's guard runs live now: its decision file (data/decisions/<name>.json, ctx.peer) is at most
    PEER_FRESH_S old and not a dry run (review-water-handoff-20261208 item 8: a dry-run receiver never answers, and
    the mage would open real trade windows on a character someone may be playing by hand)."""
    rec = c.peer(name) if hasattr(c, "peer") else None
    ts = (rec or {}).get("ts")
    return bool(isinstance(rec, dict) and rec.get("self") == name and rec.get("dry_run") is False
                and isinstance(ts, (int, float)) and not isinstance(ts, bool) and 0 <= c.now - ts <= PEER_FRESH_S)


def ok_result(last):
    """The previous action's result was accepted (a dry run counts, as shared.learn_common)."""
    r = (last or {}).get("result") or {}
    return bool(r.get("ok")) or (r.get("ok") is None and bool(r.get("dry_run")))


# ---------- the receiver (Owenheal, Owenlight) ----------
def offer(c):
    """The giver's offer to this guard while it runs: its file's part with to = this member, state opening / offered /
    accepted, started at most OFFER_TTL_S ago, a known drink (collector/drinks.py), an item id and a count of 1 to
    GIVE_MAX; anything else is no offer."""
    p = part(c, GIVER)
    if not p or c.name not in TO or p.get("to") != c.name or p.get("state") not in GIVE_ACTIVE:
        return None
    t0, item, n = p.get("t0"), p.get("item"), p.get("count")
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    if not num(t0) or not 0 <= c.now - t0 <= OFFER_TTL_S or not p.get("id"):
        return None
    if p.get("name") not in drinks_mod.NAMES or not isinstance(item, int) or isinstance(item, bool) or item < 1:
        return None
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= GIVE_MAX:
        return None
    return p


def take(c):
    """This receiver's own part (memory trade), or None."""
    t = c.memory.get("trade")
    return t if isinstance(t, dict) else None


def take_state(c):
    return (take(c) or {}).get("state")


def offer_state(c):
    return (offer(c) or {}).get("state")


def take_active(c):
    """A hand-off to this receiver runs: its own part active and the giver's offer still the same one."""
    t, o = take(c), offer(c)
    return bool(t and o and t.get("state") in TAKE_ACTIVE and t.get("id") == o.get("id"))


def _take_set(c, state, line=None, **extra):
    t = c.memory["trade"]
    t.update(state=state, t=c.now, **extra)
    if line is not None:
        trade_log(c, {"trade": state, "id": t["id"], "from": GIVER, "after_s": round(c.now - t["t0"], 1), **line})


def take_learn(c, last):
    """prepare (the trees' learn): what the server answered to its trade_open / trade_accept_if for the current offer."""
    a, r = (last or {}).get("action") or {}, (last or {}).get("result") or {}
    t = take(c)
    if a.get("do") not in TRADE_DOS or not t or a.get("trade_id") != t.get("id") or t.get("state") not in TAKE_ACTIVE:
        return
    ok = ok_result(last)
    why = r.get("why") or ("error" if r.get("error") else None)
    if a["do"] == "trade_open":
        if ok:
            _take_set(c, "opened", {"how": r.get("open") or ("dry_run" if r.get("dry_run") else "interact")})
        else:
            _take_set(c, "declined", {"why": why, "step": "open", "error": r.get("error")}, why=why)
    elif a["do"] == "trade_accept_if":
        if ok:
            _take_set(c, "accepted", {"count": (offer(c) or {}).get("count"), "how": r.get("accepted")})
        else:
            _take_set(c, "declined", {"why": why, "step": "accept", "reasons": r.get("reasons"),
                                      "cancelled": r.get("cancelled"), "error": r.get("error")}, why=why)


def giver_end(c, tid):
    """The giver's word on hand-off `tid`: its part when that is the one, else its "last" (the previous one's end, kept
    when it started the next one in the same round), else {}."""
    g = part(c, GIVER) or {}
    if g.get("id") == tid:
        return g
    last = g.get("last")
    return last if isinstance(last, dict) and last.get("id") == tid else {}


def take_prepare(c):
    """prepare, after learn: a new offer to this guard -> its part "seen" (line seen); its offer over -> "done" (the
    giver says done and it had accepted) or "end" (cancelled, timed out, gone, replaced)."""
    t, o = take(c), offer(c)
    if t and t.get("state") in TAKE_ACTIVE and not (o and o.get("id") == t.get("id")):
        g = giver_end(c, t.get("id"))
        same = bool(g)
        if same and g.get("state") == "done" and t["state"] == "accepted":
            _take_set(c, "done", {"count": g.get("count"), "name": g.get("name")})
        else:
            why = (g.get("why") or g.get("state")) if same else "gone"
            _take_set(c, "end", {"why": why, "was": t["state"], **({"unsure": True} if g.get("unsure") else {})},
                      why=why)
        t = take(c)
    if o and (not t or t.get("id") != o["id"]):
        c.memory["trade"] = {"id": o["id"], "from": GIVER, "from_id": giver_id(c), "state": "seen", "t0": c.now,
                             "t": c.now}
        trade_log(c, {"trade": "seen", "id": o["id"], "from": GIVER, "name": o.get("name"), "count": o.get("count"),
                      "step": o.get("state")})


def giver_id(c):
    return (c.members.get(GIVER) or {}).get("id")


def take_open(c):
    """Interact with the mage back (the tool says the window opens once both interact; the executor reads the window
    first and sends nothing when it is open already)."""
    o = offer(c)
    return {"do": "trade_open", "target": giver_id(c), "trade_id": o["id"], "join": True,
            "why": f"water from {GIVER}: {o['count']} {o['name']}"}


def take_accept(c):
    """Accept after the executor's check: the mage (by its id in the record, not the file's word) offers only the
    named water, at most the count; nothing on this side, no gold."""
    o = offer(c)
    return {"do": "trade_accept_if", "trade_id": o["id"],
            "expect": {"partner": giver_id(c), "partner_name": GIVER, "give": [],
                       "get": [{"item": o["item"], "name": o["name"], "count": o["count"]}]},
            "why": f"water from {GIVER}: {o['count']} {o['name']}, checked before accepting"}


# The receiver's hand-off, first row that applies (when: take_active). Then-functions: trade_open, trade_accept_if,
# HOLD. Whose rule: the design approved by the Supervisor, msg_91887208d47a.
RECEIVE = (
    # 法师开了交易（它的文件 opening）：对法师 interact 回去（已经开着就不再发）
    ("open", lambda c: take_state(c) == "seen" and offer_state(c) == "opening" and giver_id(c) is not None, take_open),
    # 法师放好了水（offered）：执行器先读交易窗口核对，对上才接受，对不上就取消（"收方核对规则照你写的"）
    ("accept", lambda c: take_state(c) in ("seen", "opened") and offer_state(c) == "offered"
     and giver_id(c) is not None, take_accept),
    # 其余（等法师放水、等成交）：站着等，不补 buff、不跟随（交易占这几轮）
    ("wait", lambda c: True, lambda c: HOLD),
)


def take_group(when=None):
    """The receivers' W_handoff group; `when` (the tree's own, e.g. not in a fight) and take_active."""
    return Group("W_handoff", *(Rule(n, w, t) for n, w, t in RECEIVE),
                 when=(lambda c: take_active(c) and when(c)) if when else take_active)
