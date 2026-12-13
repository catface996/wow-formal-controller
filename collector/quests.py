"""Quest data from Wowhead Classic, with a cache: query by zone, level, side and objective type.

Why (2026-12-12, the user: "蜥蜴脑不是有任务库的吗"): the repo has no quest database (no quest_template / Questie), so the
operator picked quests by walking to NPCs and asking. This tool reads what Wowhead Classic publishes:
  - a zone page (https://www.wowhead.com/classic/zone=<area id>): its quest list (id, name, level, required level,
    side, type: 1 group / 41 PvP / 62 raid / 81 dungeon);
  - a quest page (/classic/quest=<id>): the objective line, the start and end (an NPC, an object or an item), the
    series (the quest before it: the prerequisite), "Sharable";
  - the start NPC's page (/classic/npc=<id>): its spawn points -> world x, y (collector/wowhead.py + mapcoord).
Pages are parsed once and the result kept in data/wowhead/ (JSON per page, git-ignored; --refresh fetches again).

The objective type comes from the objective line (English, Wowhead's text): 对话 talk ("Speak with", "Report to"...),
送信 deliver ("Take / Bring X to Y" with no count), 击杀 kill ("Kill / Slay N ..."), 收集 collect ("Bring / Collect N
..."), 探索 explore ("Explore", "Scout", "Find ..." with no count), 护送 escort, 其他 other. Its rating follows the quest
filter the user approved (2026-12-12, msg_89ed32c49faa): 对话 / 送信 5, 击杀 4, 探索 4, 护送 2, 收集 1-3 ("查掉落方式":
lootplus.dropmode), 精英 / 组队 / 副本 0.

  python3 -m collector.quests --zone "Dustwallow Marsh" --zone 45 --min 30 --max 41 [--side alliance] [--type kill]
                              [--json] [--refresh] [--no-npc] [--no-party] [--show-done]

Each row also shows each member's state from the game (collector/questparty.py: 完 turned in, 日志 in his log, 可接
can take it now, 不可 + why); quests all five have turned in are hidden (--show-done keeps them, --no-party skips the
game reads).

One GET per page not cached yet, at most one a second (a 403 / 429 / 503 from Wowhead: one wait of 5 s, or its
Retry-After when longer but never over 5 s, the user's rule wow:team:owen-five:rule:no-sleep-over-5s:v1, and one try
more). A page still blocked after that trips the run's breaker (wow commander 2026-12-13 msg_3003217ccec2: a query
over seven zones sat on 403s for over 6 minutes, each page waiting 200 s): from then on this run fetches nothing new, every page not cached is skipped at once, and the answer is what
the cache has, with a note of how many pages were skipped (rerun later for them). --cache-only never fetches. A
skipped page is not cached, the next run fetches it; nothing is sent to the game."""
import argparse
import concurrent.futures
import html as htmlmod
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import wowhead
from .mapcoord import Zones

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "wowhead"
BASE = "https://www.wowhead.com/classic/{}={}"
WORKERS = 2
SIDES = {1: "alliance", 2: "horde", 3: "both"}
TYPES = {1: "group", 41: "pvp", 62: "raid", 81: "dungeon"}    # Wowhead quest "type"; none: normal
CLASSES = {1: "战士", 2: "圣骑士", 4: "猎人", 8: "盗贼", 16: "牧师", 64: "萨满", 128: "法师", 256: "术士", 1024: "德鲁伊"}
MAX_ID = 10000        # 1.12's quests end below this; Wowhead Classic also lists Season of Discovery ones (Q81570 ...)
KIND_ZH = {"talk": "对话", "deliver": "送信", "kill": "击杀", "collect": "收集", "explore": "探索", "escort": "护送",
           "other": "其他"}
RATING = {"talk": 5, "deliver": 5, "kill": 4, "explore": 4, "escort": 2, "collect": 2, "other": 2}

