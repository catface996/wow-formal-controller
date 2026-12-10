"""The water memory (small-4 C, Supervisor msg_5486c43a8f97; longmove/water.py): W5's stop for the main's second dive
("这段路线在水下") is remembered; a later start whose walks pass within water_memory_yd (40) of it is refused, a planned
route that does stops, unless ignore_water; POST /plan says would_refuse; GET /api/longmove/water lists, POST
/api/longmove/water/forget forgets. The repro: 2026-12-10 Duskwood, the 08:40:11 stop and the 08:40:21 / 08:41:13
starts on the same route (logs/longmove.jsonl seq 511-536).
Run from the project root: python -m unittest discover -s longmove/tests -t ."""
import json
import math
import re
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from longmove import config, water
from longmove import live as live_mod
from longmove.engine import Walker
from longmove.http import make_server, serve_in_thread
from longmove.tests.test_engine import START_OFF, World, walk_seg, walker

# logs/longmove.jsonl 2026-12-10: dive 1 at 08:39:21.95 (seq 511), dive 2 at 08:40:11.00 and the stop (seq 518-520)
DIVE1, DIVE2 = (-10998.0, 533.3, 16.0), (-10995.1, 533.0, 19.3)
BANK = (-10985.0, 533.0, 20.4)                    # where that walk came from (the east bank)
END = (-11628.0, -54.0, 11.0)                     # "to": "0:-11628,-54,11"
MAIN_0841 = (-11020.0, 504.5, 18.6)               # 08:41:13: the third start set off from here (37.8 yd from DIVE2)
WHY = "主力第 2 次在 [-10995.1, 533.0, 19.3] 附近潜到水下没气（这段路线在水下）"
END_PLACE = {"key": "E", "kind": "end", "name": "-11628.0,-54.0,11.0", "map": 0, "pos": list(END)}


class WaterWorld(World):
    """test_engine's World with the water file (load_water / save_water) and a plan from the main's own position."""

    def __init__(self, segments, start=(0.0, 0.0, 0.0)):
        super().__init__(segments, start=start)
        self.water_in, self.saved_water, self.water_saves = None, None, 0
        self.plans = lambda req: {"ok": True, "total_s": 60, "warnings": [], "to": END_PLACE,
                                  "segments": [walk_seg(1, self.m[self.main]["pos"], END)]}

    def load_water(self):
        return self.water_in

    def save_water(self, d):
        self.water_saves += 1
        self.saved_water = json.loads(json.dumps(d))


def short_of_air(wd, pos, left=58.0):
    m = wd.m["Owentank"]
    m["pos"], m["swimming"], m["breath"] = list(pos), True, {"remaining_sec": left, "max_sec": 60, "state": "draining"}


def breathes(wd, pos):
    m = wd.m["Owentank"]
    m["pos"], m["swimming"], m["breath"] = list(pos), True, None


def remembered(t, *places):
    """water.json as the memory writes it: places [(map, [dive points])], all stopped at t."""
    return {"places": [{"id": i + 1, "map": mp, "at": list(d[-1]), "dives": [list(q) for q in d], "t": t,
                        "last_t": t, "stops": 1, "why": WHY, "to": "0:-11628,-54,11"}
                       for i, (mp, d) in enumerate(places)], "next_id": len(places) + 1}


class Memory(unittest.TestCase):
    def test_remember_merge_and_new(self):
        m = water.Memory()
        p, new = m.remember(0, [DIVE1, DIVE2], 1000.0, WHY, "0:-11628,-54,11")
        self.assertTrue(new)
        self.assertEqual((p["id"], p["map"], p["at"], p["dives"], p["stops"]), (1, 0, list(DIVE2), [list(DIVE1), list(DIVE2)], 1))
        q, new = m.remember(0, [DIVE2, (-10998.8, 529.4, 19.3)], 1041.0, "second")   # 08:40:52, 5.1 yd from DIVE2
        self.assertEqual((new, q["id"], q["stops"], q["last_t"], q["t"]), (False, 1, 2, 1041.0, 1000.0))
        self.assertEqual(q["dives"][-1], [-10998.8, 529.4, 19.3], "a new dive point is added, the same one is not")
        self.assertEqual(len(q["dives"]), 3)
        r, new = m.remember(0, [(-10900.0, 533.0, 19.0)], 1100.0)                    # 95 yd off: another place
        self.assertEqual((new, r["id"]), (True, 2))
        s, new = m.remember(1, [DIVE2], 1100.0)                                       # another map
        self.assertEqual((new, s["id"]), (True, 3))
        self.assertEqual(m.remember(None, [DIVE2], 1100.0), (None, False))
        self.assertEqual(m.remember(0, [None, "x"], 1100.0), (None, False))

    def test_merge_distance(self):
        for d, merged in ((9.9, True), (10.1, False)):
            m = water.Memory()
            m.remember(0, [(0.0, 0.0, 0.0)], 1.0)
            _p, new = m.remember(0, [(d, 0.0, 0.0)], 2.0)
            self.assertEqual(new, not merged, d)

    def test_hits_by_2d_distance_to_the_lines_nearest_first(self):
        m = water.Memory(remembered(1000.0, (0, [DIVE1, DIVE2]), (0, [(-10900.0, 533.0, 19.0)]), (1, [DIVE2])))
        h = m.hits(0, [[(-10995.1, 494.0, 60.0), (-10995.1, 493.0, 60.0)]], 40.0)      # 39 yd south, 41 up
        self.assertEqual([(x["id"], x["yd"], x["at"]) for x in h], [(1, 39, list(DIVE2))], "2-D: the height left out")
        self.assertEqual(m.hits(0, [[(-10995.1, 492.5, 19.0)]], 40.0), [], "40.5 yd")
        line = [(-10890.0, 533.0, 20.0), (-11100.0, 533.0, 20.0)]
        self.assertEqual([x["id"] for x in m.hits(0, [line], 40.0)], [1, 2])
        self.assertEqual([x["id"] for x in m.hits(1, [line], 40.0)], [3])
        self.assertEqual(m.hits(None, [line], 40.0), [])
        self.assertEqual(m.hits(0, [[None, (-10995.1, 540.0, 19.0)]], 40.0)[0]["id"], 1, "a line end not known")

    def test_forget_by_id_or_place(self):
        m = water.Memory(remembered(1000.0, (0, [DIVE1, DIVE2]), (0, [(-10900.0, 533.0, 19.0)]), (1, [DIVE2])))
        self.assertEqual([p["id"] for p in m.forget(place_id=2)], [2])
        self.assertEqual([p["id"] for p in m.forget(0, [-10998.0, 540.0, 16.0], 10.0)], [1], "a dive within 10 yd")
        self.assertEqual(m.forget(0, [-10998.0, 545.0, 16.0], 10.0), [])
        self.assertEqual([p["id"] for p in m.places], [3])
        self.assertEqual([p["id"] for p in m.forget(None, list(DIVE2), 1.0)], [3], "any map without one")

    def test_the_file_round_trip_and_bad_entries(self):
        m = water.Memory()
        m.remember(0, [DIVE1, DIVE2], 1000.0, WHY, "0:-11628,-54,11")
        raw = json.loads(json.dumps(m.to_json()))
        n = water.Memory(raw)
        self.assertEqual((n.places, n.next_id, n.bad), (m.places, 2, 0))
        raw["places"] += [{"id": "x"}, 5, {"id": 7, "map": 0, "t": 1.0}, {"id": 8, "map": True, "at": [1, 2, 3], "t": 1}]
        n = water.Memory(raw)
        self.assertEqual(([p["id"] for p in n.places], n.bad), ([1], 4))
        self.assertEqual(water.Memory({"places": [{"id": 9, "map": 0, "dives": [[1, 2, 3]], "t": 5}]}).next_id, 10)
        self.assertEqual(water.Memory("not a dict").places, [])

    def test_places_never_expire_only_a_size_bound(self):
        m = water.Memory(keep=3)
        for k in range(5):
            m.remember(0, [(100.0 * k, 0.0, 0.0)], 1000.0 + k)
        self.assertEqual([p["id"] for p in m.places], [3, 4, 5], "the least recently stopped at go first")
        self.assertEqual(water.KEEP, 200)
        old = water.Memory(remembered(0.0, (0, [DIVE2])))
        self.assertEqual(len(old.hits(0, [[DIVE2]], 40.0)), 1, "a place stopped at epoch 0 still counts")

    def test_describe(self):
        h = {"last_t": 1000.0, "at": [-10995.1, 533.0, 19.3]}
        self.assertEqual(water.describe(h, 1010.0), "1 分钟前因为在水下停过（在 [-10995.1, 533.0, 19.3] 附近）")
        self.assertEqual(water.describe(h, 1000.0 + 600), "10 分钟前因为在水下停过（在 [-10995.1, 533.0, 19.3] 附近）")
        self.assertEqual(water.describe(h, 1000.0 + 3 * 3600), "3 小时前因为在水下停过（在 [-10995.1, 533.0, 19.3] 附近）")


