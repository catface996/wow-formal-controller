"""Test helper (not a test module): a fake server side of player trades for the water hand-off tests (2026-12-08).

TradeWorld keeps each player's bag ({item id: [name, count]}) and at most one trade window. Its clients answer
interact (on a player: the window opens at once, as the old teamfight gear trades saw on this server; both_interact:
only once both sent it), trade_status (in the shape decide/trade.py assumes), trade_offer_item (count: split, needs a
free slot; none: the whole stack), trade_accept (both accepted: the items change hands, the window closes),
trade_cancel; every other tool goes to the inner client (the guard's fake game)."""
from collector import mcp


class TradeWorld:
    def __init__(self, ids, bags=None, free=None, both_interact=False):
        self.ids = dict(ids)                       # name -> id
        self.names = {v: k for k, v in self.ids.items()}
        self.bags = {n: {k: list(v) for k, v in (bags or {}).get(n, {}).items()} for n in self.ids}
        self.free = dict(free or {})               # name -> free bag slots (missing: plenty)
        self.both = both_interact
        self.asked = {}                            # name -> the player it interacted with
        self.win = None                            # {"a", "b", "offer": {name: [[id, name, count]]}, "gold", "acc"}
        self.calls = []                            # (name, tool, args)
        self.done = []                             # completed trades: {"from", "to", "items"}
        self.fail = {}                             # (name, tool) -> error text
        self.raise_on = {}                         # (name, tool) -> exception to raise (a transport error)
        self.ignore = set()                        # (name, tool): answered OK, nothing happens (a queued no-op)

    def window(self, name):
        w = self.win
        return w if w and name in (w["a"], w["b"]) else None

    def other(self, w, name):
        return w["b"] if w["a"] == name else w["a"]

    def status(self, name):
        w = self.window(name)
        if not w:
            return {"trading": False}
        o = self.other(w, name)
        side = lambda n: {"items": [{"id": i, "name": nm, "count": k} for i, nm, k in w["offer"][n]],  # noqa: E731
                          "gold": w["gold"][n], "accepted": w["acc"][n]}
        return {"trading": True, "partner": {"id": self.ids[o], "name": o}, "you": side(name), "them": side(o)}

    def open(self, a, b):
        self.win = {"a": a, "b": b, "offer": {a: [], b: []}, "gold": {a: 0, b: 0}, "acc": {a: False, b: False}}

    def call(self, name, tool, args):
        self.calls.append((name, tool, dict(args)))
        if (name, tool) in self.raise_on:
            raise self.raise_on[(name, tool)]
        if (name, tool) in self.fail:
            raise mcp.ToolError(f"{tool}: {self.fail[(name, tool)]}")
        if (name, tool) in self.ignore:
            return f"OK queued {tool}"
        w = self.window(name)
        if tool == "trade_status":
            return self.status(name)
        if tool == "interact":
            other = self.names.get(str(args.get("target")))
            if other is None:
                raise mcp.ToolError("interact: ERR no such target")
            if w:
                raise mcp.ToolError("interact: ERR already trading")
            self.asked[name] = other
            if not self.both or self.asked.get(other) == name:
                self.open(name, other)
            return {"p2p": True, "trade": "requested"}
        if tool == "trade_offer_item":
            if not w:
                raise mcp.ToolError("trade_offer_item: ERR not trading")
            item, n = int(args["item"]), args.get("count")
            have = self.bags[name].get(item)
            if not have:
                raise mcp.ToolError("trade_offer_item: ERR you don't have that item")
            if n is not None:
                if self.free.get(name, 9) < 1:
                    raise mcp.ToolError("trade_offer_item: ERR need one free bag slot to split the stack")
                k = min(n, have[1])
            else:
                k = have[1]
            w["offer"][name].append([item, have[0], k])
            w["acc"] = {x: False for x in w["acc"]}
            return f"OK queued tradeitem {item}"
        if tool == "trade_accept":
            if not w:
                raise mcp.ToolError("trade_accept: ERR not trading")
            w["acc"][name] = True
            if all(w["acc"].values()):
                for frm in (w["a"], w["b"]):
                    to = self.other(w, frm)
                    for item, nm, k in w["offer"][frm]:
                        self.bags[frm][item][1] -= k
                        self.bags[to].setdefault(item, [nm, 0])[1] += k
                    if w["offer"][frm]:
                        self.done.append({"from": frm, "to": to, "items": [list(x) for x in w["offer"][frm]]})
                self.win = None
            return "OK queued tradeaccept"
        if tool == "trade_cancel":
            if not w:
                raise mcp.ToolError("trade_cancel: ERR not trading")
            self.win = None
            return "OK queued tradecancel"
        raise KeyError(tool)

    def client(self, name, inner=None):
        world = self

        class C:
            def call(self, tool, **args):
                if tool in ("interact", "trade_status", "trade_offer_item", "trade_accept", "trade_cancel"):
                    return world.call(name, tool, args)
                if inner is None:
                    return f"OK queued {tool}"
                return inner.call(tool, **args)

            def close(self):
                pass
        return C()

    def tools(self, name=None):
        return [(n, t) for n, t, _ in self.calls if name is None or n == name]
