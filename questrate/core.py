"""Quest hand-ins per member per hour (wow commander 2026-12-13 msg_b21dfa4eeced, the user's rule "1小时内每个角色至少交付
3个任务"). Read-only: it never sends a game call. Two halves:

Tracker (run inside the collector, collector/runner.py learn_items): every quest_log reading the collector already
makes (quests_s, 60 s) comes here as its data/party_items.json section ({t, collect, log: [{quest, title, status}]})
with the member's last status reply (xp, level). A quest in the member's last reading that is gone from this one:
  - its status was "complete" -> a hand-in: one line {"event": "turnin", "t", "time", "member", "quest", "title",
    "xp_gain", "level", "gap_s"} in data/questrate/turnins.jsonl (xp_gain: the member's xp since the last reading,
    kills included, None when not known; gap_s: how far apart the two readings were);
  - any other status (incomplete, failed) -> {"event": "gone", ...}: abandoned or failed, not counted.
A quest handed in within one reading period of being taken (taken and handed in between two readings) is not seen
by the log alone (wow commander msg_6037960de8e2: Q657 taken at Quae and handed in to Kinelory seconds later); two more
signals write the same turnin line with a "source" (the log's own lines have none: "log"):
  - "rewarded": collector.quests (collector/questparty.py) learns from quest_detail that a member's quest is now
    rewarded where its cache (data/wowhead/party.json) had it not rewarded at "since" -> handed in after "since";
  - "receipt": python3 -m questrate.receipt <member...> --quest N, run by the operating session right after a
    complete_quest succeeds ("backfill" with --time for one missed earlier).
Every signal only appends; read_turnins merges them (dedupe): one hand-in per member and quest within DUP_S of
another, and a "rewarded" line is the same hand-in as any line of that member and quest after its "since" (its time is
then that line's; with none, the time of a "gone" line in between, else the moment it was learned, "approx").
The last reading per member is kept in data/questrate/state.json, so a collector restart compares with the reading
before it (gap_s says how long ago that was).

summary (the CLI, python -m questrate): from turnins.jsonl, per member the hand-ins of the last `window` minutes,
how many are still missing to `need` (3), the minutes since the last hand-in; the party's total; and how old each
member's last quest_log reading is (data/party_items.json: a stale reading counts nothing new)."""
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "data" / "questrate"
TURNINS = DIR / "turnins.jsonl"
STATE = DIR / "state.json"
PARTY_ITEMS = ROOT / "data" / "party_items.json"
WOWHEAD = ROOT / "data" / "wowhead"      # collector.quests' cache: zone-<area>.json lists [{id, name, ...}]
MEMBERS = ("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade")
NEED = 3
WINDOW_MIN = 60.0
DUP_S = 900.0            # two lines of one member and quest this close (s): one hand-in (a receipt and the log's line)
STALE_READ_S = 300.0     # a member's quest_log reading older than this: its count may miss hand-ins (summary "stale")


def utc(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def xp_of(status):
    """A status reply -> (level, xp now) or (None, None)."""
    if not isinstance(status, dict):
        return None, None
    lv = status.get("level_num", status.get("level"))
    lv = lv if isinstance(lv, int) and not isinstance(lv, bool) else None
    x = status.get("xp")
    cur = x.get("cur") if isinstance(x, dict) else None
    return lv, (cur if isinstance(cur, (int, float)) and not isinstance(cur, bool) else None)


class Tracker:
    def __init__(self, turnins=TURNINS, state=STATE):
        self.turnins, self.state_path = Path(turnins), Path(state)
        self.last = {}            # member -> {"t", "quests": {id: {"title", "status"}}, "level", "xp"}
        try:
            d = json.loads(self.state_path.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("members"), dict):
                self.last = {n: v for n, v in d["members"].items() if isinstance(v, dict)}
        except (OSError, ValueError):
            pass

    def note(self, member, section, status, t):
        """One quest_log reading of a member (its party_items quests section; None / no log: nothing) and its last
        status reply. -> the lines written (a list, maybe empty)."""
        log = (section or {}).get("log")
        if not isinstance(log, list):
            return []
        now = {str(q.get("quest")): {"title": q.get("title"), "status": q.get("status")}
               for q in log if isinstance(q, dict) and q.get("quest") is not None}
        level, xp = xp_of(status)
        prev = self.last.get(member)
        out = []
        if prev:
            gain = None
            if xp is not None and prev.get("xp") is not None:
                gain = xp - prev["xp"] if level == prev.get("level") else None   # a level up: the bar starts again
            for qid, q in (prev.get("quests") or {}).items():
                if qid in now:
                    continue
                ev = "turnin" if q.get("status") == "complete" else "gone"
                out.append({"event": ev, "t": round(t, 3), "time": utc(t), "member": member, "quest": _int(qid),
                            "title": q.get("title"), "status_before": q.get("status"), "xp_gain": gain,
                            "level": level, "level_before": prev.get("level"), "gap_s": round(t - prev["t"], 1)})
        self.last[member] = {"t": round(t, 3), "quests": now, "level": level, "xp": xp}
        if out:
            self.turnins.parent.mkdir(parents=True, exist_ok=True)
            with open(self.turnins, "a", encoding="utf-8") as f:
                for x in out:
                    f.write(json.dumps(x, ensure_ascii=False) + "\n")
        self._save()
        return out

    def _save(self):
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"members": self.last}, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.state_path)
        except OSError:
            pass              # the next reading writes it again


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return v


