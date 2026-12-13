"""Each member's state of a quest: rewarded (done), in_log, available, unavailable (+ why), for collector.quests --party.

Why (wow commander 2026-12-12 msg_bf745313eb7e): collector.quests listed Southshore's Q536 / Q505 / Q564 / Q659, which
all five had already turned in, and the party walked there for nothing. The game answers it: quest_detail carries
status for the calling character (rewarded / in_log / available / unavailable + status_reason), and quest_log lists
what each member holds now (more reliable for in_log: quest_detail said "available" for Q691 while it was in
Owentank's log, 2026-12-12 17:15).

Server load: one quest_log per member per run, and quest_detail only for what the cache does not know; the cache
(data/wowhead/party.json, git-ignored) keeps "rewarded" for good (a turned-in quest stays turned in) and the other
states ttl_s (30 min: levels and prerequisites change). Calls go one at a time with pause_s between them; a member
whose server fails is "unknown" for this run (no retry storm: after FAIL_MAX failures in a row he is skipped).

A quest the cache had not rewarded (available, unavailable, in_log) that quest_detail now says is rewarded was handed
in since that cache entry: one questrate line (source "rewarded", since = the entry's time) in
data/questrate/turnins.jsonl (wow commander msg_6037960de8e2: a quest taken and handed in between two of the
collector's quest_log readings was not counted). questrate merges it with the log's own line when there is one."""
import json
import time
from pathlib import Path

from questrate import core as questrate

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "wowhead" / "party.json"
TTL_S = 1800.0
PAUSE_S = 0.15
FAIL_MAX = 3
SHORT = {"Owentank": "坦", "Owenlight": "骑", "Owenheal": "牧", "Owenfrost": "法", "Owenblade": "贼"}
MARK = {"rewarded": "完", "in_log": "日志", "available": "可接", "unavailable": "不可", "unknown": "?"}


def _client_factory():
    from . import config, mcp
    c = config.load()

    def make(member):
        return mcp.Client(c["members"][member]["server"], c["mcp_config"])
    return list(c["members"]), make


class Party:
    def __init__(self, members=None, client=None, cache_path=CACHE, ttl_s=TTL_S, pause_s=PAUSE_S, clock=time.time,
                 sleep=time.sleep, log=None, turnins=None):
        if members is None or client is None:
            ms, make = _client_factory()
            members, client = members or ms, client or make
        self.members, self.client = list(members), client
        self.cache_path, self.ttl_s, self.pause_s = Path(cache_path), ttl_s, pause_s
        self.turnins = Path(turnins) if turnins else \
            (questrate.TURNINS if self.cache_path == CACHE else self.cache_path.with_name("turnins.jsonl"))
        self.clock, self.sleep, self.log = clock, sleep, log or (lambda m: None)
        try:
            self.cache = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.cache = {}
        self.clients, self.fails = {}, {}

    def _call(self, member, tool, **args):
        if self.fails.get(member, 0) >= FAIL_MAX:
            raise RuntimeError("skipped after failures")
        cl = self.clients.get(member)
        if cl is None:
            cl = self.clients[member] = self.client(member)
        try:
            out = cl.call(tool, **args)
            self.fails[member] = 0
            return out
        except Exception:
            self.fails[member] = self.fails.get(member, 0) + 1
            raise
        finally:
            self.sleep(self.pause_s)

    def _log_ids(self, member):
        try:
            r = self._call(member, "quest_log")
        except Exception as e:  # noqa: BLE001
            self.log(f"{member} quest_log: {type(e).__name__}: {str(e)[:100]}")
            return None
        qs = r.get("quests") if isinstance(r, dict) else r
        return {q.get("id") for q in qs or [] if isinstance(q, dict) and isinstance(q.get("id"), int)}

    def _fresh(self, e, now):
        return isinstance(e, dict) and (e.get("status") == "rewarded" or now - (e.get("t") or 0) <= self.ttl_s)

    def statuses(self, quest_ids):
        """-> {quest id: {member: {"status", "reason"?}}}; writes the cache back."""
        now = self.clock()
        out = {q: {} for q in quest_ids}
        for m in self.members:
            in_log = self._log_ids(m)
            mine = self.cache.setdefault(m, {})
            for q in quest_ids:
                if in_log is not None and q in in_log:
                    out[q][m] = {"status": "in_log"}
                    continue
                e = mine.get(str(q))
                if self._fresh(e, now) and not (e.get("status") == "in_log" and in_log is not None):
                    out[q][m] = {k: v for k, v in e.items() if k != "t"}
                    continue
                try:
                    r = self._call(m, "quest_detail", quest=int(q))
                except Exception as ex:  # noqa: BLE001
                    out[q][m] = {"status": "unknown"}
                    self.log(f"{m} quest_detail {q}: {type(ex).__name__}: {str(ex)[:100]}")
                    continue
                st = r.get("status") if isinstance(r, dict) else None
                if st not in MARK:
                    st = "unknown"
                e = {"status": st, "t": now}
                if st == "unavailable" and r.get("status_reason"):
                    e["reason"] = r["status_reason"]
                if st != "unknown":
                    before = mine.get(str(q))
                    if st == "rewarded" and isinstance(before, dict) and before.get("status") != "rewarded" \
                            and isinstance(before.get("t"), (int, float)):
                        try:
                            questrate.record(m, q, t=now, source="rewarded", since=before["t"],
                                             note=f"缓存里 {before.get('status')}，现在已领奖", path=self.turnins)
                        except OSError as ex:
                            self.log(f"{m} questrate {q}: {ex}")
                    mine[str(q)] = e
                out[q][m] = {k: v for k, v in e.items() if k != "t"}
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.cache, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.cache_path)
        return out


def all_done(st):
    """Every member known and rewarded."""
    return bool(st) and all(v.get("status") == "rewarded" for v in st.values())


REASON = {"needs a prerequisite quest": "缺前置", "level too low": "等级不够", "wrong class": "职业不符",
          "wrong race": "种族不符"}


def _one(v):
    s = MARK.get((v or {}).get("status"), "?")
    if (v or {}).get("status") == "unavailable" and v.get("reason"):
        s += f"({REASON.get(v['reason'], v['reason'])})"
    return s


def text(st, members):
    """{member: status} -> "五人可接" when all the same, else "坦完 骑完 牧日志 法可接 贼不可(缺前置)"."""
    marks = [_one(st.get(m)) for m in members]
    if len(members) > 1 and len(set(marks)) == 1:
        return f"五人{marks[0]}" if len(members) == 5 else f"全员{marks[0]}"
    return " ".join(SHORT.get(m, m) + k for m, k in zip(members, marks))
