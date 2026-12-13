"""Trip preview (wow commander msg_ca18b11a0fe1; longmove/preview.py): route's graph only, no game call, each
segment's way and time and the zones / water memory a walk's straight line passes; GET /api/longmove/preview.
Run from the project root: python -m unittest discover -s longmove/tests -t ."""
import json
import threading
import unittest
from unittest import mock

from longmove import config, preview, water, zones
from longmove.http import make_server, serve_in_thread
from longmove.tests.test_http import FakeWalker

NODES = {"discovered": {n: [2, 6, 7, 8, 14, 16, 37, 46, 50] for n in ("Owentank", "Owenheal")},
         "undiscovered": {"Owentank": [], "Owenheal": []}}
STV, HARBORAGE = "0:-11625,-45,15", "0:-10101,-2819,22"


def store(*zs):
    s = zones.Store(None)
    s.zones = [dict(z, id=i + 1) for i, z in enumerate(zs)]
    return s


class Preview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = config.load()[0]
        cls.svc = preview.service()          # the real graph (data/coords-1.12.1); its prober is NoGame

    def run_(self, frm, to, **kw):
        kw.setdefault("nodes", NODES)
        kw.setdefault("zone_store", store())
        kw.setdefault("water_mem", water.Memory(None))
        return preview.preview(frm, to, cfg=self.cfg, svc=self.svc, **kw)

    def test_a_walk_and_its_time_no_game_call(self):
        p = self.run_(STV, HARBORAGE)
        self.assertTrue(p["ok"], p)
        self.assertGreater(p["total_s"], 0)
        self.assertEqual(p["segments"][0]["kind_zh"], "步行")
        self.assertEqual(self.svc.prober.calls, 0)
        self.assertIn("只飞五个人都开过的飞行点", p["warnings"][0])

    def test_flights_use_only_nodes_all_have(self):
        p = self.run_(STV, "1:-6225,-3865,-58")
        self.assertTrue(p["ok"], p)
        kinds = [s["kind"] for s in p["segments"]]
        self.assertIn("fly", kinds)
        for s in p["segments"]:
            if s["kind"] == "fly":
                self.assertTrue(any(n in s["to"] for n in ("Stormwind", "Ironforge", "Menethil", "Thelsamar",
                                                           "Southshore", "Refuge", "Nijel")), s["to"])
        self.assertIn("\u5750\u8239", [s["kind_zh"] for s in p["segments"]], "the ship to Theramore")

    def test_a_zone_and_the_water_memory_on_a_walk_are_named(self):
        mid = [-10863.0, -1432.0, 20.0]       # halfway along the straight line STV -> Harborage
        z = {"map": 0, "x": mid[0], "y": mid[1], "r": 40.0, "name": "测试营地"}
        mem = water.Memory({"places": [{"id": 3, "map": 0, "at": mid, "dives": [mid], "t": 1.0}], "next_id": 4})
        p = self.run_(STV, HARBORAGE, zone_store=store(z), water_mem=mem)
        s = p["segments"][0]
        self.assertEqual(s["zones"], ["测试营地"])
        self.assertEqual([w["id"] for w in s["water"]], [3])
        t = preview.text(p)
        self.assertIn("直线穿过禁行区 测试营地（走时绕开）", t)
        self.assertIn("直线经过水下记忆 第 3 处", t)

    def test_the_walk_fallback_is_shown(self):
        """wow commander msg_e419e2e5559b: Mystic Ward -> node:Menethil Harbor plans one walk through the mountain;
        the preview also shows the flight the move falls back to."""
        p = self.run_("0:-4604,-902,503", "node:Menethil Harbor")
        self.assertEqual([s["kind"] for s in p["segments"]], ["walk"])
        self.assertEqual([s["kind"] for s in p["fallback"]["segments"]], ["walk", "fly"])
        self.assertIn("步行走不通时 longmove 会改走", preview.text(p))

    def test_a_character_start_is_refused(self):
        p = preview.preview("char:Owentank", HARBORAGE, cfg=self.cfg, svc=self.svc)
        self.assertFalse(p["ok"])
        self.assertIn("预览不读游戏", p["error"])
        self.assertFalse(preview.preview(STV, "", cfg=self.cfg, svc=self.svc)["ok"])

    def test_the_prober_refuses_any_game_read(self):
        with self.assertRaises(RuntimeError):
            preview.NoGame().home("Owentank")


class Endpoint(unittest.TestCase):
    """GET /api/longmove/preview passes from / to / avoid / allow to preview.preview."""
    def setUp(self):
        self.srv = make_server(FakeWalker(), threading.Lock(), 0, info={"pid": 1, "parent_pid": 2})
        serve_in_thread(self.srv)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def get(self, path):
        import urllib.request
        with urllib.request.urlopen(self.base + path, timeout=10) as r:
            return r.status, json.loads(r.read())

    def test_preview(self):
        seen = {}

        def fake(frm, to, avoid=None, allow=None, cfg=None):
            seen.update(frm=frm, to=to, avoid=avoid, allow=allow)
            return {"ok": True, "segments": []}
        with mock.patch.object(preview, "preview", fake):
            code, body = self.get("/api/longmove/preview?from=0:-11625,-45,15&to=node:Stonard&avoid=Booty&avoid=7")
        self.assertEqual((code, body["ok"]), (200, True))
        self.assertEqual(seen, {"frm": "0:-11625,-45,15", "to": "node:Stonard", "avoid": ["Booty", "7"], "allow": None})


if __name__ == "__main__":
    unittest.main()