def record(member, quest, t=None, title=None, source="receipt", since=None, note=None, path=TURNINS):
    """One hand-in line from a signal other than the log (source "receipt" / "backfill" / "rewarded"; since: the
    last time it was known not handed in). Always appended; read_turnins merges duplicates. -> the line."""
    t = time.time() if t is None else float(t)
    path = Path(path)
    title = title or title_of(quest, path)
    x = {"event": "turnin", "t": round(t, 3), "time": utc(t), "member": member, "quest": _int(quest), "title": title,
         "source": source}
    if since is not None:
        x["since"] = round(float(since), 3)
    if note:
        x["note"] = note
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(x, ensure_ascii=False) + "\n")
    return x


def title_of(quest, path=TURNINS, state=None, party_items=None, wowhead=None):
    """A quest's title (a receipt need not carry one; wow commander msg_ef4a4c1693a3: "11:04 Q225 None"): an earlier
    line, the members' last quest_log readings (data/questrate/state.json, data/party_items.json), collector.quests'
    zone lists (data/wowhead/zone-*.json); None when none knows it."""
    q = str(quest)
    for x in reversed(read_rows(path)):
        if str(x.get("quest")) == q and x.get("title"):
            return x["title"]
    path = Path(path)
    st = Path(state) if state else path.with_name("state.json")
    try:
        for v in (json.loads(st.read_text(encoding="utf-8")).get("members") or {}).values():
            t = ((v or {}).get("quests") or {}).get(q, {}).get("title")
            if t:
                return t
    except (OSError, ValueError, AttributeError):
        pass
    try:
        d = json.loads(Path(party_items or PARTY_ITEMS).read_text(encoding="utf-8"))
        for v in (d.get("members") or {}).values():
            for e in (((v or {}).get("quests") or {}).get("log") or []):
                if str(e.get("quest")) == q and e.get("title"):
                    return e["title"]
    except (OSError, ValueError, AttributeError):
        pass
    try:
        files = sorted(Path(wowhead or WOWHEAD).glob("zone-*.json"))
    except OSError:
        files = []
    for f in files:
        try:
            rows = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for r in rows if isinstance(rows, list) else []:
            if isinstance(r, dict) and str(r.get("id")) == q and r.get("name"):
                return r["name"]
    return None


def title_text(quest, title):
    """How a hand-in's quest shows: "Q225 The Weathered Grave", or "Q225（标题未知）"."""
    return f"Q{quest} {title}" if title else f"Q{quest}（标题未知）"


def read_rows(path=TURNINS):
    """Every line (turnin and gone), as written."""
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    x = json.loads(line)
                except ValueError:
                    continue
                if isinstance(x, dict) and x.get("event") in ("turnin", "gone") and isinstance(x.get("t"), (int, float)):
                    out.append(x)
    except OSError:
        pass
    return out


