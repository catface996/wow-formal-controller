"""The fixed NPCs the party has seen (quest givers, vendors, trainers, flight masters, bankers, innkeepers ...), kept
past the sightings cache's 10 minutes: in memory for the queries and in data/atlas.json across restarts.

User 2026-12-05 (through the orca supervisor, who asked for it because sub-agents lost Sven Yorgen, Lucius and Watcher
Dodds once they were out of the 10-minute cache): "可以保存到文件，也要在内存中，加速查询，其他的你自行判断". This changes
the earlier "直接放在内存中，不放json，不放Redis" for these NPCs only; the 10-minute cache (collector/sightings.py) stays
memory-only.

What goes in: a sighting in category npc (kind npc, or a friendly creature) with a service role (any role but
"gossip"), or a quest marker. One record per NPC: the same template entry within SAME_YD of a record on the same map
is that record (an NPC that walks about stays one; the entity id is not the key, its spawn part is not checked to
survive a server restart). A record keeps where it was last seen, its roles, level, first / last seen, how many rounds
saw it, and the quest marker each member saw (marker_hint, a hint only: see sightings.py).

Writing: the collector's round only changes the memory (under a lock); a daemon thread writes the file when something
changed (a new NPC, a move of MOVE_YD or more, new roles or name, a marker, or TOUCH_S since its last saved sighting),
at most every SAVE_S, by a temp file and os.replace (retried: Windows refuses to replace a file another process has
open). A file that cannot be read is kept aside as atlas.json.bak-<time> and the atlas starts empty."""
import json
import math
import os
import threading
import time
from pathlib import Path

SAME_YD = 30.0
MOVE_YD = 5.0
TOUCH_S = 300.0
SAVE_S = 10.0
SCHEMA = 1


def fixed_npc(state, category):
    """A sighting the atlas keeps: an NPC with a service role or a quest marker."""
    if category != "npc":
        return False
    roles = set(state.get("roles") or []) - {"gossip"}
    return bool(roles) or state.get("quest_status") not in (None, "")


def _d2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1]) if a and b else math.inf


class Atlas:
    def __init__(self, path):
        self.path = Path(path)
        self.items = {}          # key -> record
        self.lock = threading.Lock()
        self.dirty = False
        self.saved_t = None
        self.load_error = None
        self.save_error = None
        self._stop = threading.Event()
        self._thread = None
        self.load()

    # ---- file --------------------------------------------------------------------------------------------------
    def load(self):
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            recs = raw.get("npcs") if isinstance(raw, dict) else None
            if not isinstance(recs, list):
                raise ValueError("no 'npcs' list")
            self.items = {r["key"]: r for r in recs if isinstance(r, dict) and r.get("key") and r.get("pos")}
            for r in self.items.values():
                r["saved_seen"] = r.get("last_seen")   # as in the file: not dirty until seen again TOUCH_S later
        except FileNotFoundError:
            self.items = {}
        except (OSError, ValueError, KeyError, TypeError) as e:
            self.load_error = f"{type(e).__name__}: {str(e)[:160]}"
            self.items = {}
            try:
                self.path.replace(self.path.with_name(f"{self.path.name}.bak-{time.strftime('%Y%m%d%H%M%S')}"))
            except OSError:
                pass

    def save(self):
        """Write the file now when something changed. -> True when written."""
        with self.lock:
            if not self.dirty:
                return False
            data = {"schema": SCHEMA, "saved": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "npcs": sorted(({k: v for k, v in r.items() if k != "saved_seen"} for r in self.items.values()),
                                   key=lambda r: r["key"])}
            self.dirty = False
            for r in self.items.values():
                r["saved_seen"] = r["last_seen"]
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            for k in range(5):
                try:
                    os.replace(tmp, self.path)
                    break
                except PermissionError:
                    if k == 4:
                        raise
                    time.sleep(0.1 * (k + 1))
            self.saved_t, self.save_error = time.time(), None
            return True
        except OSError as e:
            self.save_error = f"{type(e).__name__}: {str(e)[:160]}"
            with self.lock:
                self.dirty = True   # try again on the next save
            return False

    def start(self, every_s=SAVE_S):
        """The writer thread (daemon): saves every every_s when something changed."""
        if self._thread is None:
            def loop():
                while not self._stop.wait(every_s):
                    self.save()
            self._thread = threading.Thread(target=loop, name="atlas-writer", daemon=True)
            self._thread.start()

    def close(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self.save()

    # ---- writing (the collector's round, through Sightings) ----------------------------------------------------
    def note(self, ts, eid, entry, pos, map_id, zone, state, viewer):
        """One sighting of a fixed NPC (sightings.py calls this under its own lock)."""
        if not pos:
            return
        name = state.get("name")
        with self.lock:
            rec = None
            for r in self.items.values():
                same = (r.get("entry") == entry) if entry is not None else (r.get("name") == name)
                if same and r.get("map") == map_id and _d2(r["pos"], pos) <= SAME_YD:
                    rec = r
                    break
            if rec is None:
                key = f"{entry if entry is not None else name}@{map_id}:{round(pos[0])},{round(pos[1])}"
                rec = self.items[key] = {"key": key, "entry": entry, "name": name, "map": map_id, "pos": list(pos),
                                         "first_seen": ts, "last_seen": None, "rounds": 0, "saved_seen": None}
                self.dirty = True
            if _d2(rec["pos"], pos) >= MOVE_YD:
                rec["pos"], self.dirty = list(pos), True
            roles = sorted(set(state.get("roles") or []))
            if roles != rec.get("roles") or name != rec.get("name"):
                rec["roles"], rec["name"], self.dirty = roles, name, True
            for k in ("level", "reaction", "kind"):
                if state.get(k) is not None:
                    rec[k] = state[k]
            rec.update(id=eid, zone=zone or rec.get("zone"))
            if rec["last_seen"] != ts:
                rec["rounds"] += 1
            rec["last_seen"] = ts
            qs = state.get("quest_status")
            if qs not in (None, ""):
                hints = rec.setdefault("marker_hint", {})
                if (hints.get(viewer) or {}).get("marker") != qs:
                    self.dirty = True
                hints[viewer] = {"marker": qs, "seen_t": ts}
            if rec.get("saved_seen") is None or ts - rec["saved_seen"] >= TOUCH_S:
                self.dirty = True

    # ---- reading (the HTTP threads) -------------------------------------------------------------------------------
    def records(self):
        with self.lock:
            return [dict({k: v for k, v in r.items() if k != "saved_seen"},
                         marker_hint={k: dict(v) for k, v in (r.get("marker_hint") or {}).items()})
                    for r in self.items.values()]

    def stats(self):
        with self.lock:
            return {"entries": len(self.items), "path": str(self.path), "saved_t": self.saved_t,
                    "load_error": self.load_error, "save_error": self.save_error}
