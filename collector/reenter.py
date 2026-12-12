"""Back into the world after a server restart: enter_world for each of the five, then a retreat at once if a fight is
on, then the party's loot method back to free_for_all.

Why (wow commander 2026-12-12 msg_143ab8e4e5f9): after the 22:30 server restart the five were "not in world"; once
entered they stood among 42 level Muckshell Pincers, the retreat waited for the threat line, and three died. The iron
rule: out of the world only list_characters and enter_world(character=name); never delete_character,
create_character or recall_to_start (this tool calls nothing else before a member is in the world).

  python3 -m collector.reenter [--members Owentank,Owenheal] [--force-s 60] [--no-loot-method] [--dry-run]

1. For each member: status; "not in world" -> list_characters (its own name must be listed) -> enter_world. A
   character can not look around before it is in the world, so there is no check of the mobs before entering: the
   check is right after (step 2).
2. Once all are in: their status; any member in combat or attacked -> data/retreat_force.json {"until": now +
   force_s}: common's retreat starts on any threat while it lasts (common/retreat.py forced), for every member on the
   main's map (retreat_here_yd, then FAR_YD to the main).
3. The party leader sets the loot method free_for_all (lootplus/lootmethod.py); --no-loot-method skips it."""
import argparse
import json
import sys
import time
from pathlib import Path

from . import config as ccfg
from . import mcp

ROOT = Path(__file__).resolve().parents[1]
FORCE = ROOT / "data" / "retreat_force.json"
FORBIDDEN = ("delete_character", "create_character", "recall_to_start")


def _not_in_world(err):
    t = str(err).lower()
    return "not in world" in t or "not_in_world" in t or "no character" in t


class Reenter:
    def __init__(self, cfg=None, client=None, clock=time.time, sleep=time.sleep, log=print, force_path=FORCE):
        self.cfg = cfg or ccfg.load()
        self._client = client or (lambda m: mcp.Client(self.cfg["members"][m]["server"], self.cfg["mcp_config"]))
        self.clients = {}
        self.clock, self.sleep, self.log, self.force_path = clock, sleep, log, Path(force_path)

    def call(self, member, tool, **args):
        if tool in FORBIDDEN:
            raise RuntimeError(f"{tool} is forbidden (the iron rule)")
        cl = self.clients.get(member)
        if cl is None:
            cl = self.clients[member] = self._client(member)
        return cl.call(tool, **args)

    def enter(self, member, dry=False):
        """-> "in world" / "entered" / why not."""
        try:
            self.call(member, "status")
            return "in world"
        except Exception as e:  # noqa: BLE001
            if not _not_in_world(e):
                return f"status failed: {str(e)[:120]}"
        try:
            chars = self.call(member, "list_characters")
        except Exception as e:  # noqa: BLE001
            return f"list_characters failed: {str(e)[:120]}"
        names = [c.get("name") for c in (chars or {}).get("characters") or [] if isinstance(c, dict)]
        if member not in names:
            return f"{member} is not on its account ({', '.join(map(str, names)) or 'none'}): nothing done"
        if dry:
            return "would enter"
        try:
            self.call(member, "enter_world", character=member)
        except Exception as e:  # noqa: BLE001
            return f"enter_world failed: {str(e)[:120]}"
        return "entered"

    def fighting(self, members):
        """-> the members in combat or attacked right now (status)."""
        out = []
        for m in members:
            try:
                st = self.call(m, "status")
            except Exception:  # noqa: BLE001
                continue
            if st.get("combat") or st.get("attacked") or st.get("attackers"):
                out.append(m)
        return out

    def force(self, seconds):
        self.force_path.parent.mkdir(parents=True, exist_ok=True)
        self.force_path.write_text(json.dumps({"until": self.clock() + seconds, "set": self.clock()}), encoding="utf-8")

    def run(self, members, force_s=60.0, loot_method=True, dry=False, loot=None):
        res = {m: self.enter(m, dry) for m in members}
        for m, r in res.items():
            self.log(f"{m}: {r}")
        if dry:
            return res, [], None
        self.sleep(3.0)
        hot = self.fighting(members)
        if hot:
            self.force(force_s)
            self.log(f"in combat: {', '.join(hot)} -> forced retreat for {force_s:g} s ({self.force_path})")
        lm = None
        if loot_method:
            try:
                if loot is None:
                    from lootplus import lootmethod
                    loot = lootmethod.Game(self.cfg)
                leader, ans = loot.set_method("free_for_all")
                lm = f"{leader}: {ans}"
            except Exception as e:  # noqa: BLE001
                lm = f"loot method not set: {type(e).__name__}: {str(e)[:120]}"
            self.log(lm)
        return res, hot, lm


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m collector.reenter", description=__doc__.split("\n\n")[0])
    ap.add_argument("--members", help="comma separated (default: the five)")
    ap.add_argument("--force-s", type=float, default=60.0, help="how long the forced retreat may start (s)")
    ap.add_argument("--no-loot-method", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="check only: no enter_world, no retreat, no loot method")
    a = ap.parse_args(argv)
    r = Reenter()
    members = [m.strip() for m in a.members.split(",")] if a.members else list(r.cfg["members"])
    bad = [m for m in members if m not in r.cfg["members"]]
    if bad:
        print(f"reenter: unknown member {', '.join(bad)}", file=sys.stderr)
        return 2
    res, _hot, _lm = r.run(members, a.force_s, not a.no_loot_method, a.dry_run)
    return 0 if all(v in ("in world", "entered", "would enter") for v in res.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