_ZONE_QUESTS = re.compile(r"template: 'quest', id: 'quests'.*?data:\s*(\[.*?\])\s*\}\);", re.S)
_START = re.compile(r"(Start|End): \[url=\\?/classic\\?/(npc|object|item)=(\d+)[^\]]*\]([^\[]*)\[\\?/url\]")
_OBJECTIVE = re.compile(r'<h1 class="heading-size-1">[^<]*</h1>(.*?)(?:<table|<h2|<script)', re.S)
_SERIES = re.compile(r'<table class="series">(.*?)</table>', re.S)
_SERIES_ROW = re.compile(r"<tr><th>\d+\.</th><td><div>(.*?)</div></td></tr>", re.S)
_QUEST_LINK = re.compile(r"/classic/quest=(\d+)")
_REQ_TABLE = re.compile(r'<h1 class="heading-size-1">[^<]*</h1>[^<]*(?:<(?!table)[^>]*>[^<]*)*<table class="icon-list">(.*?)</table>',
                        re.S)
_REQ_ROW = re.compile(r'<tr data-icon-list-quantity="(\d+)">.*?/classic/item=(\d+)/[^"]*"[^>]*>([^<]*)</a>([^<]*)', re.S)
QUEST_V = 2       # the parse's version: a cached quest page parsed by an older one is read again (requires: v2)


def _text(fragment):
    t = htmlmod.unescape(re.sub(r"<[^>]+>", "", fragment or "")).replace('\\"', '"').replace("\\/", "/")
    return re.sub(r"\s+", " ", t).strip()


def parse_zone(page):
    """A zone page -> [{"id", "name", "level", "reqlevel", "side", "type", "xp"}] (its quest list)."""
    m = _ZONE_QUESTS.search(page or "")
    if not m:
        return []
    try:
        data = json.loads(m.group(1))
    except ValueError:
        return []
    out = []
    for q in data:
        if not isinstance(q, dict) or not isinstance(q.get("id"), int):
            continue
        rc = q.get("reqclass") if isinstance(q.get("reqclass"), int) else 0
        out.append({"id": q["id"], "name": q.get("name"), "level": q.get("level"), "reqlevel": q.get("reqlevel"),
                    "side": SIDES.get(q.get("side"), "?"), "type": TYPES.get(q.get("type")), "xp": q.get("xp"),
                    "classes": [v for k, v in CLASSES.items() if rc & k]})
    return out


def parse_quest(page):
    """A quest page -> {"objective", "start", "end" ({"kind", "id", "name"} or None), "prev": [quest id], "sharable",
    "requires": [{"id", "name", "count", "provided"}] (the items to hand in), "_v"}.
    prev: the series entry right before this quest (the bold one), [] when it is the first or there is no series."""
    out = {"objective": None, "start": None, "end": None, "prev": [], "sharable": "Sharable[" in (page or ""),
           "requires": [], "_v": QUEST_V}
    t = _REQ_TABLE.search(page or "")
    if t:   # the items to hand in, listed under the objective ("(Provided)": given at the start, a delivery)
        out["requires"] = [{"id": int(i), "name": _text(n), "count": int(c), "provided": "(Provided)" in tail}
                           for c, i, n, tail in _REQ_ROW.findall(t.group(1))]
    for which, kind, iid, name in _START.findall(page or ""):
        key = "start" if which == "Start" else "end"
        if out[key] is None:
            out[key] = {"kind": kind, "id": int(iid), "name": _text(name)}
    m = _OBJECTIVE.search(page or "")
    if m:
        out["objective"] = _text(m.group(1))
    s = _SERIES.search(page or "")
    if s:
        rows = _SERIES_ROW.findall(s.group(1))
        for i, row in enumerate(rows):
            if "<b>" in row and i > 0:
                q = _QUEST_LINK.search(rows[i - 1])
                if q:
                    out["prev"] = [int(q.group(1))]
                break
    return out


def classify(objective):
    """The objective line -> talk / deliver / kill / collect / explore / escort / other."""
    t = (objective or "").lower()
    if not t:
        return "other"
    counted = re.search(r"\b(bring|collect|gather|obtain|retrieve|recover|get|acquire|wants?|needs?)\s+(\d+)\b", t)
    if re.search(r"\b(escort|protect|guide)\b", t):
        return "escort"
    if re.search(r"\b(kill|slay|destroy|defeat|slaughter)\b", t) and not counted:
        return "kill"
    if counted:
        return "collect"
    if re.search(r"\b(bring|take|deliver|return|give|show|carry)\b[^.]*\bto\b", t):
        return "deliver"
    if re.search(r"\b(explore|scout|investigate|search|locate)\b", t):
        return "explore"
    if re.search(r"\b(speak|talk|report|seek out|meet|visit|find|get information|ask)\b", t):
        return "talk"
    return "other"


