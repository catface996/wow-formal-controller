"""The party's loot method, and who still needs a quest item: switch to free for all before a quest mob, back after.

Why (wow commander 2026-12-12 msg_6e359985394d): in Desolace Tyranis' Pendant (Q1439) went twice to Owentank, who had
it already: the party's method was group (round robin below the threshold), so only the member whose turn it was
could take it, and loot+ cannot give another member a share the server does not offer. The game's set_loot_method
(party leader only) answers it: under free_for_all every member may loot, and loot+'s first-looter rule sends the
member with the lowest have / need of a quest item the drop table knows for that kind of mob (plan.first_looter rule
"drops").

  python3 -m lootplus.lootmethod                       # leader, method now; who needs what (data/party_items.json)
  python3 -m lootplus.lootmethod --item 6767           # who still needs this item (have / need, quest)
  python3 -m lootplus.lootmethod --set free_for_all    # as the leader (round_robin / group / need_before_greed / ...)

--set calls the game as the party leader (found with the party tool); nothing else is changed."""
import argparse
import json
import sys
from pathlib import Path

from collector import config as ccfg
from collector import mcp

ROOT = Path(__file__).resolve().parents[1]
METHODS = ("free_for_all", "round_robin", "master", "group", "need_before_greed")


def needs(party_items, item=None):
    """data/party_items.json -> [{"member", "quest", "title", "item", "name", "have", "need"}] still open (item: that
    one only), lowest have / need first."""
    out = []
    for n, m in ((party_items or {}).get("members") or {}).items():
        for c in ((m or {}).get("quests") or {}).get("collect") or []:
            if c.get("done") or (item is not None and c.get("item") != item):
                continue
            out.append({"member": n, "quest": c.get("quest"), "title": c.get("title"), "item": c.get("item"),
                        "name": c.get("name"), "have": c.get("have"), "need": c.get("need")})

    def ratio(x):
        try:
            return float(x["have"] or 0) / float(x["need"] or 1)
        except (TypeError, ValueError, ZeroDivisionError):
            return 1.0
    return sorted(out, key=lambda x: (ratio(x), str(x["member"])))


class Game:
    def __init__(self, cfg=None, client=None):
        self.cfg = cfg or ccfg.load()
        self.client = client or (lambda member: mcp.Client(self.cfg["members"][member]["server"],
                                                            self.cfg["mcp_config"]))

    def party(self, member=None):
        member = member or next(iter(self.cfg["members"]))
        return self.client(member).call("party")

    def set_method(self, method, threshold=None):
        p = self.party()
        leader = p.get("leader")
        if leader not in self.cfg["members"]:
            raise RuntimeError(f"the party leader is {leader!r}, not one of the five")
        args = {"method": method, **({"threshold": int(threshold)} if threshold is not None else {})}
        return leader, self.client(leader).call("set_loot_method", **args)


def main(argv=None, game=None, root=ROOT):
    ap = argparse.ArgumentParser(prog="python3 -m lootplus.lootmethod", description=__doc__.split("\n\n")[0])
    ap.add_argument("--item", type=int, help="the quest item id to list who needs")
    ap.add_argument("--set", choices=METHODS, help="set the party's loot method (as its leader)")
    ap.add_argument("--threshold", type=int, help="group / master / need_before_greed quality threshold (0-4)")
    a = ap.parse_args(argv)
    try:
        game = game or Game()
        if a.set:
            leader, ans = game.set_method(a.set, a.threshold)
            print(f"{leader}: {ans}")
        p = game.party()
        print(f"party: leader {p.get('leader')}, loot method {p.get('loot_method')}")
    except Exception as e:  # noqa: BLE001
        print(f"lootmethod: {type(e).__name__}: {str(e)[:200]}", file=sys.stderr)
        return 1
    try:
        items = json.loads((Path(root) / "data" / "party_items.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        items = {}
    rows = needs(items, a.item)
    for r in rows:
        print(f"  {r['member']}: {r['name']} ({r['item']}) {r['have']}/{r['need']} Q{r['quest']} {r['title']}")
    if a.item is not None and not rows:
        print(f"  nobody still needs item {a.item} (or the quest logs are not read yet)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