class LiveFile(unittest.TestCase):
    """live.Live.load_water / save_water on a temporary folder (never the project's data/longmove/water.json)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.live = SimpleNamespace(water_path=self.dir / "data" / "longmove" / "water.json")

    def test_missing_file_is_no_memory_and_a_save_writes_it_whole(self):
        self.assertIsNone(live_mod.Live.load_water(self.live))
        d = remembered(1000.0, (0, [DIVE1, DIVE2]))
        live_mod.Live.save_water(self.live, d)
        self.assertEqual(json.loads(self.live.water_path.read_text(encoding="utf-8")), d)
        self.assertEqual(live_mod.Live.load_water(self.live), d)
        self.assertEqual([p.name for p in self.live.water_path.parent.iterdir()], ["water.json"],
                         "the temp file was replaced into place")

    def test_a_bad_file_is_set_aside(self):
        self.live.water_path.parent.mkdir(parents=True)
        self.live.water_path.write_text("[1, 2", encoding="utf-8")
        with self.assertRaises(ValueError) as cm:
            live_mod.Live.load_water(self.live)
        self.assertIn("copied to water.bad-", str(cm.exception))
        self.assertEqual([p.name.startswith("water.bad-") for p in self.live.water_path.parent.iterdir()].count(True), 1)

    def test_a_replace_refused_a_few_times_is_retried(self):
        calls = []
        real = live_mod.os.replace

        def flaky(a, b):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError(32, "in use")
            return real(a, b)
        from unittest import mock
        with mock.patch.object(live_mod.os, "replace", flaky), mock.patch.object(live_mod.time, "sleep", lambda s: None):
            live_mod.Live.save_water(self.live, {"places": [], "next_id": 1})
        self.assertEqual(len(calls), 3)
        self.assertEqual(json.loads(self.live.water_path.read_text(encoding="utf-8"))["next_id"], 1)
        with mock.patch.object(live_mod.os, "replace", lambda a, b: (_ for _ in ()).throw(PermissionError(32, "x"))), \
                mock.patch.object(live_mod.time, "sleep", lambda s: None):
            with self.assertRaises(PermissionError):
                live_mod.Live.save_water(self.live, {"places": [], "next_id": 2})
        self.assertEqual(json.loads(self.live.water_path.read_text(encoding="utf-8"))["next_id"], 1,
                         "a write that could not be replaced into place leaves the file as it was")
        self.assertEqual([p.name for p in self.live.water_path.parent.iterdir()], ["water.json"],
                         "and no temp file behind")

    def test_two_writers_never_share_a_temp_file(self):
        """review-small4-20261210 low 6: the tick's write (W5's stop) and a forget's at the same time. Writer A's
        replace waits while writer B (another thread) writes and replaces whole, then A's goes on: with one shared
        water.tmp (930baf1) B's replace took A's temp file away (FileNotFoundError: A's newer snapshot never on disk)."""
        from unittest import mock
        real, used = live_mod.os.replace, []

        def slow(a, b):
            used.append(Path(a).name)
            if len(used) == 1:
                t = threading.Thread(target=live_mod.Live.save_water, args=(self.live, {"places": [], "next_id": 2}))
                t.start()
                t.join()
            return real(a, b)
        with mock.patch.object(live_mod.os, "replace", slow):
            live_mod.Live.save_water(self.live, {"places": [], "next_id": 3})
        self.assertEqual(len(set(used)), 2, used)
        self.assertTrue(all(n.startswith("water.") and n.endswith(".tmp") for n in used), used)
        self.assertEqual(json.loads(self.live.water_path.read_text(encoding="utf-8"))["next_id"], 3, "A's, whole")
        self.assertEqual([p.name for p in self.live.water_path.parent.iterdir()], ["water.json"])


class Writes(unittest.TestCase):
    """review-small4-20261210 low 6: the walker's snapshot of the memory (to_json) is taken under water_lock, and
    snapshot and write under water_save_lock (one write at a time, in the order of the snapshots); the memory's
    readers (the plan's note, GET water) do not wait for the file."""

    def test_the_snapshot_under_the_lock_the_write_after_it_in_order(self):
        wd = WaterWorld([walk_seg(1, DIVE2, END)], start=DIVE2)
        w = walker(wd)
        seen, real = [], w.water.to_json

        def snap():
            seen.append(("to_json", w.water_lock.locked(), w.water_save_lock.locked()))
            return real()

        def save(d):
            seen.append(("save", w.water_lock.locked(), w.water_save_lock.locked(), len(d["places"])))
        w.water.to_json, wd.save_water = snap, save
        w._water_learn(0, [DIVE2], WHY)
        w.water_forget(place_id=1)
        self.assertEqual(seen, [("to_json", True, True), ("save", False, True, 1),
                                ("to_json", True, True), ("save", False, True, 0)])
        self.assertFalse(w.water_lock.locked() or w.water_save_lock.locked())


class Duskwood20261210(unittest.TestCase):
    """08:39:21 the main dived (dive 1) at DIVE1 and went back up; 08:40:11 it dived again at DIVE2 (4.1 yd off) and W5
    stopped the move "主力第 2 次 ... 这段路线在水下". Then the helmsman started the same route again at 08:40:21 (from
    DIVE2) and 08:41:13 (from MAIN_0841): both walked into the same river. Now both are refused."""

    def stopped(self):
        """The walk from the bank, W5's two dives, the stop -> (world, walker)."""
        wd = WaterWorld([walk_seg(1, BANK, END)], start=BANK)
        w = walker(wd)
        self.assertTrue(w.start("0:-11628,-54,11", walk_only=True)["ok"])
        wd.run(w, 2)
        short_of_air(wd, DIVE1)
        w.tick()                                                       # dive 1: back up to its last air
        breathes(wd, (-10998.0, 533.3, 21.0))
        for _ in range(3):
            wd.advance()
            breathes(wd, (-10998.0, 533.3, 21.0))
            w.tick()
        self.assertEqual(w.phase, "moving", w.why)
        short_of_air(wd, DIVE2)
        w.tick()                                                       # dive 2 near dive 1: the stop
        self.assertEqual(w.phase, "stopped")
        self.assertIn("这段路线在水下", w.why)
        return wd, w

    def test_the_stop_is_remembered_with_its_dive_points_and_written(self):
        wd, w = self.stopped()
        learned = [e for e in wd.events if e["event"] == "water_learned"]
        self.assertEqual(len(learned), 1)
        e = learned[0]
        self.assertEqual((e["map"], e["at"], e["dives"], e["new"], e["stops"]), (0, list(DIVE2), [list(DIVE1), list(DIVE2)],
                                                                             True, 1))
        self.assertEqual(wd.water_saves, 1, "written at once")
        place = wd.saved_water["places"][0]
        self.assertEqual((place["at"], place["dives"], place["map"], place["to"]),
                         (list(DIVE2), [list(DIVE1), list(DIVE2)], 0, "0:-11628,-54,11"))
        self.assertIn("这段路线在水下", place["why"])

    def test_08_40_21_the_same_route_again_is_refused(self):
        wd, w = self.stopped()
        wd.advance(10.0)                                               # 08:40:11 -> 08:40:21
        ans = w.start("0:-11628,-54,11", walk_only=True)
        self.assertFalse(ans["ok"])
        self.assertTrue(ans["error"].startswith(
            "没有出发：这段路线 1 分钟前因为在水下停过（在 [-10995.1, 533.0, 19.3] 附近），第 1 段步行路线离它 0 码；"
            "主力现在离它 0 码，先离开这片水或者带 ignore_water；换路线（桥 / 别的路 / 飞行点）或带 ignore_water: true 重新出发"),
            ans["error"])
        self.assertTrue(ans["error"].endswith(
            '（水下记忆第 1 处；确定那里能走可以 POST /api/longmove/water/forget {"id": 1}）'), ans["error"])
        self.assertEqual((ans["water"][0]["id"], ans["water"][0]["where"]), (1, "第 1 段步行路线"))
        self.assertEqual(w.phase, "stopped", "nothing moves")
        ref = [e for e in wd.events if e["event"] == "water_refused"]
        self.assertEqual(len(ref), 1)
        self.assertEqual(w.state()["water"]["where"], "start")

    def test_08_41_13_from_38_yd_off_is_refused_too_and_45_yd_is_not(self):
        wd, w = self.stopped()
        wd.advance(60.0)
        wd.m["Owentank"].update(pos=list(MAIN_0841), swimming=True, breath=None)
        ans = w.start("0:-11628,-54,11", walk_only=True)
        self.assertFalse(ans["ok"])
        self.assertIn("在 [-10998.0, 533.3, 16.0] 附近），第 1 段步行路线离它 36 码；主力现在离它 36 码", ans["error"],
                      "the nearest dive point: dive 1, 36 yd from where the walk starts")
        far = (-10995.1, 533.0 + 45.0, 20.0)                           # a start 45 yd north, walking north
        wd.m["Owentank"].update(pos=list(far), swimming=False)
        north = (far[0], far[1] + 300.0, 20.0)
        wd.plans = lambda req: {"ok": True, "total_s": 60, "warnings": [], "to": dict(END_PLACE, pos=list(north)),
                                "segments": [walk_seg(1, far, north)]}
        self.assertTrue(w.start("0:-10995.1,878,20", walk_only=True)["ok"], "45 yd away, walking away")

    def test_ignore_water_goes_and_the_route_is_not_stopped_for_it(self):
        wd, w = self.stopped()
        wd.advance(10.0)
        wd.m["Owentank"].update(swimming=False, breath=None)
        ans = w.start("0:-11628,-54,11", walk_only=True, ignore_water=True)
        self.assertTrue(ans["ok"], ans)
        start = [e for e in wd.events if e["event"] == "start"][-1]
        self.assertTrue(start["ignore_water"])
        wd.run(w, 3)
        self.assertEqual(w.phase, "moving", w.why)
        self.assertTrue([e for e in wd.events if e["event"] == "path"][-1:], "its route planned and walked")

    def test_a_new_service_reads_the_file_and_refuses_too(self):
        wd, _w = self.stopped()
        wd2 = WaterWorld([walk_seg(1, DIVE2, END)], start=DIVE2)
        wd2.now = wd.now + 3600.0                                      # an hour later, a restarted service
        wd2.water_in = wd.saved_water
        w2 = walker(wd2)
        ans = w2.start("0:-11628,-54,11", walk_only=True)
        self.assertFalse(ans["ok"])
        self.assertIn("这段路线 60 分钟前因为在水下停过", ans["error"])

    def test_off_with_water_memory_yd_0(self):
        wd = WaterWorld([walk_seg(1, DIVE2, END)], start=DIVE2)
        wd.water_in = remembered(wd.now - 10.0, (0, [DIVE1, DIVE2]))
        self.assertFalse(walker(wd).start("0:-11628,-54,11", walk_only=True)["ok"])
        self.assertTrue(walker(wd, water_memory_yd=0.0).start("0:-11628,-54,11", walk_only=True)["ok"])
        self.assertEqual(config.DEFAULTS["water_memory_yd"], 40.0)

    def test_a_bad_file_starts_empty_with_a_line(self):
        wd = WaterWorld([walk_seg(1, DIVE2, END)], start=DIVE2)

        def bad():
            raise ValueError("water.json not JSON; copied to water.bad-x.json")
        wd.load_water = bad
        w = walker(wd)
        self.assertEqual(w.water.places, [])
        self.assertTrue([e for e in wd.events if e["event"] == "water_error" and "copied to" in e["error"]])
        self.assertTrue(w.start("0:-11628,-54,11", walk_only=True)["ok"])


# review-merge-s34-20261210: ShoreBack's scenes under the defaults (D' on) and, as merged in 8866109, D' off
DOFF = (("D' on", {}), ("D' off", START_OFF))


class ShoreBack(unittest.TestCase):
    """review-small4-20261210 medium 2 (Supervisor msg_ce1b1a40d89b, decision b), the reviewer's case: the healer and
    the mage surfaced and wait ashore for the main to leave the water (their guards' small-4 B wait, published as the
    shore_wait of their decision records: deps.shore_waits), the main swims on and gets farther than group_yd (30)
    from them. 930baf1: the main halted in the water and waited for them, they waited for it, 40 s later the move
    stopped "Owenheal 掉队 N 码". Now the main walks back beside the farthest of them (where he stands, dry ground)
    and the move stops with the Supervisor's text; the place goes into the water memory and a later start from there
    is refused. The bank from x RIVER_X east, the river west of it; the walk goes west into it. D' on (the defaults;
    review-merge-s34-20261210, Supervisor msg_f15b3db74045 (1)): at the walk's start the main is a few yards into the
    water (x -15) when the healer, ashore at x -4, is 11 yd off, farther than start_group_yd (8): _start_hold hands it
    to _shore_back before its own wait (8866109 ran these with D' off; with D' on the start's wait held the main there
    and 40 s later stopped "Owenheal 掉队 11 码", nothing remembered). Each test runs D' off too (subTest, START_OFF:
    group_yd, the main 31 yd off at x -35), small-4's scene as it was."""

    RIVER_X = -10.0
    END_W = (-300.0, 0.0, 0.0)

    def world(self, waits=True, ashore=True):
        wd = WaterWorld([walk_seg(1, (0.0, 0.0, 0.0), self.END_W)], start=(0.0, 0.0, 0.0))
        wd.plans = lambda req: {"ok": True, "total_s": 60, "warnings": [], "to": dict(END_PLACE, pos=list(self.END_W)),
                                "segments": [walk_seg(1, wd.m["Owentank"]["pos"], self.END_W)]}
        for n in ("Owenheal", "Owenfrost"):
            wd.m[n]["stuck"] = True                                   # their guards hold them ashore (small-4 B)

        def shore_waits():
            if not waits or not wd.m["Owentank"]["swimming"]:         # the guards publish it while the main swims
                return {}
            return {n: {"main": "Owentank", "since": wd.now - 5.0, "ashore": ashore, "at": list(wd.m[n]["pos"])}
                    for n in ("Owenheal", "Owenfrost")}
        wd.shore_waits = shore_waits
        return wd

    def water(self, wd):
        for m in wd.m.values():
            m["swimming"], m["breath"] = m["pos"][0] < self.RIVER_X, None

    def test_the_main_walks_back_beside_the_healer_and_the_move_stops(self):
        for tag, kw in DOFF:
            with self.subTest(tag):
                wd = self.world()
                w = walker(wd, **kw)
                self.assertTrue(w.start("0:-300,0,0", walk_only=True)["ok"])
                wd.run(w, 60, each=self.water)
                self.assertEqual(w.phase, "stopped", w.why)
                self.assertTrue(w.why.startswith("Owenheal、Owenfrost 在岸上等主力出水，这段是水路（这个队伍不游泳过河），主力回到 "
                                                 "Owenheal 旁边，交回执行者（记作水下记忆第 1 处；确定能游过去可以 POST "
                                                 '/api/longmove/water/forget {"id": 1}）'), w.why)
                back = [e for e in wd.events if e["event"] == "shore_back"]
                self.assertEqual((len(back), back[0]["to"], back[0]["who"], back[0]["at"]),
                                 (1, "Owenheal", ["Owenheal", "Owenfrost"], [-4.0, 0.0, 0.0]))
                if kw:
                    self.assertGreater(back[0]["yd"], 30.0, "D' off: beyond group_yd")
                else:
                    self.assertTrue(8.0 < back[0]["yd"] <= 30.0, f"D': beyond start_group_yd, within group_yd {back[0]}")
                self.assertFalse([e for e in wd.events if e["event"] == "wait" and e.get("key") == "group"],
                                 "no straggler wait")
                moves = [c[3] for c in wd.sent("move_to", "Owentank") if c[0] >= back[0]["t"]]
                self.assertTrue(moves and all([a["x"], a["y"], a["z"]] == [-4.0, 0.0, 0.0] for a in moves), moves)
                self.assertLessEqual(math.hypot(*(a - b for a, b in zip(wd.m["Owentank"]["pos"][:2], [-4.0, 0.0]))), 3.0)
                self.assertLess(wd.now - back[0]["t"], 15.0, "back within seconds, not after 40")
                learned = [e for e in wd.events if e["event"] == "water_learned"]
                self.assertEqual(len(learned), 1)
                entry, turn = learned[0]["dives"][0], learned[0]["dives"][-1]
                self.assertGreaterEqual(entry[0], self.RIVER_X, "where the main went into the water (its last dry point)")
                self.assertLess(turn[0], -30.0 if kw else self.RIVER_X, "where it turned back, in the river")
                self.assertEqual(w.state()["water"]["where"], "shore_back")
                ans = w.start("0:-300,0,0", walk_only=True)
                self.assertFalse(ans["ok"], "a later start from there is refused")
                self.assertIn("因为在水下停过", ans["error"])

    def test_930baf1_without_the_guards_word_the_straggler_wait_as_before(self):
        """Control: the same walk, the guards publish no wait (an older guard, or one not running): the main halts in
        the water and waits 40 s, then "掉队" (straggle_max_s): D' on the start's wait (key start, 11 yd), D' off
        group_yd's (key group, 31 yd)."""
        for tag, kw in DOFF:
            for k2 in ({"waits": False}, {"ashore": False}):          # also one still floating: not "ashore"
                with self.subTest(tag, **k2):
                    wd = self.world(**k2)
                    w = walker(wd, **kw)
                    self.assertTrue(w.start("0:-300,0,0", walk_only=True)["ok"])
                    wd.run(w, 70, each=self.water)
                    self.assertEqual(w.phase, "stopped", w.why)
                    self.assertIn("Owenheal 掉队", w.why)
                    self.assertFalse([e for e in wd.events if e["event"] in ("shore_back", "water_learned")])
                    key = "group" if kw else "start"
                    self.assertTrue([e for e in wd.events if e["event"] == "wait" and e.get("key") == key], key)

    def test_not_while_the_main_is_on_dry_ground(self):
        """A straggler while the main walks on land: the straggler wait (the guards would not say they wait then)."""
        for tag, kw in DOFF:
            with self.subTest(tag):
                wd = self.world()
                wd.shore_waits = lambda: {n: {"main": "Owentank", "ashore": True} for n in ("Owenheal", "Owenfrost")}
                w = walker(wd, **kw)
                self.assertTrue(w.start("0:-300,0,0", walk_only=True)["ok"])
                wd.run(w, 70)                                         # nobody swims
                self.assertIn("Owenheal 掉队", w.why)
                self.assertFalse([e for e in wd.events if e["event"] == "shore_back"])

    def test_the_main_cannot_get_back_it_stops_after_straggle_max_s(self):
        for tag, kw in DOFF:
            with self.subTest(tag):
                wd = self.world()
                w = walker(wd, **kw)
                self.assertTrue(w.start("0:-300,0,0", walk_only=True)["ok"])

                def each(wd):
                    self.water(wd)
                    if [e for e in wd.events if e["event"] == "shore_back"]:
                        wd.m["Owentank"]["stuck"] = True              # it does not get back
                wd.run(w, 70, each=each)
                self.assertEqual(w.phase, "stopped")
                self.assertRegex(w.why, r"^Owenheal、Owenfrost 在岸上等主力出水，这段是水路（这个队伍不游泳过河），主力往 Owenheal 那里"
                                        r"走了 4\d 秒还没到（离他 \d+ 码），交回执行者（记作水下记忆第 1 处；")
                resent = [c for c in wd.sent("move_to", "Owentank") if [c[3]["x"], c[3]["y"]] == [-4.0, 0.0]]
                self.assertGreaterEqual(len(resent), 8, "sent again every 5 s")
                self.assertEqual(len([e for e in wd.events if e["event"] == "water_learned"]), 1)

    def behind(self, who, kw):
        """review-small4-followup-20261210 medium 1, the reviewer's probe (probe_shore.py): `who` alone stands on the
        east bank at x 5 (just out of a surfacing) with its guard's shore_wait {"ashore": true} while the main swims
        west; a second after the main is farther than `away` from him he is let go (longmove's follow brings
        Owenlight / Owenblade; nobody brings the healer or the mage, their guards hold them ashore) -> (walker, world).
        `away`: D' on (kw {}) 8.5 yd, just past start_group_yd, where the start's wait holds the main (with small-4's
        30.5 the main, held by the start at x -15 20 yd off, never got there: "Owenlight 掉队 20 码", a stop for
        another reason; review-merge-s34-20261210); D' off (START_OFF) 30.5 yd, past group_yd, as small-4 had it."""
        away = 30.5 if kw else 8.5
        wd = WaterWorld([walk_seg(1, (0.0, 0.0, 0.0), self.END_W)], start=(0.0, 0.0, 0.0))
        wd.plans = lambda req: {"ok": True, "total_s": 60, "warnings": [], "to": dict(END_PLACE, pos=list(self.END_W)),
                                "segments": [walk_seg(1, wd.m["Owentank"]["pos"], self.END_W)]}
        wd.m[who]["pos"], wd.m[who]["stuck"] = [5.0, 0.0, 0.0], True
        wd.shore_waits = lambda: ({who: {"main": "Owentank", "since": wd.now - 5.0, "ashore": True,
                                         "at": list(wd.m[who]["pos"])}} if wd.m["Owentank"]["swimming"] else {})
        seen = {}

        def each(wd):
            self.water(wd)
            if abs(wd.m["Owentank"]["pos"][0] - wd.m[who]["pos"][0]) > away:
                seen.setdefault("t", wd.now)
            if "t" in seen and wd.now - seen["t"] >= 1 and who not in ("Owenheal", "Owenfrost"):
                wd.m[who]["stuck"] = False
        w = walker(wd, **kw)
        self.assertTrue(w.start("0:-300,0,0", walk_only=True)["ok"])
        wd.run(w, 120, each=each)
        return w, wd

    def test_a_wait_of_a_member_longmove_follows_itself_does_not_count(self):
        """b683005: stopped "Owenlight 在岸上等主力出水……" with a place in the water memory; now the straggler wait
        of 930baf1 (D' on: the start's, key start; D' off: group_yd's): his follow brings him and the move arrives."""
        for tag, kw in DOFF:
            for who in ("Owenlight", "Owenblade"):
                with self.subTest(tag, who=who):
                    w, wd = self.behind(who, kw)
                    self.assertEqual((w.phase, w.why), ("arrived", "到达目的地"))
                    ev = [e["event"] for e in wd.events]
                    self.assertEqual((ev.count("shore_back"), ev.count("water_learned")), (0, 0))
                    key = "group" if kw else "start"
                    self.assertTrue([e for e in wd.events if e["event"] == "wait" and e.get("key") == key],
                                    f"{who}: the straggler wait meanwhile ({key})")

    def test_the_healer_in_the_same_place_still_stops_it(self):
        for tag, kw in DOFF:
            for who in ("Owenheal", "Owenfrost"):
                with self.subTest(tag, who=who):
                    w, wd = self.behind(who, kw)
                    self.assertEqual(w.phase, "stopped")
                    self.assertTrue(w.why.startswith(f"{who} 在岸上等主力出水，这段是水路（这个队伍不游泳过河），主力回到 {who} 旁边，"),
                                    w.why)
                    back = [e for e in wd.events if e["event"] == "shore_back"]
                    self.assertEqual([(b["to"], b["who"]) for b in back], [(who, [who])])

    def test_only_follow_skip_members_among_the_others_named(self):
        """Owenheal (x -4) and Owenlight (x -6, nearer the main) both say they wait ashore: the main goes back to
        Owenheal, the stop names him only (b683005: "Owenheal、Owenlight 在岸上等主力出水……")."""
        for tag, kw in DOFF:
            with self.subTest(tag):
                wd = self.world()
                wd.m["Owenlight"]["pos"], wd.m["Owenlight"]["stuck"] = [-6.0, 1.0, 0.0], True
                inner = wd.shore_waits
                wd.shore_waits = lambda: {n: x for n, x in dict(inner(), **(
                    {"Owenlight": {"main": "Owentank", "ashore": True}} if wd.m["Owentank"]["swimming"] else {})).items()
                    if n != "Owenfrost"}
                w = walker(wd, **kw)
                self.assertTrue(w.start("0:-300,0,0", walk_only=True)["ok"])
                wd.run(w, 60, each=self.water)
                back = [e for e in wd.events if e["event"] == "shore_back"]
                self.assertEqual([(b["to"], b["who"]) for b in back], [("Owenheal", ["Owenheal"])])
                self.assertTrue(w.why.startswith("Owenheal 在岸上等主力出水"), w.why)


class ShoreBackAtTheStart(unittest.TestCase):
    """review-merge-s34-20261210 (Supervisor msg_f15b3db74045 (1)): in the start of a walk segment (D': the first
    start_yd 60 / start_s 20 s) the healer or the mage waiting ashore for a swimming main farther than start_group_yd
    (8) and within group_yd (30) is handed to _shore_back by _start_hold before its wait (_walk's steps and _plan_walk's
    first step): the main walks back beside him within seconds and the move stops, the place remembered. 8866109: the
    start's wait held the main in the water, 40 s later "Owenheal 掉队 11 码", nothing remembered (small-4 medium 2's
    case again, the merge with small-2). Never for a main aboard (the hard rule: a deck is no dry land)."""

    RIVER_X, END_W = ShoreBack.RIVER_X, ShoreBack.END_W

    def water(self, wd):
        ShoreBack.water(self, wd)

    def test_11_yd_off_at_the_start_the_main_goes_back_within_seconds(self):
        """The implementer's numbers: the main at x -15 in the water, the healer ashore at x -4 (11 yd), the mage at
        x -6 (9 yd)."""
        wd = ShoreBack.world(self)
        w = walker(wd)                                                # the defaults: D' on
        self.assertTrue(w.start("0:-300,0,0", walk_only=True)["ok"])
        t0 = wd.now
        wd.run(w, 60, each=self.water)
        back = [e for e in wd.events if e["event"] == "shore_back"]
        self.assertEqual([(b["to"], b["who"], b["yd"], b["main_at"]) for b in back],
                         [("Owenheal", ["Owenheal", "Owenfrost"], 11.0, [-15.0, 0.0, 0.0])])
        self.assertFalse([e for e in wd.events if e["event"] == "start_end"], "in the start")
        starts = [e for e in wd.events if e["event"] == "wait" and e.get("key") == "start"]
        self.assertTrue(all(e["t"] >= back[0]["t"] - 1.0 for e in starts),
                        "the start waited a tick at most (the main's status said swimming a tick later)")
        self.assertLessEqual(back[0]["t"] - t0, 5.0)
        self.assertEqual(w.phase, "stopped")
        self.assertLessEqual(wd.now - t0, 8.0, "stopped within seconds (8866109: 43 s, 掉队)")
        self.assertTrue(w.why.startswith("Owenheal、Owenfrost 在岸上等主力出水，这段是水路（这个队伍不游泳过河），主力回到 Owenheal "
                                         "旁边，交回执行者（记作水下记忆第 1 处；"), w.why)
        moves = [[c[3]["x"], c[3]["y"], c[3]["z"]] for c in wd.sent("move_to", "Owentank") if c[0] >= back[0]["t"]]
        self.assertEqual(set(map(tuple, moves)), {(-4.0, 0.0, 0.0)})
        learned = [e for e in wd.events if e["event"] == "water_learned"]
        self.assertEqual([x["dives"][-1] for x in learned], [[-15.0, 0.0, 0.0]], "where it turned back")

    def test_control_after_the_start_8_to_30_yd_is_no_wait_and_beyond_30_shore_back(self):
        """Control, small-4 as it was: the walk sets off 70 yd east of the bank, the start is over (start_end) before
        the water. The healer and the mage walk along (their guards' follow) and step onto the bank (x -6 / -8) when
        they reach it, where their guards hold them (small-4 B); the main swims on: 8-30 yd off nobody waits for them,
        beyond group_yd (30) _shore_back."""
        x0, bank = 70.0, {"Owenheal": [-6.0, 0.0, 0.0], "Owenfrost": [-8.0, 0.0, 0.0]}
        wd = WaterWorld([walk_seg(1, (x0, 0.0, 0.0), self.END_W)], start=(x0, 0.0, 0.0))
        wd.plans = lambda req: {"ok": True, "total_s": 60, "warnings": [], "to": dict(END_PLACE, pos=list(self.END_W)),
                                "segments": [walk_seg(1, wd.m["Owentank"]["pos"], self.END_W)]}
        wd.shore_waits = lambda: ({n: {"main": "Owentank", "since": wd.now - 5.0, "ashore": True, "at": list(p)}
                                   for n, p in bank.items() if wd.m[n]["stuck"]} if wd.m["Owentank"]["swimming"] else {})

        def each(wd):
            self.water(wd)
            if wd.m["Owentank"]["swimming"] and all(m["stuck"] for n, m in wd.m.items() if n in bank):
                seen.append(math.dist(wd.m["Owentank"]["pos"], bank["Owenheal"]))
            for n, p in bank.items():
                m = wd.m[n]
                if not m["stuck"] and math.dist(m["pos"], p) < 0.5:
                    m["stuck"] = True                                 # on the bank: held there
                elif not m["stuck"] and m["pos"][0] <= p[0] + 8.0:
                    m["goal"], m["follow"] = list(p), None            # its guard's step onto the bank
        seen = []
        w = walker(wd)
        self.assertTrue(w.start("0:-300,0,0", walk_only=True)["ok"])
        wd.run(w, 60, each=each)
        ev = wd.events
        end = [e for e in ev if e["event"] == "start_end"]
        back = [e for e in ev if e["event"] == "shore_back"]
        self.assertEqual(len(end), 1)
        self.assertLess(-10.0, x0 - end[0]["walked_yd"], "the start over before the water")
        self.assertEqual([(b["to"], b["who"]) for b in back], [("Owenheal", ["Owenheal", "Owenfrost"])])
        self.assertGreater(back[0]["yd"], 30.0)
        self.assertTrue([d for d in seen if 8.0 < d <= 30.0], f"the main swam 8-30 yd from them held ashore {seen}")
        self.assertFalse([e for e in ev if e["event"] in ("wait", "halt") and end[0]["t"] < e["t"] < back[0]["t"]],
                         "no wait, no halt for them 8-30 yd off")
        self.assertTrue(w.why.startswith("Owenheal、Owenfrost 在岸上等主力出水，这段是水路（这个队伍不游泳过河），主力回到 Owenheal "
                                         "旁边"), w.why)

    def test_plan_walks_first_step_the_move_begins_in_the_water(self):
        """_plan_walk's first step: the move begins with the main swimming at x -15 (a start after a stop in the
        water), Owenlight / Owenblade beside it, the healer and the mage ashore at x -4 / -6 (11 / 9 yd): the first
        tick plans the walk and hands it to _shore_back, no step goes. The place: where it set off (where it turned
        back) and the last dry point the main stood on before the stop (on its way back)."""
        wd = ShoreBack.world(self)
        for n, x in (("Owentank", -15.0), ("Owenlight", -17.0), ("Owenblade", -19.0)):
            wd.m[n]["pos"] = [x, 0.0, 0.0]
        self.water(wd)
        w = walker(wd)
        self.assertTrue(w.start("0:-300,0,0", walk_only=True)["ok"])
        t0 = wd.now
        w.tick()
        ev = wd.events
        self.assertEqual([(e["to"], e["yd"], e["main_at"], e["t"]) for e in ev if e["event"] == "shore_back"],
                         [("Owenheal", 11.0, [-15.0, 0.0, 0.0], t0)])
        self.assertTrue([e for e in ev if e["event"] == "path"], "the first tick planned the walk (_plan_walk)")
        self.assertFalse([e for e in ev if e["event"] == "step"], "no first step")
        self.assertEqual([c[3] for c in wd.sent("move_to", "Owentank")], [{"x": -4.0, "y": 0.0, "z": 0.0}])
        self.assertEqual(w.wait[0], "shore_back")
        for _ in range(20):
            if w.phase != "moving":
                break
            self.water(wd)
            wd.advance()
            w.tick()
        self.assertEqual(w.phase, "stopped")
        self.assertTrue(w.why.startswith("Owenheal、Owenfrost 在岸上等主力出水，这段是水路（这个队伍不游泳过河），主力回到 Owenheal "
                                         "旁边"), w.why)
        learned = [e for e in wd.events if e["event"] == "water_learned"]
        self.assertEqual([x["dives"][-1] for x in learned], [[-15.0, 0.0, 0.0]])
        ans = w.start("0:-300,0,0", walk_only=True)
        self.assertFalse(ans["ok"], "a start from the bank again is refused (ignore_water / forget)")
        self.assertIn("因为在水下停过", ans["error"])

    def test_no_handover_for_a_main_aboard(self):
        """The hard rule (Supervisor msg_314d55adc34e / msg_3cd1b82ea22a): a main aboard a transport (its flag; one
        swimming aboard is under a deck) is not handed over, the start's wait as before. A walk pauses while someone is
        flagged aboard (_pause_reason "transport"), so _start_hold itself, in the start (D' on). Control: the flag off a
        second later: handed over, the start's wait (its timer) cleared."""
        wd = ShoreBack.world(self)
        w = walker(wd)
        self.assertTrue(w.start("0:-300,0,0", walk_only=True)["ok"])
        wd.run(w, 1)                                                  # the segment's first tick: its start point
        wd.m["Owentank"]["swimming"] = True                           # the guards publish their wait (ShoreBack.world)
        w.last_mp = [-15.0, 0.0, 0.0]

        def mem(transport):
            out = {n: dict(m, pos=list(m["pos"])) for n, m in wd.m.items()}
            out["Owentank"].update(pos=[-15.0, 0.0, 0.0], swimming=True, transport=transport)
            out["Owenlight"]["pos"], out["Owenblade"]["pos"] = [-13.0, 0.0, 0.0], [-17.0, 0.0, 0.0]
            return out
        self.assertTrue(w._start_hold(mem(True), wd.now))
        self.assertEqual(w.wait[0], "start")
        self.assertIn("Owenheal", w.wait[1])
        self.assertEqual(w.w["start_wait"], wd.now)
        self.assertIsNone(w.w.get("shore_back"))
        self.assertFalse([e for e in wd.events if e["event"] == "shore_back"])
        self.assertFalse(wd.sent("move_to", "Owentank", since=wd.now))
        self.assertTrue(w._start_hold(mem(False), wd.now + 1.0))
        self.assertEqual(w.wait[0], "shore_back")
        self.assertIsNone(w.w["start_wait"], "the start's timer cleared: _shore_back counts its own")
        self.assertEqual([(e["to"], e["yd"]) for e in wd.events if e["event"] == "shore_back"], [("Owenheal", 11.0)])

    def test_the_handover_tick_sends_no_lift(self):
        """The tick the main starts to swim W6a sends the step it walks again at the floor (lift), also while the
        start waits (review-small2-20261210 item 3, test_start.TheLiftAtTheStart, whose scene this is with Owenfrost
        10 yd behind). When the start hands the main to _shore_back in that tick, its move_to back to him is the
        main's only order: no lift. Control: without his guard's word the start waits and the lift goes."""
        end = (400.0, 0.0, 0.0)
        for guard in (True, False):
            with self.subTest(guard=guard):
                wd = WaterWorld([walk_seg(1, (0.0, 0.0, 0.0), end)])
                wd.plans = lambda req: {"ok": True, "total_s": 60, "warnings": [], "to": dict(END_PLACE, pos=list(end)),
                                        "segments": [walk_seg(1, wd.m["Owentank"]["pos"], end)]}
                wd.shore_waits = (lambda: {"Owenfrost": {"main": "Owentank", "ashore": True}}) if guard else dict
                w = walker(wd)
                self.assertTrue(w.start("0:400,0,0", walk_only=True)["ok"])
                wd.run(w, 3)
                main = wd.m["Owentank"]["pos"]
                for n, m in wd.m.items():
                    m["swimming"] = n != "Owenfrost"          # in water now; Owenheal breathes 3 yd above the path
                wd.m["Owenheal"]["pos"][2] = 3.0
                frost = [main[0] - 10.0, main[1], main[2]]
                wd.m["Owenfrost"]["pos"], wd.m["Owenfrost"]["stuck"] = list(frost), True
                wd.advance()
                n0 = len(wd.calls)
                w.tick()
                mine = [[c[3]["x"], c[3]["y"], c[3]["z"]] for c in wd.calls[n0:] if c[1] == "Owentank"]
                lift = [e for e in wd.events if e["event"] == "step" and e.get("lift")]
                if guard:
                    self.assertEqual(w.wait[0], "shore_back")
                    self.assertEqual(mine, [[round(v, 2) for v in frost]], "the walk back only")
                    self.assertFalse(lift)
                else:
                    self.assertEqual(w.wait[0], "start")
                    self.assertEqual((len(lift), len(mine)), (1, 1), "the lift (test_start)")


# 2026-12-10 17:36 Menethil (Supervisor msg_d6a82e1f14ae; decide/tests/test_breath.py Menethil20261210 has the positions,
# review-small3-followup4-20261210 Details): logs/longmove.jsonl 17:36:22.59 ride_stage leave (the ship at
# [-3905.2, -585.8, 0.0]); the first read off the ship had Owentank in the water under the pier at MN_FELL, the other
# four on the pier (MN_PIER); 17:36:27.52 W5 dive n=1 with air [-3915.6, -576.9, 3.1] (MN_DECK, 17.7 yd off: where he
# had breathed aboard, 2.5 yd below the pier's top), its halt went there and reached only the surface.
MN_DECK = (-3915.6, -576.9, 3.1)
MN_FELL = (-3925.33, -576.89, -11.73)
MN_PIER = (-3897.6, -597.33, 5.56)
MN_ROAD = (-3804.0, -782.0, 9.0)                   # Owenblade's trail at 17:37:02, the way the walk went


class DeckIsNoPoint(unittest.TestCase):
    """The hard rule after small-3 and small-4 (Supervisor msg_314d55adc34e / msg_3cd1b82ea22a): a ship's deck, docked
    or sailing, never counts as dry land and no dry / air point is recorded while aboard. longmove's W5 main_air and
    W6a main_dry (_air_track) take no reading while the main's transport flag is on (review-small4-followup2-20261210
    merge item 4, review-small3-followup4-20261210 item 3): after the landing the first dive has no deck point to go
    back to (it halts where it is: the last point with air before the ship lies elsewhere, on 12-10 on map 1)."""

    def landing(self, aboard=True, ticks_aboard=5):
        """The five on the docked ship at Menethil (the tank at MN_DECK, breathing, swimming false; the walk pauses
        while they are flagged aboard), then off: the tank in the water at MN_FELL, short of air, the four on the
        pier. aboard False: the same places with the flag off (control: then MN_DECK is a point with air)."""
        wd = WaterWorld([walk_seg(3, MN_DECK, MN_ROAD)], start=MN_DECK)
        wd.plans = lambda req: {"ok": True, "total_s": 60, "warnings": [], "to": dict(END_PLACE, pos=list(MN_ROAD)),
                                "segments": [walk_seg(3, wd.m["Owentank"]["pos"], MN_ROAD)]}
        for n, m in wd.m.items():
            m["stuck"] = True
            m["pos"] = list(MN_DECK) if n == "Owentank" else list(MN_PIER)
            m["transport"] = aboard

        w = walker(wd, **START_OFF)
        self.assertTrue(w.start("0:-3804,-782,9", walk_only=True)["ok"])
        k = [0]

        def each(wd):
            k[0] += 1
            if k[0] >= ticks_aboard:                                  # leave_transport: off the ship
                for n, m in wd.m.items():
                    m["transport"] = False
                short_of_air(wd, MN_FELL, left=59.7)
        wd.run(w, ticks_aboard + 6, each=each)
        return w, wd

    def test_the_first_dive_after_the_landing_does_not_go_back_to_the_deck(self):
        w, wd = self.landing()
        dive = [e for e in wd.events if e["event"] == "dive"]
        self.assertEqual((len(dive), dive[0]["n"], dive[0]["air"]), (1, 1, None), dive)
        self.assertIsNone(w.main_air, "nothing read aboard")
        self.assertIsNone(w.main_dry, "nor a dry point (W6a's entry floor, _shore_stop's first water point)")
        self.assertFalse([c for c in wd.sent("move_to", "Owentank") if [c[3]["x"], c[3]["y"]] == [-3915.6, -576.9]],
                         "no halt to the deck (live: move_to MN_DECK)")
        self.assertTrue([e for e in wd.events if e["event"] == "pause" and e.get("key") == "transport"],
                        "the walk paused while they were aboard: _air_track ran on those ticks")

    def test_control_the_same_place_off_the_flag_is_a_point_with_air(self):
        """The deck's place with the flag off: the last point with air (live 17:36:27.52, f297c2b before W6a's floor:
        the halt went there, 17.7 yd) and the last dry point, whose height less surface_margin_yd W6a takes as the
        floor over the main (its halt to [x, y, 2.1] at MN_FELL: the deck's z, 3.1, less 1)."""
        w, wd = self.landing(aboard=False)
        dive = [e for e in wd.events if e["event"] == "dive"]
        self.assertEqual((w.main_air["pos"], w.main_dry["pos"]), (list(MN_DECK), list(MN_DECK)))
        self.assertEqual(round(math.dist(MN_FELL, MN_DECK), 1), 17.7)
        self.assertEqual((dive[0]["n"], dive[0]["air"], dive[0].get("floor")), (1, [-3925.3, -576.9, 2.1], True))

    def test_air_track_reads_each_flag_of_the_reading_and_of_the_position(self):
        """_air_track itself: a reading with the transport flag on records nothing; one off, whose position (the newest
        at or before the status read) came from a view with the flag on, records nothing either; the next one does."""
        wd = WaterWorld([walk_seg(1, (0.0, 0.0, 0.0), (300.0, 0.0, 0.0))])
        w = walker(wd, **START_OFF)
        self.assertTrue(w.start("0:-11628,-54,11", walk_only=True)["ok"], w.why)
        self.assertEqual((w.main, w.main_air, w.main_dry), ("Owentank", None, None))
        w.view_now, w.view_age_s = {"ts": 100.0}, 0.0

        def read(ts, pos, transport, age=0.5):
            w.view_now = {"ts": ts}
            mm = {"pos": list(pos), "map": 0, "swimming": False, "breath": None, "status_age_s": age,
                  "transport": transport}
            w._air_track({"Owentank": mm}, list(pos), ts)
        read(100.0, (1.0, 0.0, 3.0), True)
        read(101.0, (2.0, 0.0, 3.0), True)
        self.assertEqual((w.main_air, w.main_dry), (None, None))
        read(102.0, (3.0, 0.0, 0.0), False)          # off now; the position at the read (101.5) was the deck's
        self.assertEqual((w.main_air, w.main_dry), (None, None))
        read(103.0, (4.0, 0.0, 0.0), False)          # the position at 102.5: off the ship
        self.assertEqual((w.main_air["pos"], w.main_dry["pos"]), ([3.0, 0.0, 0.0], [3.0, 0.0, 0.0]))
        read(104.0, (5.0, 0.0, 0.0), True)           # aboard again: kept as it was
        read(105.0, (6.0, 0.0, 0.0), True)
        self.assertEqual((w.main_air["pos"], w.main_dry["pos"]), ([3.0, 0.0, 0.0], [3.0, 0.0, 0.0]),
                         "a reading aboard records nothing, also with a position from before it boarded")


class ShoreBackAboard(unittest.TestCase):
    """_shore_back with the main aboard (its transport flag; review-small4-followup2-20261210 merge item 4): it does not
    start for a main swimming aboard (under a deck), and the main is not "there" while aboard. A walk pauses while a
    member is flagged aboard (_pause_reason "transport"), so _shore_back never runs then: the function itself."""

    RIVER_X, END_W = ShoreBack.RIVER_X, ShoreBack.END_W

    def started(self):
        wd = ShoreBack.world(self)
        w = walker(wd, **START_OFF)
        self.assertTrue(w.start("0:-300,0,0", walk_only=True)["ok"])
        wd.m["Owentank"]["swimming"] = True                           # the guards publish their wait (ShoreBack.world)
        return w, wd

    def test_no_shore_back_for_a_main_aboard(self):
        far = [("Owenheal", 36.0, [-4.0, 0.0, 0.0])]
        w, wd = self.started()
        mm = {"swimming": True, "transport": True, "map": 0}
        self.assertFalse(w._shore_back(mm, [-40.0, 0.0, 0.0], wd.now, far))
        self.assertFalse([e for e in wd.events if e["event"] == "shore_back"])
        w, wd = self.started()
        mm = {"swimming": True, "transport": False, "map": 0}
        self.assertTrue(w._shore_back(mm, [-40.0, 0.0, 0.0], wd.now, far), "control: off the flag")
        self.assertEqual([e["to"] for e in wd.events if e["event"] == "shore_back"], ["Owenheal"])

    def test_aboard_is_not_there(self):
        far = [("Owenheal", 36.0, [-4.0, 0.0, 0.0])]
        w, wd = self.started()
        self.assertTrue(w._shore_back({"swimming": True, "transport": False, "map": 0}, [-40.0, 0.0, 0.0], wd.now, far))
        beside = [-4.5, 0.5, 0.0]                                    # within SHORE_BACK_THERE_YD of his point
        self.assertTrue(w._shore_back({"swimming": False, "transport": True, "map": 0}, beside, wd.now + 5.0, far))
        self.assertEqual(w.phase, "moving", "aboard beside him: not there")
        self.assertFalse([e for e in wd.events if e["event"] == "shore_back_end"])
        self.assertTrue(w._shore_back({"swimming": False, "transport": False, "map": 0}, beside, wd.now + 6.0, far))
        self.assertEqual(w.phase, "stopped")
        self.assertTrue(w.why.startswith("Owenheal、Owenfrost 在岸上等主力出水，这段是水路（这个队伍不游泳过河），主力回到 Owenheal 旁边"),
                        w.why)

class LiveShoreWaits(unittest.TestCase):
    """live.Live.shore_waits reads the guards' decision records (a temporary folder, never data/decisions)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.live = SimpleNamespace(decisions_dir=self.dir, members={"Owenheal": 1, "Owenfrost": 2, "Owenlight": 3,
                                                                     "Owenblade": 4, "Owentank": 5},
                                    clock=lambda: 2000.0)

    def put(self, name, **rec):
        (self.dir / f"{name}.json").write_text(json.dumps(dict({"state": "alive", "dry_run": False, "ts": 1999.0},
                                                                **rec)), encoding="utf-8")

    def test_fresh_live_records_with_a_wait_only(self):
        sw = {"main": "Owentank", "since": 1950.0, "ashore": True, "at": [1.0, 2.0, 3.0]}
        self.put("Owenheal", shore_wait=sw)
        self.put("Owenfrost", shore_wait=dict(sw, ashore=False))
        self.put("Owenlight", shore_wait=sw, ts=1994.9)                # 5.1 s old
        self.put("Owenblade", shore_wait=sw, dry_run=True)
        self.put("Owentank")                                           # no wait
        got = live_mod.Live.shore_waits(self.live)
        self.assertEqual(got, {"Owenheal": sw, "Owenfrost": dict(sw, ashore=False)})
        self.put("Owenheal", shore_wait=sw, state="dead")
        (self.dir / "Owenfrost.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(live_mod.Live.shore_waits(self.live), {})
        self.assertEqual(live_mod.SHORE_WAIT_FRESH_S, 5.0)

    def test_the_record_a_guard_writes(self):
        """End to end with the record decide/runner.py writes while the healer waits ashore for a swimming main (the
        decide tests' scene, decide/tests/test_breath.py MainWaitLine)."""
        from decide.tests import test_breath as tb
        t = tb.MainWaitLine("test_one_line_after_60_s_then_one_every_60_s")
        p, _n0, _d = t.surfaced(main=(-2.0, 0.0, 0.0))
        t.waits(p, 2)
        self.live.decisions_dir, self.live.clock = p.tmp / "out", (lambda: p.now[0])
        got = live_mod.Live.shore_waits(self.live)
        self.assertEqual((list(got), got["Owenheal"]["ashore"], got["Owenheal"]["main"]), (["Owenheal"], True, "Owentank"))


class Gaps(unittest.TestCase):
    """review-small4-20261210 low 8: the reviewer's surviving mutants m6 (the file's next_id ignored: an id used again
    after a restart), m7 (a new move keeps the last one's water_hit), m8 (the start check also counts a flight)."""

    def test_a_forgotten_highest_id_is_not_used_again_after_a_restart(self):
        wd = WaterWorld([walk_seg(1, DIVE2, END)], start=DIVE2)
        wd.water_in = remembered(wd.now - 10.0, (0, [DIVE1, DIVE2]), (0, [(-10900.0, 533.0, 19.0)]))
        w = walker(wd)
        self.assertEqual([p["id"] for p in w.water_forget(place_id=2)["forgot"]], [2])
        self.assertEqual((wd.saved_water["next_id"], [p["id"] for p in wd.saved_water["places"]]), (3, [1]))
        wd2 = WaterWorld([walk_seg(1, DIVE2, END)], start=DIVE2)
        wd2.water_in = json.loads(json.dumps(wd.saved_water))            # the service restarted
        w2 = walker(wd2)
        w2._water_learn(0, [(-10700.0, 533.0, 19.0)], WHY)                # a new place
        self.assertEqual([p["id"] for p in w2.water.places], [1, 3], "id 2 (forgotten) is not used again")
        self.assertEqual(wd2.saved_water["next_id"], 4)

    def test_a_refused_start_then_one_that_goes_leaves_no_water_in_the_state(self):
        wd = WaterWorld([walk_seg(1, DIVE2, END)], start=DIVE2)
        wd.water_in = remembered(wd.now - 10.0, (0, [DIVE1, DIVE2]))
        w = walker(wd)
        self.assertFalse(w.start("0:-11628,-54,11", walk_only=True)["ok"])
        self.assertEqual(w.state()["water"]["where"], "start")
        self.assertTrue(w.start("0:-11628,-54,11", walk_only=True, ignore_water=True)["ok"])
        self.assertNotIn("water", w.state(), "the refused start's hits are not this move's")

    def test_a_flight_over_a_place_starts(self):
        """Only the walks are checked: a flight whose straight line passes over a remembered place is no route under
        water (the walks to and from it are far from it)."""
        place = (100.0, 500.0, 0.0)
        wd = WaterWorld([], start=(0.0, 0.0, 0.0))
        wd.water_in = remembered(wd.now - 10.0, (0, [place]))
        end = {"key": "E", "kind": "end", "name": "far", "map": 0, "pos": [200.0, 1000.0, 0.0]}
        plan = {"ok": True, "total_s": 120, "warnings": [], "to": end, "segments": [
            {"n": 1, "kind": "walk", "from": {"name": "Owentank", "pos": [0.0, 0.0, 0.0], "map": 0},
             "to": {"name": "FP", "pos": [100.0, 0.0, 0.0], "map": 0}, "yd": 100, "seconds": 14,
             "check": {"state": "verified"}},
            {"n": 2, "kind": "fly", "from": {"name": "FP", "pos": [100.0, 0.0, 0.0], "map": 0},
             "to": {"name": "FP2", "pos": [100.0, 1000.0, 0.0], "map": 0}, "yd": 1000, "seconds": 60, "info": {"node": 9}},
            {"n": 3, "kind": "walk", "from": {"name": "FP2", "pos": [100.0, 1000.0, 0.0], "map": 0}, "to": dict(end),
             "yd": 100, "seconds": 14, "check": {"state": "verified"}}]}
        w = walker(wd)
        ans = w.start("0:200,1000,0", plan=plan)
        self.assertTrue(ans["ok"], ans)
        self.assertFalse([e for e in wd.events if e["event"] == "water_refused"])


class Route(unittest.TestCase):
    """A start whose straight lines pass farther than water_route_yd (15) from a place, but whose path_plan route passes
    within it: the walk stops at its first plan (as the danger memory's _danger_path does)."""

    def world(self):
        wd = WaterWorld([walk_seg(1, (100.0, 0.0, 0.0), (100.0, 200.0, 0.0))], start=(100.0, 0.0, 0.0))
        wd.plans = lambda req: {"ok": True, "total_s": 60, "warnings": [],
                                "segments": [walk_seg(1, (100.0, 0.0, 0.0), (100.0, 200.0, 0.0))]}
        wd.water_in = remembered(wd.now - 120.0, (0, [(0.0, 0.0, 0.0)]))
        wd.path_plan = lambda member, target: {"status": "complete", "checkpoints": [[10.0, 0.0, 0.0], list(target)],
                                               "actual_end": dict(zip("xyz", target))}
        return wd

    def test_the_route_passing_it_stops(self):
        wd = self.world()
        w = walker(wd)
        self.assertTrue(w.start("0:100,200,0")["ok"], "the straight line is 100 yd off")
        wd.run(w, 3)
        self.assertEqual(w.phase, "stopped")
        self.assertTrue(w.why.startswith("停下：规划的这段路线 2 分钟前因为在水下停过（在 [0.0, 0.0, 0.0] 附近），路线离它 10 码"),
                        w.why)
        self.assertTrue(w.why.endswith('（水下记忆第 1 处；确定那里能走可以 POST /api/longmove/water/forget {"id": 1}）'),
                        w.why)
        self.assertEqual(w.state()["water"]["where"], "path")

    def test_with_ignore_water_it_walks_that_route(self):
        wd = self.world()
        w = walker(wd)
        self.assertTrue(w.start("0:100,200,0", ignore_water=True)["ok"])
        wd.run(w, 3)
        self.assertEqual(w.phase, "moving", w.why)

    def test_a_route_farther_than_15_yd_walks(self):
        """review-small4-20261210 low 5 (Supervisor msg_ce1b1a40d89b): path_plan's route counts within water_route_yd
        (15); 930baf1 stopped this 20 yd route at its 40 yd. With water_memory_yd 0 (off) not even at 10 yd."""
        for x, over in ((16.0, {}), (20.0, {}), (10.0, {"water_memory_yd": 0.0})):
            wd = self.world()
            wd.path_plan = lambda member, target, x=x: {"status": "complete", "checkpoints": [[x, 0.0, 0.0], list(target)],
                                                        "actual_end": dict(zip("xyz", target))}
            w = walker(wd, **over)
            self.assertTrue(w.start("0:100,200,0")["ok"])
            wd.run(w, 3)
            self.assertEqual(w.phase, "moving", (x, over, w.why))
        self.assertEqual(config.DEFAULTS["water_route_yd"], 15.0)


class Radius(unittest.TestCase):
    """review-small4-20261210 low 5 (Supervisor msg_ce1b1a40d89b): water_memory_yd (40) counts where the main sets off,
    the plan's straight lines otherwise and path_plan's routes water_route_yd (15). The reviewer's examples, on the
    place the 08:40:11 and 08:40:52 stops made (three dive points, DIVE3 the 08:40:52 one): a bridge across the river
    26 yd from the nearest dive point and a road along it 35 yd off are no longer refused or stopped (930baf1 did both),
    the two restarts are still refused: 08:40:21 from the stop (0 yd), 08:41:13 from 32.7 yd. The river's way down: u
    (from the dive points toward MAIN_0841), across it: v; DIVE3 lies farthest down, DIVE1 1.96 yd and DIVE2 0.42 yd
    across from it on either side."""

    DIVE3 = (-10998.8, 529.4, 19.3)

    def setUp(self):
        dx, dy = MAIN_0841[0] - DIVE2[0], MAIN_0841[1] - DIVE2[1]
        n = (dx * dx + dy * dy) ** 0.5
        self.u, self.v = (dx / n, dy / n), (-dy / n, dx / n)

    def at(self, down, across, z=20.0):
        """DIVE3 + down along the river + across it."""
        p, u, v = self.DIVE3, self.u, self.v
        return (round(p[0] + down * u[0] + across * v[0], 2), round(p[1] + down * u[1] + across * v[1], 2), z)

    def nearest(self, line):
        return min(water.line_d2(d, list(line)) for d in (DIVE1, DIVE2, self.DIVE3))

    def start_on(self, a, b, path=None, **over):
        """The main at a, a walk_only plan a -> b, path_plan's route straight along it (or `path`) -> (world, walker,
        the start's answer)."""
        wd = WaterWorld([walk_seg(1, a, b)], start=a)
        wd.water_in = remembered(wd.now - 60.0, (0, [DIVE1, DIVE2, self.DIVE3]))
        wd.m["Owentank"].update(pos=list(a), swimming=False, breath=None)
        wd.plans = lambda req: {"ok": True, "total_s": 60, "warnings": [], "to": dict(END_PLACE, pos=list(b)),
                                "segments": [walk_seg(1, a, b)]}
        pts = path or [list(a), [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 20.0], list(b)]
        wd.path_plan = lambda member, target: {"status": "complete", "checkpoints": [list(q) for q in pts],
                                               "actual_end": dict(zip("xyz", target))}
        w = walker(wd, **over)
        return wd, w, w.start(f"0:{b[0]},{b[1]},{b[2]}", walk_only=True)

    def test_the_bridge_26_yd_off_is_walked(self):
        a, b = self.at(26, -45), self.at(26, 45)                      # across the river 26 yd down from DIVE3
        self.assertEqual(round(self.nearest([a, b])), 26)
        self.assertGreater(self.nearest([a]), 40.0, "it sets off more than 40 yd away")
        wd, w, ans = self.start_on(a, b)
        self.assertTrue(ans["ok"], ans)
        wd.run(w, 4)
        self.assertEqual(w.phase, "moving", w.why)
        self.assertFalse([e for e in wd.events if e["event"] in ("water_refused",)])
        self.assertFalse(self.start_on(a, b, water_route_yd=40.0)[2]["ok"], "930baf1's 40 yd for its lines: refused")

    def test_the_road_along_the_river_35_yd_off_is_walked(self):
        a, b = self.at(-80, 35), self.at(80, 35)
        self.assertEqual(round(self.nearest([a, b])), 35)
        wd, w, ans = self.start_on(a, b)
        self.assertTrue(ans["ok"], ans)
        wd.run(w, 4)
        self.assertEqual(w.phase, "moving", w.why)
        self.assertFalse(self.start_on(a, b, water_route_yd=40.0)[2]["ok"], "930baf1: refused")

    def test_the_two_restarts_are_still_refused(self):
        for at, yd in ((DIVE2, 0), (MAIN_0841, 33)):
            _wd, _w, ans = self.start_on(at, END)
            self.assertFalse(ans["ok"], at)
            self.assertIn(f"第 1 段步行路线离它 {yd} 码；主力现在离它 {yd} 码", ans["error"], at)
        self.assertIn("在 [-10998.8, 529.4, 19.3] 附近", ans["error"], "08:41:13: 32.7 yd from the 08:40:52 dive")

    def test_where_it_sets_off_counts_40_its_lines_15(self):
        """The main 39 yd down from the dive points walking on down: refused; 41 yd: goes. A walk from 60 yd off whose
        straight line passes 14 yd from the nearest dive point: refused; 16 yd: goes."""
        for down, ok in ((39.0, False), (41.0, True)):
            a, b = self.at(down, 0), self.at(down + 200, 0)
            self.assertAlmostEqual(self.nearest([a]), down, delta=0.05)
            self.assertEqual(self.start_on(a, b)[2]["ok"], ok, down)
        for across, ok in ((14.42, False), (16.42, True)):             # DIVE2 0.42 yd nearer: 14.0 / 16.0
            a, b = self.at(-60, across), self.at(60, across)
            self.assertAlmostEqual(self.nearest([a, b]), across - 0.42, delta=0.05)
            ans = self.start_on(a, b)[2]
            self.assertEqual(ans["ok"], ok, (across, ans))

    def test_the_route_into_the_river_still_stops(self):
        """After the start: path_plan's route through the water within 15 yd of a dive point stops the walk (the
        straight line 18 yd off does not refuse the start)."""
        a, b = self.at(-60, -20), self.at(60, -20)
        self.assertGreater(self.nearest([a, b]), 15.0)
        wd, w, ans = self.start_on(a, b, path=[list(a), list(self.DIVE3), list(b)])
        self.assertTrue(ans["ok"], ans)
        wd.run(w, 3)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("路线离它 0 码", w.why)


class PlanNote(unittest.TestCase):
    """POST /api/longmove/plan's note (make_plan refuse_note): like the danger memory's would_refuse."""

    def test_the_note_and_would_refuse(self):
        wd = WaterWorld([walk_seg(1, DIVE2, END)], start=DIVE2)
        wd.water_in = remembered(wd.now - 10.0, (0, [DIVE1, DIVE2]))
        w = walker(wd)
        p = w.make_plan("0:-11628,-54,11", walk_only=True, refuse_note=True)
        self.assertTrue(p["ok"], p)
        self.assertTrue(p["warnings"][0].startswith("按现在的水下记忆，出发会被拒（这段路线 1 分钟前因为在水下停过（在 [-10995.1, 533.0, 19.3] 附近）"),
                        p["warnings"])
        self.assertEqual((p["would_refuse"]["text"], p["would_refuse"]["water"][0]["id"]), (p["warnings"][0], 1))
        q = w.make_plan("0:-11628,-54,11", walk_only=True, refuse_note=True, ignore_water=True)
        self.assertNotIn("would_refuse", q)
        self.assertFalse([x for x in q["warnings"] if "水下记忆" in x])
        self.assertNotIn("would_refuse", w.make_plan("0:-11628,-54,11", walk_only=True), "only POST /plan's note")
        self.assertNotIn("would_refuse", w.make_plan("0:-11628,-54,11", frm="0:5,5,5", refuse_note=True),
                         "not from somewhere else than the main")

    def test_with_the_danger_checks_off_too(self):
        wd = WaterWorld([walk_seg(1, DIVE2, END)], start=DIVE2)
        wd.water_in = remembered(wd.now - 10.0, (0, [DIVE2]))
        w = walker(wd, danger_levels=0, danger_levels_elite=0, danger_guards_all=0)
        self.assertIn("would_refuse", w.make_plan("0:-11628,-54,11", walk_only=True, refuse_note=True))

    def test_both_memories_refuse(self):
        from longmove.tests.test_engine import sam_entry
        wd = WaterWorld([walk_seg(1, DIVE2, END)], start=DIVE2)
        wd.water_in = remembered(wd.now - 10.0, (0, [DIVE2]))
        wd.danger_in = {"entries": [sam_entry((END[0], END[1], END[2], wd.now - 30.0))]}
        w = walker(wd)
        p = w.make_plan("0:-11628,-54,11", walk_only=True, refuse_note=True)
        self.assertTrue(p["warnings"][0].startswith("按现在的危险记忆，出发会被拒"), p["warnings"])
        self.assertTrue(p["warnings"][1].startswith("按现在的水下记忆，出发会被拒"), p["warnings"])
        self.assertEqual((p["would_refuse"]["text"], p["would_refuse"]["water_text"]), (p["warnings"][0], p["warnings"][1]))
        self.assertEqual(p["would_refuse"]["water"][0]["id"], 1)


class Api(unittest.TestCase):
    """GET /api/longmove/water, POST /api/longmove/water/forget, ignore_water on start / plan (port 0, 127.0.0.1)."""

    def setUp(self):
        self.wd = WaterWorld([walk_seg(1, DIVE2, END)], start=DIVE2)
        self.wd.water_in = remembered(self.wd.now - 10.0, (0, [DIVE1, DIVE2]), (1, [(5.0, 5.0, 5.0)]))
        self.w = walker(self.wd)
        self.lock = threading.Lock()
        self.srv = make_server(self.w, self.lock, 0)
        serve_in_thread(self.srv)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def post(self, path, body):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as r:
            return json.loads(r.read())

    def test_get_lists_the_places(self):
        st = self.get("/api/longmove/water")
        self.assertEqual((st["ok"], st["yd"], st["route_yd"], [p["id"] for p in st["places"]]), (True, 40.0, 15.0, [1, 2]))
        self.assertEqual((st["places"][0]["ago_s"], st["places"][0]["dives"]), (10, [list(DIVE1), list(DIVE2)]))

    def test_start_is_refused_and_ignore_water_goes(self):
        code, ans = self.post("/api/longmove/start", {"to": "0:-11628,-54,11", "walk_only": True})
        self.assertEqual((code, ans["ok"]), (200, False))
        self.assertIn("因为在水下停过", ans["error"])
        code, ans = self.post("/api/longmove/plan", {"to": "0:-11628,-54,11", "walk_only": True})
        self.assertIn("would_refuse", ans)
        code, ans = self.post("/api/longmove/plan", {"to": "0:-11628,-54,11", "walk_only": True, "ignore_water": True})
        self.assertNotIn("would_refuse", ans)
        for bad in (1, "true", None):
            code, ans = self.post("/api/longmove/start", {"to": "0:-11628,-54,11", "ignore_water": bad})
            if bad is None:
                continue
            self.assertEqual((code, ans["error"]), (400, "'ignore_water' must be true or false"), bad)
        code, ans = self.post("/api/longmove/start", {"to": "0:-11628,-54,11", "walk_only": True, "ignore_water": True})
        self.assertEqual((code, ans["ok"]), (200, True), ans)

    def test_forget(self):
        code, ans = self.post("/api/longmove/water/forget", {"at": "-10998,540,16", "map": 0})
        self.assertEqual((code, [p["id"] for p in ans["forgot"]], ans["left"]), (200, [1], 1))
        self.assertEqual(self.wd.saved_water["next_id"], 3)
        self.assertEqual([p["id"] for p in self.wd.saved_water["places"]], [2], "written at once")
        self.assertTrue([e for e in self.wd.events if e["event"] == "water_forgot" and e["ids"] == [1]])
        code, ans = self.post("/api/longmove/start", {"to": "0:-11628,-54,11", "walk_only": True})
        self.assertTrue(ans["ok"], "forgotten: the start goes")
        code, ans = self.post("/api/longmove/water/forget", {"id": 2})
        self.assertEqual(([p["id"] for p in ans["forgot"]], ans["left"]), ([2], 0))
        code, ans = self.post("/api/longmove/water/forget", {"id": 2})
        self.assertEqual((code, ans["forgot"]), (200, []))
        for bad, why in (({}, "give 'id' or 'at'"), ({"at": [1, 2]}, "give 'id' or 'at'"), ({"at": "a,b,c"}, "give"),
                         ({"id": True}, "'id' must be"), ({"at": [1, 2, 3], "map": "0"}, "'map' must be"),
                         ({"at": [1, 2, 3], "yd": 500}, "'yd' must be"), ({"at": [1, 2, 3], "yd": True}, "'yd' must be")):
            code, ans = self.post("/api/longmove/water/forget", bad)
            self.assertEqual(code, 400, bad)
            self.assertIn(why, ans["error"], bad)

    def test_forget_waits_for_the_service_lock(self):
        """review-small4-20261210 low 6: forget runs under the walker's lock, as the tick that remembers (W5's stop):
        while a tick holds it the forget waits, then answers."""
        out = {}
        t = threading.Thread(target=lambda: out.update(ans=self.post("/api/longmove/water/forget", {"id": 1})))
        with self.lock:                                                # a tick is running
            t.start()
            t.join(0.5)
            self.assertTrue(t.is_alive(), "it waits for the tick")
            self.assertEqual([p["id"] for p in self.w.water.places], [1, 2])
        t.join(5)
        self.assertEqual((out["ans"][0], [p["id"] for p in out["ans"][1]["forgot"]]), (200, [1]))

    def test_the_refusal_names_the_place_and_its_forget_works_as_written(self):
        """review-small4-20261210 low 7: the refusal's text says which place and how to forget it; the request as the
        text writes it forgets that place, and the start goes. Two places on the way: the nearest is named, the other
        too."""
        self.w.water.remember(0, [(-11121.7, 415.6, 19.0)], self.wd.now - 5.0, WHY)     # place 3, on the way too
        code, ans = self.post("/api/longmove/start", {"to": "0:-11628,-54,11", "walk_only": True})
        self.assertFalse(ans["ok"])
        self.assertIn("（水下记忆第 1 处；另外还经过第 3 处；确定那里能走可以 POST /api/longmove/water/forget {\"id\": 1}）",
                      ans["error"])
        self.assertEqual(sorted(x["id"] for x in ans["water"]), [1, 3])
        for k in (1, 3):
            code, ans = self.post("/api/longmove/start", {"to": "0:-11628,-54,11", "walk_only": True})
            self.assertFalse(ans["ok"], k)
            body = json.loads(re.search(r"POST /api/longmove/water/forget (\{[^}]*\})", ans["error"]).group(1))
            self.assertEqual(body, {"id": k})
            code, f = self.post("/api/longmove/water/forget", body)
            self.assertEqual((code, [p["id"] for p in f["forgot"]]), (200, [k]))
        code, ans = self.post("/api/longmove/start", {"to": "0:-11628,-54,11", "walk_only": True})
        self.assertTrue(ans["ok"], ans)


if __name__ == "__main__":
    unittest.main()