def rating(row):
    """The user's quest filter (msg_89ed32c49faa) as a number: 0 for group / raid / dungeon / PvP quests."""
    if row.get("type"):
        return 0
    return RATING.get(row.get("kind"), 2)


class Offline(RuntimeError):
    """No fetch this run: --cache-only, or the breaker tripped (Wowhead kept refusing)."""


class Cache:
    def __init__(self, root=CACHE, fetch=None, refresh=False, offline=False):
        self.root = Path(root)
        self.fetch = fetch or _get
        self.refresh = refresh
        self.offline = offline    # True: cache only (--cache-only)
        self.skipped = 0          # pages not cached and not fetched (offline or the breaker)

    def get(self, kind, iid, parse, version=None):
        path = self.root / f"{kind}-{int(iid)}.json"
        if not self.refresh:
            try:
                v = json.loads(path.read_text(encoding="utf-8"))
                if version is None or (isinstance(v, dict) and v.get("_v") == version):
                    return v
            except (OSError, ValueError):
                pass
        if self.offline:
            self.skipped += 1
            raise Offline("只用缓存")
        try:
            page = self.fetch(BASE.format(kind, int(iid)))
        except Offline:
            self.skipped += 1           # the breaker had tripped: no fetch, counted for the closing note
            raise
        value = parse(page)
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
        return value


class Pacer:
    """At most one request every min_s across all threads (Wowhead answers 403 to a burst: 2026-12-12 16:09, 4
    threads, ~170 pages, then every page 403); a 403 / 429 waits backoff_s (each at most max_wait_s, 5 s: the user's
    no-sleep-over-5s rule) and tries again; still refused: broken (the run's breaker, _get)."""
    def __init__(self, min_s=1.0, backoff_s=(5.0,), sleep=time.sleep, clock=time.monotonic, max_wait_s=5.0):
        import threading
        self.min_s, self.backoff_s, self.sleep, self.clock = min_s, backoff_s, sleep, clock
        self.max_wait_s = max_wait_s
        self.lock, self.next_t = threading.Lock(), 0.0
        self.broken = False       # a page still refused after every back-off: no more fetches this run

    def wait(self):
        with self.lock:
            now = self.clock()
            t = max(now, self.next_t)
            self.next_t = t + self.min_s
        if t > now:
            self.sleep(t - now)

    def hold(self, s):
        with self.lock:
            self.next_t = max(self.next_t, self.clock() + s)


PACER = Pacer()


def _retry_after(e):
    """An HTTPError's Retry-After in seconds (a number only), else None."""
    try:
        v = (e.headers or {}).get("Retry-After")
        return float(v) if v is not None else None
    except (TypeError, ValueError, AttributeError):
        return None