def merge(rows):
    """The turnin lines of all signals -> one per hand-in (see the module doc)."""
    groups, gone = {}, {}
    for x in rows:
        k = (x.get("member"), str(x.get("quest")))
        (groups if x.get("event") == "turnin" else gone).setdefault(k, []).append(x)
    out = []
    for k, xs in groups.items():
        kept = []
        for x in sorted((x for x in xs if x.get("source") != "rewarded"), key=lambda x: x["t"]):
            if not any(abs(x["t"] - y["t"]) <= DUP_S for y in kept):
                kept.append(x)
        for x in sorted((x for x in xs if x.get("source") == "rewarded"), key=lambda x: x["t"]):
            since = x.get("since") if isinstance(x.get("since"), (int, float)) else x["t"] - DUP_S
            if any(since <= y["t"] <= x["t"] + DUP_S for y in kept):
                continue
            g = [y for y in gone.get(k, []) if since <= y["t"] <= x["t"]]
            x = dict(x, t=g[-1]["t"], time=g[-1]["time"], time_from="gone") if g else dict(x, approx=True)
            kept.append(x)
        out += kept
    return sorted(out, key=lambda x: x["t"])


def read_turnins(path=TURNINS):
    """The hand-ins (all signals merged)."""
    return merge(read_rows(path))


def read_ages(now, path=PARTY_ITEMS):
    """member -> seconds since its last quest_log reading (data/party_items.json), None when never read."""
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for n, v in ((d or {}).get("members") or {}).items():
        t = ((v or {}).get("quests") or {}).get("t")
        out[n] = round(now - t, 1) if isinstance(t, (int, float)) else None
    return out


def _fill_titles(rows, path=TURNINS):
    """Rows without a title get one from title_of (once per quest)."""
    seen = {}
    out = []
    for x in rows:
        if not x.get("title"):
            k = str(x.get("quest"))
            if k not in seen:
                seen[k] = title_of(x.get("quest"), path)
            x = dict(x, title=seen[k]) if seen[k] else x
        out.append(x)
    return out


def summary(now=None, window_min=WINDOW_MIN, need=NEED, members=MEMBERS, turnins=None, ages=None):
    """-> {"now", "window_min", "need", "members": {name: {"count", "missing", "ok", "last_min", "last",
    "quests": [...], "read_age_s", "stale"}}, "party": {"count", "ok_members", "missing"}}."""
    now = time.time() if now is None else now
    rows = _fill_titles(read_turnins()) if turnins is None else turnins
    ages = read_ages(now) if ages is None else ages
    lo = now - window_min * 60.0
    out = {}
    for n in members:
        mine = sorted((x for x in rows if x.get("member") == n), key=lambda x: x["t"])
        win = [x for x in mine if lo <= x["t"] <= now]
        last = mine[-1] if mine else None
        age = ages.get(n)
        out[n] = {"count": len(win), "missing": max(0, need - len(win)), "ok": len(win) >= need,
                  "last_min": round((now - last["t"]) / 60.0, 1) if last else None,
                  "last": {k: last.get(k) for k in ("time", "quest", "title")} if last else None,
                  "quests": [{"time": x.get("time"), "quest": x.get("quest"), "title": x.get("title")} for x in win],
                  "read_age_s": age, "stale": age is None or age > STALE_READ_S}
    party = {"count": sum(v["count"] for v in out.values()), "ok_members": sum(1 for v in out.values() if v["ok"]),
             "missing": sum(v["missing"] for v in out.values())}
    return {"now": utc(now), "window_min": window_min, "need": need, "members": out, "party": party}


def text(s):
    lines = [f"最近 {s['window_min']:g} 分钟交任务（每人至少 {s['need']} 个，{s['now']}）"]
    for n, v in s["members"].items():
        last = "没有记录" if v["last_min"] is None else \
            f"上次 {v['last_min']:g} 分钟前（{title_text(v['last']['quest'], v['last']['title'])}）"
        mark = "达标" if v["ok"] else f"还差 {v['missing']}"
        stale = ""
        if v["stale"]:
            stale = "；任务日志读数没有" if v["read_age_s"] is None else f"；任务日志读数已 {v['read_age_s']:.0f} 秒没更新"
        lines.append(f"  {n}: {v['count']} 个，{mark}，{last}{stale}")
        for q in v["quests"]:
            lines.append(f"      {q['time'][11:16]} {title_text(q['quest'], q['title'])}")
    p = s["party"]
    lines.append(f"全队：{p['count']} 个，{p['ok_members']}/{len(s['members'])} 人达标，共还差 {p['missing']} 个")
    return "\n".join(lines)