def _get(url, timeout=30, pacer=None, opener=None):
    """One page. Refused (403 / 429 / 503): the pacer's back-offs (Retry-After when longer, at most max_wait_s);
    still refused after the last: the breaker trips (pacer.broken) and the error is raised; once broken, raises
    Offline at once."""
    pacer = pacer or PACER
    opener = opener or urllib.request.urlopen
    if pacer.broken:
        raise Offline("Wowhead 一直拒绝（403/429），本次不再取新页")
    tries = (0.0,) + tuple(pacer.backoff_s)
    err, blocked = None, False
    for k, back in enumerate(tries):
        if pacer.broken:
            raise Offline("Wowhead 一直拒绝（403/429），本次不再取新页")
        if back:
            ra = _retry_after(err) if blocked else None
            pacer.hold(min(max(back, ra or 0.0), pacer.max_wait_s))
        pacer.wait()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with opener(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            err = e
            if e.code not in (403, 429, 503):
                raise
            blocked = True
        except (OSError, ValueError) as e:
            err, blocked = e, False
    if blocked:
        pacer.broken = True
    raise err


def npc_place(page, zones):
    """An NPC's or an object's page -> {"zone", "map", "x", "y", "spawns"} at its first spawn point, or None (no map
    data)."""
    p = wowhead.parse(page)
    for area, pts in (p.get("zones") or {}).items():
        try:
            row, world = wowhead.to_world(zones, area, pts[:1])
        except ValueError:
            continue
        return {"zone": row["zone"], "map": row["map_id"], "x": world[0][0], "y": world[0][1], "spawns": len(pts)}
    return None


def query(zone_names, lo=None, hi=None, side="alliance", kinds=None, cache=None, zones=None, npc=True,
          workers=WORKERS, log=None, classes=None, all_ids=False):
    """-> rows sorted by zone (as given), rating (high first), level: each {"zone", "id", "name", "level",
    "reqlevel", "side", "type", "kind", "kind_zh", "rating", "objective", "start", "start_at", "end", "prev",
    "sharable", "xp"}."""
    cache = cache or Cache()
    zones = zones or Zones()
    rows = []
    for zname in zone_names:
        z = zones.find(zname)
        listed = _safe(cache.get, log, "zone", z["area_id"], parse_zone)
        if listed is None:
            continue
        keep = [q for q in listed if (lo is None or (q["level"] or 0) >= lo) and (hi is None or (q["level"] or 0) <= hi)
                and (side in (None, "any") or q["side"] in (side, "both")) and (all_ids or q["id"] < MAX_ID)
                and (not q.get("classes") or classes is None or set(q["classes"]) & set(classes))]
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            details = list(ex.map(lambda q: _safe(cache.get, log, "quest", q["id"], parse_quest, QUEST_V), keep))
        for q, d in zip(keep, details):
            d = d or {}
            kind = classify(d.get("objective"))
            if kind in ("talk", "deliver", "explore", "other") and \
                    any(not x.get("provided") for x in d.get("requires") or []):
                kind = "collect"   # an item to hand in that is not given at the start (Q1439 Tyranis' Pendant)
            row = dict(q, zone=z["zone"], objective=d.get("objective"), start=d.get("start"), end=d.get("end"),
                       prev=d.get("prev") or [], sharable=d.get("sharable"), kind=kind, kind_zh=KIND_ZH[kind],
                       requires=[x for x in d.get("requires") or [] if not x.get("provided")])
            row["rating"] = rating(row)
            rows.append(row)
    if kinds:
        rows = [r for r in rows if r["kind"] in kinds]
    if npc:
        # the start's position: an NPC's or a world object's spawn points (Black Shield, Hoofprints ...: the wow
        # commander 2026-12-12 msg_7d45ef87c6a3), from its Wowhead page; an item start has none
        keys = sorted({(r["start"]["kind"], r["start"]["id"]) for r in rows
                       if (r.get("start") or {}).get("kind") in ("npc", "object")})
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            places = dict(zip(keys, ex.map(lambda k: _safe(cache.get, log, k[0], k[1], lambda p: npc_place(p, zones)),
                                           keys)))
        for r in rows:
            s = r.get("start") or {}
            r["start_at"] = places.get((s.get("kind"), s.get("id")))
    order = {zones.find(z)["zone"]: i for i, z in enumerate(zone_names)}
    rows.sort(key=lambda r: (order.get(r["zone"], 99), -r["rating"], r["level"] or 0, r["id"]))
    return rows


def _safe(fn, log, *a):
    try:
        return fn(*a)
    except Offline:
        return None                     # not fetched on purpose: counted in Cache.skipped, one note at the end
    except Exception as e:  # noqa: BLE001
        if log:
            log(f"{a[0]} {a[1]}: {type(e).__name__}: {e}")
        return None


def _needs(r):
    """" 要交:Tyranis' Pendant x1" for the items to hand in (none: "")."""
    items = r.get("requires") or []
    return (" 要交:" + "、".join(f"{x['name']} x{x['count']}" for x in items)) if items else ""


def line(r):
    s, at = r.get("start") or {}, r.get("start_at")
    giver = f"{s.get('name')}" if s else "?"
    if s and s.get("kind") != "npc":
        giver += f"[{ {'object': '物体', 'item': '物品'}.get(s.get('kind'), s.get('kind')) }]"
    if at:
        giver += f"({at['x']:.0f},{at['y']:.0f})" + (f"x{at['spawns']}" if (at.get("spawns") or 1) > 1 else "")
    stars = "✗" if r["rating"] == 0 else "★" * r["rating"]
    extra = (f" {r['type']}" if r.get("type") else "") + (f" 职业:{'/'.join(r['classes'])}" if r.get("classes") else "")
    if at and at.get("zone") != r.get("zone"):
        giver += f"@{at['zone']}"
    pre = ",".join(f"Q{p}" for p in r.get("prev") or []) or "-"
    return (f"[{r['zone']}] {stars} Q{r['id']} {r['name']} L{r['level']}(需{r['reqlevel']}){extra} {r['kind_zh']}"
            f"{'（查掉落方式）' if r['kind'] == 'collect' else ''}"
            + _needs(r) + f" | 起 {giver} | 前置 {pre}"
            + (f" | {r['party_text']}" if r.get("party_text") else "") + f" | {r.get('objective') or ''}")


def add_party(rows, party, show_done=False):
    """Each row gets "party" ({member: {"status", "reason"?}}) and "party_text"; rows every member has turned in are
    dropped unless show_done. -> (rows, hidden count)."""
    from . import questparty
    st = party.statuses([r["id"] for r in rows])
    kept, hidden = [], 0
    for r in rows:
        r["party"] = st.get(r["id"]) or {}
        r["party_text"] = questparty.text(r["party"], party.members)
        if questparty.all_done(r["party"]) and not show_done:
            hidden += 1
            continue
        kept.append(r)
    return kept, hidden


def main(argv=None, cache=None, zones=None, party=None):
    ap = argparse.ArgumentParser(prog="python3 -m collector.quests", description=__doc__.split("\n\n")[0])
    ap.add_argument("--zone", action="append", required=True, help="a zone name or area id; repeat for several")
    ap.add_argument("--min", type=int, help="lowest quest level")
    ap.add_argument("--max", type=int, help="highest quest level")
    ap.add_argument("--side", default="alliance", choices=["alliance", "horde", "any"])
    ap.add_argument("--type", action="append", choices=sorted(KIND_ZH), help="objective types to keep; repeatable")
    ap.add_argument("--no-group", action="store_true", help="drop group / raid / dungeon / PvP quests")
    ap.add_argument("--classes", default="战士,圣骑士,牧师,法师,盗贼",
                    help="class quests kept only for these classes (default: the five's; 'all': every class)")
    ap.add_argument("--all-ids", action="store_true", help=f"keep quest ids >= {MAX_ID} (Season of Discovery)")
    ap.add_argument("--no-npc", action="store_true", help="skip the start NPCs' positions (fewer pages)")
    ap.add_argument("--refresh", action="store_true", help="fetch the pages again (ignore data/wowhead/)")
    ap.add_argument("--cache-only", action="store_true",
                    help="never fetch: only what data/wowhead/ has (quests without a cached page show no details)")
    ap.add_argument("--no-party", action="store_true",
                    help="skip each member's state (rewarded / in log / available / unavailable) from the game")
    ap.add_argument("--show-done", action="store_true", help="keep the quests all five have turned in")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.refresh and a.cache_only:
        ap.error("--refresh and --cache-only exclude each other")
    cache = cache or Cache(refresh=a.refresh, offline=a.cache_only)
    try:
        classes = None if a.classes == "all" else [c.strip() for c in a.classes.split(",") if c.strip()]
        rows = query(a.zone, a.min, a.max, a.side, set(a.type or ()), cache=cache, zones=zones, npc=not a.no_npc,
                     log=lambda m: print(f"quests: {m}", file=sys.stderr), classes=classes, all_ids=a.all_ids)
    except ValueError as e:
        print(f"quests: {e}", file=sys.stderr)
        return 2
    if a.no_group:
        rows = [r for r in rows if not r.get("type")]
    hidden = 0
    if not a.no_party and rows:
        try:
            if party is None:
                from . import questparty
                party = questparty.Party(log=lambda m: print(f"quests: {m}", file=sys.stderr))
            rows, hidden = add_party(rows, party, a.show_done)
        except Exception as e:  # noqa: BLE001
            print(f"quests: party state not read ({type(e).__name__}: {str(e)[:120]}); listing without it",
                  file=sys.stderr)
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    else:
        for r in rows:
            print(line(r))
        print(f"共 {len(rows)} 个任务" + (f"（另有 {hidden} 个五人都已完成，已隐藏；--show-done 显示）" if hidden else ""),
              file=sys.stderr)
    if getattr(cache, "skipped", 0):
        why = "只用缓存（--cache-only）" if getattr(cache, "offline", False) else "Wowhead 一直拒绝（403/429），后面的页没再取"
        print(f"quests: {cache.skipped} 页没有缓存、这次没取到（{why}）：那些任务缺目标 / 起点等详情，过几分钟再跑一次补上",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
