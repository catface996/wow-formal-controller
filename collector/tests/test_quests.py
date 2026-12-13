"""collector.quests: Wowhead Classic zone / quest / NPC pages -> rows (offline: cut-down real pages)."""
import io
import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from contextlib import redirect_stdout

from collector import quests
from collector.mapcoord import Zones

ZONE = ("<script>new Listview({template: 'quest', id: 'quests', name: WH.TERMS.quests, data: ["
        '{"category":15,"id":1204,"level":38,"name":"Mudrock Soup and Bugs","reqlevel":33,"side":1,"xp":2850},'
        '{"category":15,"id":1222,"level":37,"name":"Stinky\'s Escape","reqlevel":30,"side":1,"xp":2850},'
        '{"category":15,"id":1166,"level":43,"name":"Overlord","reqlevel":38,"side":2,"type":1},'
        '{"category":15,"id":1955,"level":40,"name":"The Exorcism","reqlevel":35,"side":3,"type":1},'
        '{"category":-161,"id":1949,"level":38,"name":"Hidden Secrets","reqclass":128,"reqlevel":30,"side":3},'
        '{"category":-161,"id":1950,"level":38,"name":"Paladin thing","reqclass":4,"reqlevel":30,"side":3},'
        '{"category":15,"id":81570,"level":35,"name":"Jarl Needs a Blade","reqlevel":30,"side":3},'
        '{"category":15,"id":1135,"level":30,"name":"Highperch Venom","reqlevel":25,"side":1}'
        "]});</script>")

QUEST = {
    1204: ('[li][icon name=quest-start]Start: [url=\\/classic\\/npc=4794\\/morgan-stern]Morgan Stern[\\/url][\\/icon]'
           '[\\/li][li][icon name=quest-end]End: [url=\\/classic\\/npc=4794\\/morgan-stern]Morgan Stern[\\/url]'
           '[\\/icon][\\/li][li]Sharable[\\/li]<h1 class="heading-size-1">Mudrock Soup and Bugs</h1>Bring 8 '
           '<a href="/classic/item=5883/x">Forked Mudrock Tongues</a> to <a href="/classic/npc=4794/x">Morgan Stern'
           '</a> in Theramore.<table class="icon-list"></table>'
           '<table class="series"><tr><th>1.</th><td><div><a href="/classic/quest=1260/morgan-stern">Morgan Stern'
           '</a></div></td></tr><tr><th>2.</th><td><div><b>Mudrock Soup and Bugs</b></div></td></tr><tr><th>3.</th>'
           '<td><div><a href="/classic/quest=1258/and-bugs">... and Bugs</a></div></td></tr></table>'),
    1222: ('Start: [url=\\/classic\\/npc=4880\\/stinky]\\"Stinky\\" Ignatz[\\/url]'
           '<h1 class="heading-size-1">Stinky\'s Escape</h1>Escort "Stinky" Ignatz, then speak with Morgan Stern.'
           '<h2>x</h2>'),
    1955: '<h1 class="heading-size-1">The Exorcism</h1>Kill the Demon of the Orb, then speak with Tabetha.<h2>',
    1949: ('Start: [url=\\/classic\\/object=1\\/x]Loose Dirt[\\/url]<h1 class="heading-size-1">Hidden Secrets'
           '</h1>Speak with Magus Tirth in the Shimmering Flats.<h2>'),
    1135: '<h1 class="heading-size-1">Highperch Venom</h1>Bring 10 Highperch Venom Sacs to Fiora Longears.<h2>',
}
NPC = {4794: '<title>Morgan Stern - NPC - Classic</title>g_mapperData = {"15":[{"count":1,"coords":[[66.6,45.4]]}]};',
       4880: '<title>Stinky - NPC - Classic</title>no map'}
OBJECT = {1: '<title>Loose Dirt - Object - Classic</title>g_mapperData = {"15":[{"count":2,"coords":[[55.4,26.0],[55.5,26.0]]}]};'}


def fake(urls):
    def fetch(url):
        urls.append(url)
        kind, iid = url.rsplit("/", 1)[1].split("=")
        iid = int(iid)
        return {"zone": lambda: ZONE, "quest": lambda: QUEST.get(iid, ""), "npc": lambda: NPC.get(iid, ""),
                "object": lambda: OBJECT.get(iid, "")}[kind]()
    return fetch


class Parse(unittest.TestCase):
    def test_zone(self):
        z = {q["id"]: q for q in quests.parse_zone(ZONE)}
        self.assertEqual(z[1204], {"id": 1204, "name": "Mudrock Soup and Bugs", "level": 38, "reqlevel": 33,
                                   "side": "alliance", "type": None, "xp": 2850, "classes": []})
        self.assertEqual((z[1166]["side"], z[1166]["type"]), ("horde", "group"))
        self.assertEqual(z[1949]["classes"], ["法师"])
        self.assertEqual(quests.parse_zone("nothing"), [])

    def test_quest(self):
        q = quests.parse_quest(QUEST[1204])
        self.assertEqual(q["start"], {"kind": "npc", "id": 4794, "name": "Morgan Stern"})
        self.assertEqual(q["end"]["id"], 4794)
        self.assertEqual(q["objective"], "Bring 8 Forked Mudrock Tongues to Morgan Stern in Theramore.")
        self.assertEqual((q["prev"], q["sharable"]), ([1260], True))
        q = quests.parse_quest(QUEST[1222])
        self.assertEqual(q["start"]["name"], '"Stinky" Ignatz')
        self.assertEqual((q["prev"], q["sharable"]), ([], False))
        self.assertEqual(quests.parse_quest(QUEST[1949])["start"]["kind"], "object")

    def test_required_items(self):
        page = ('<h1 class="heading-size-1">Search for Tyranis</h1>Find Tyranis Malem in <a href="/z">Desolace</a>.'
                '<table class="icon-list"><tr data-icon-list-quantity="1"><th></th><td><a href="/classic/item=6767/x" '
                'class="q1">Tyranis\' Pendant</a><span>&nbsp;(1)</span></td></tr></table>')
        q = quests.parse_quest(page)
        self.assertEqual(q["requires"], [{"id": 6767, "name": "Tyranis' Pendant", "count": 1, "provided": False}])
        self.assertEqual(q["objective"], "Find Tyranis Malem in Desolace.")
        given = page.replace("</a><span>", "</a> (Provided)<span>")
        self.assertTrue(quests.parse_quest(given)["requires"][0]["provided"])
        self.assertEqual(quests.parse_quest(QUEST[1204])["requires"], [], "the cut-down page lists none")

    def test_classify(self):
        for text, kind in (("Bring 8 Forked Mudrock Tongues to Morgan Stern.", "collect"),
                           ("Kill 12 Mana Surges in the allowed time limit.", "kill"),
                           ("Defeat Private Hendel in Dustwallow Marsh.", "kill"),
                           ("Speak with Tabetha.", "talk"),
                           ("Find Commander Samaul in Dustwallow Marsh.", "talk"),
                           ("Bring the Spy's Report to a Theramore Lieutenant.", "deliver"),
                           ("Show the Blackened Iron Shield to Caz Twosprocket.", "deliver"),
                           ("Search Sentry Point for any sign of Private Hendel.", "explore"),
                           ('Escort "Stinky" Ignatz, then speak with Morgan Stern.', "escort"),
                           ("Mudcrush Durtfeet wants 12 Mirefin Heads.", "collect"),
                           ("", "other"), (None, "other")):
            self.assertEqual(quests.classify(text), kind, text)


class Fetch(unittest.TestCase):
    def pacer(self):
        t = {"now": 0.0, "slept": []}

        def sleep(s):
            t["slept"].append(round(s, 2))
            t["now"] += s
        return quests.Pacer(min_s=1.0, backoff_s=(2.0, 5.0), sleep=sleep, clock=lambda: t["now"]), t

    def test_one_request_a_second(self):
        p, t = self.pacer()
        for _ in range(3):
            p.wait()
        self.assertEqual(t["slept"], [1.0, 1.0])

    def test_403_backs_off_then_works(self):
        import urllib.error
        p, t = self.pacer()
        answers = [403, 403, "page"]

        class R:
            def __init__(self, body):
                self.body = body

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return self.body.encode()

        def opener(req, timeout):
            a = answers.pop(0)
            if a == 403:
                raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)
            return R(a)
        self.assertEqual(quests._get("https://x/quest=1", pacer=p, opener=opener), "page")
        self.assertEqual(t["slept"], [2.0, 5.0])

    def test_404_is_not_retried_and_403_gives_up(self):
        import urllib.error
        p, t = self.pacer()
        calls = []

        def opener(req, timeout):
            calls.append(1)
            raise urllib.error.HTTPError(req.full_url, calls and 404, "x", {}, None)
        with self.assertRaises(urllib.error.HTTPError):
            quests._get("https://x/quest=1", pacer=p, opener=opener)
        self.assertEqual(len(calls), 1)

        def always403(req, timeout):
            calls.append(1)
            raise urllib.error.HTTPError(req.full_url, 403, "x", {}, None)
        calls.clear()
        with self.assertRaises(urllib.error.HTTPError):
            quests._get("https://x/quest=1", pacer=p, opener=always403)
        self.assertEqual(len(calls), 3)
        self.assertTrue(p.broken, "still refused after every back-off: the breaker trips")
        calls.clear()
        with self.assertRaises(quests.Offline):
            quests._get("https://x/quest=2", pacer=p, opener=always403)
        self.assertEqual(calls, [], "once broken, no request and no wait")

    def test_retry_after_is_honoured_up_to_the_cap(self):
        import urllib.error
        p, t = self.pacer()
        answers = [("429", "4"), ("429", "9999"), "page"]

        class R:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b"page"

        def opener(req, timeout):
            a = answers.pop(0)
            if isinstance(a, tuple):
                raise urllib.error.HTTPError(req.full_url, int(a[0]), "x", {"Retry-After": a[1]}, None)
            return R()
        self.assertEqual(quests._get("https://x/quest=1", pacer=p, opener=opener), "page")
        self.assertEqual(t["slept"], [4.0, 5.0], "max(back-off, Retry-After), at most max_wait_s (5 s)")
        self.assertFalse(p.broken)

    def test_the_defaults_never_wait_over_5_s(self):
        p = quests.Pacer()
        self.assertLessEqual(max(p.backoff_s), 5.0)
        self.assertLessEqual(p.max_wait_s, 5.0)

    def test_a_network_error_does_not_trip_the_breaker(self):
        p, _t = self.pacer()

        def down(req, timeout):
            raise OSError("down")
        with self.assertRaises(OSError):
            quests._get("https://x/quest=1", pacer=p, opener=down)
        self.assertFalse(p.broken)

    def test_cache_only_and_breaker_answer_from_the_cache(self):
        root = tempfile.mkdtemp()
        calls = []

        def fetch(url):
            calls.append(url)
            return ""
        cache = quests.Cache(root, fetch=fetch, offline=True)
        (cache.root / "zone-15.json").write_text("[]", encoding="utf-8")
        self.assertEqual(cache.get("zone", 15, lambda p: p), [])
        with self.assertRaises(quests.Offline):
            cache.get("quest", 1, lambda p: p)
        self.assertEqual((calls, cache.skipped), ([], 1))

        def tripped(url):
            raise quests.Offline("x")
        cache = quests.Cache(root, fetch=tripped)
        self.assertIsNone(quests._safe(cache.get, None, "quest", 2, lambda p: p))
        self.assertEqual(cache.skipped, 1)

    def test_a_zone_that_fails_is_skipped(self):
        logged = []

        def fetch(url):
            raise OSError("down")
        cache = quests.Cache(tempfile.mkdtemp(), fetch=fetch)
        self.assertEqual(quests.query(["15"], cache=cache, zones=Zones(), log=logged.append), [])
        self.assertTrue(any("zone 15" in m for m in logged))
        self.assertFalse((cache.root / "zone-15.json").exists())


class Requires(unittest.TestCase):
    def test_a_talk_quest_that_needs_an_item_is_collect_and_old_cache_is_read_again(self):
        page = ('<h1 class="heading-size-1">Hidden Secrets</h1>Speak with Magus Tirth in the Shimmering Flats.'
                '<table class="icon-list"><tr data-icon-list-quantity="2"><th></th><td><a href="/classic/item=9/x">'
                'Odd Thing</a><span>&nbsp;(2)</span></td></tr></table>')
        root = Path(tempfile.mkdtemp())
        (root / "quest-1949.json").write_text(json.dumps({"objective": "Speak with Magus Tirth.", "requires": []}))
        urls = []

        def fetch(url):
            urls.append(url)
            return page if "quest=1949" in url else fake([])(url)
        rows = quests.query(["15"], 38, 38, cache=quests.Cache(root, fetch=fetch), zones=Zones(), workers=1,
                            npc=False, classes=["法师"])
        r = [x for x in rows if x["id"] == 1949][0]
        self.assertTrue(any("quest=1949" in u for u in urls), "a cache without _v 2 is fetched again")
        self.assertEqual((r["kind"], r["requires"][0]["name"]), ("collect", "Odd Thing"))
        self.assertIn("要交:Odd Thing x2", quests.line(r))


class Query(unittest.TestCase):
    def run_query(self, **kw):
        urls = []
        cache = quests.Cache(tempfile.mkdtemp(), fetch=fake(urls))
        return quests.query(["Dustwallow Marsh"], 30, 41, cache=cache, zones=Zones(), workers=1, **kw), urls, cache

    def test_filters_order_and_npc(self):
        rows, urls, _ = self.run_query(classes=["法师", "战士"])
        self.assertEqual([r["id"] for r in rows], [1949, 1135, 1222, 1204, 1955])   # rating, then level
        by = {r["id"]: r for r in rows}
        self.assertEqual((by[1949]["kind"], by[1949]["rating"]), ("talk", 5))
        self.assertEqual((by[1204]["kind"], by[1204]["rating"], by[1204]["prev"]), ("collect", 2, [1260]))
        self.assertEqual((by[1955]["rating"], by[1955]["type"]), (0, "group"))
        at = by[1204]["start_at"]
        self.assertEqual((at["zone"], at["map"], at["spawns"]), ("Dustwallow Marsh", 1, 1))
        self.assertAlmostEqual(at["x"], -2033.33 - 45.4 * 35, delta=0.2)
        self.assertIsNone(by[1222]["start_at"])                # no map data on its page
        obj = by[1949]["start_at"]                              # a world object's spawn points (msg_7d45ef87c6a3)
        self.assertEqual((obj["spawns"], round(obj["x"]), round(obj["y"])), (2, -2943, -3884))
        self.assertIn("起 Loose Dirt[物体](-2943,-3884)x2 |", quests.line(by[1949]))
        self.assertNotIn(1166, by)                             # horde
        self.assertNotIn(1950, by)                             # a hunter's
        self.assertNotIn(81570, by)                            # Season of Discovery id
        self.assertIn("★★ Q1204 Mudrock Soup and Bugs L38(需33) 收集（查掉落方式） | 起 Morgan Stern(",
                      quests.line(by[1204]))
        self.assertIn("✗ Q1955", quests.line(by[1955]))

    def test_cache(self):
        _, urls, cache = self.run_query()
        n = len(urls)
        self.assertGreater(n, 0)
        quests.query(["Dustwallow Marsh"], 30, 41, cache=cache, zones=Zones(), workers=1)
        self.assertEqual(len(urls), n)                          # all from data/wowhead now
        self.assertTrue((cache.root / "zone-15.json").exists())

    def test_type_filter_and_a_failing_page(self):
        urls, logged = [], []

        def fetch(url):
            if "quest=1135" in url:
                raise OSError("boom")
            return fake(urls)(url)
        cache = quests.Cache(tempfile.mkdtemp(), fetch=fetch)
        rows = quests.query(["15"], 30, 41, kinds={"collect"}, cache=cache, zones=Zones(), workers=1, npc=False,
                            log=logged.append)
        self.assertEqual([r["id"] for r in rows], [1204])
        self.assertTrue(any("quest 1135" in m for m in logged))

    def test_cli(self):
        urls = []
        cache = quests.Cache(tempfile.mkdtemp(), fetch=fake(urls))
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(quests.main(["--zone", "Dustwallow Marsh", "--min", "30", "--max", "41", "--no-group",
                                          "--json", "--no-party"], cache=cache, zones=Zones()), 0)
        rows = json.loads(out.getvalue())
        self.assertNotIn(1955, [r["id"] for r in rows])
        with redirect_stdout(io.StringIO()), unittest.mock.patch("sys.stderr"):
            self.assertEqual(quests.main(["--zone", "Nowhere Land", "--no-party"], cache=cache, zones=Zones()), 2)


def questparty_ttl():
    from collector import questparty
    return questparty.TTL_S


class FakeMember:
    def __init__(self, log_ids, detail, calls):
        self.log_ids, self.detail, self.calls = log_ids, detail, calls

    def call(self, tool, **a):
        self.calls.append((tool, a.get("quest")))
        if tool == "quest_log":
            return {"quests": [{"id": i} for i in self.log_ids]}
        d = self.detail.get(a["quest"])
        if isinstance(d, Exception):
            raise d
        return d


class PartyState(unittest.TestCase):
    def party(self, data, now=1000.0, path=None):
        from collector import questparty
        calls = []
        p = questparty.Party(members=list(data), client=lambda m: FakeMember(*data[m], calls),
                             cache_path=path or Path(tempfile.mkdtemp()) / "party.json", pause_s=0,
                             clock=lambda: now, sleep=lambda s: None)
        return p, calls

    def test_states_cache_and_hiding(self):
        from collector import questparty
        data = {"Owentank": ([691], {536: {"status": "rewarded"}, 691: {"status": "available"},
                                     1220: {"status": "unavailable", "status_reason": "needs a prerequisite quest"}}),
                "Owenheal": ([], {536: {"status": "rewarded"}, 691: {"status": "available"},
                                  1220: {"status": "available"}})}
        path = Path(tempfile.mkdtemp()) / "party.json"
        p, calls = self.party(data, path=path)
        st = p.statuses([536, 691, 1220])
        self.assertEqual(st[691]["Owentank"], {"status": "in_log"}, "quest_log first: quest_detail said available")
        self.assertEqual(st[1220]["Owentank"], {"status": "unavailable", "reason": "needs a prerequisite quest"})
        self.assertTrue(questparty.all_done(st[536]))
        self.assertFalse(questparty.all_done(st[691]))
        self.assertEqual(questparty.text(st[1220], p.members), "坦不可(缺前置) 牧可接")
        self.assertEqual(questparty.text(st[536], p.members), "全员完")
        five = {m: {"status": "available"} for m in questparty.SHORT}
        self.assertEqual(questparty.text(five, list(questparty.SHORT)), "五人可接")
        # a second run inside the ttl: only the two quest_logs
        p2, calls2 = self.party(data, now=1100.0, path=path)
        p2.statuses([536, 691, 1220])
        self.assertEqual([c[0] for c in calls2], ["quest_log", "quest_log"])
        # after the ttl: the rewarded ones stay cached, the others are asked again
        p3, calls3 = self.party(data, now=1000.0 + questparty.TTL_S + 1, path=path)
        p3.statuses([536, 691, 1220])
        asked = sorted(c[1] for c in calls3 if c[0] == "quest_detail")
        self.assertEqual(asked, [691, 1220, 1220], "536 rewarded for both: not asked; 691 in Owentank's log")

    def test_a_failing_member_is_unknown_and_skipped(self):
        boom = OSError("server busy")
        data = {"Owentank": ([], {q: boom for q in range(1, 8)}), "Owenheal": ([], {q: {"status": "rewarded"}
                                                                                    for q in range(1, 8)})}
        p, calls = self.party(data)
        st = p.statuses(list(range(1, 8)))
        self.assertEqual(st[1]["Owentank"], {"status": "unknown"})
        from collector import questparty
        tank_calls = [c for c in calls if c[1] is not None and st[c[1]].get("Owentank")]
        self.assertLessEqual(sum(1 for c in calls[:20] if c[0] == "quest_detail" and c[1] in range(1, 8)), 14)
        self.assertEqual(p.fails["Owentank"], questparty.FAIL_MAX, "stops calling him after FAIL_MAX")
        self.assertFalse(questparty.all_done(st[1]), "unknown is not done")
        del tank_calls

    def test_a_quest_newly_rewarded_is_a_questrate_hand_in(self):
        """wow commander msg_6037960de8e2: available in the cache at 1000, rewarded at 3000 -> one "rewarded" line."""
        from questrate import core as qr
        path = Path(tempfile.mkdtemp()) / "party.json"
        p, _ = self.party({"Owenlight": ([], {657: {"status": "available"}, 536: {"status": "rewarded"}})},
                          path=path)
        p.statuses([657, 536])
        turnins = path.with_name("turnins.jsonl")
        self.assertFalse(turnins.exists(), "first sight of a rewarded quest: no hand-in (could be long ago)")
        p2, _ = self.party({"Owenlight": ([], {657: {"status": "rewarded"}, 536: {"status": "rewarded"}})},
                           now=1000.0 + questparty_ttl() + 1, path=path)
        p2.statuses([657, 536])
        rows = qr.read_rows(turnins)
        self.assertEqual([(x["member"], x["quest"], x["source"], x["since"]) for x in rows],
                         [("Owenlight", 657, "rewarded", 1000.0)])
        p3, _ = self.party({"Owenlight": ([], {657: {"status": "rewarded"}})}, now=9000.0 + questparty_ttl(),
                           path=path)
        p3.statuses([657])
        self.assertEqual(len(qr.read_rows(turnins)), 1, "rewarded stays cached: never again")

    def test_rows_all_done_hidden_unless_asked(self):
        urls = []
        cache = quests.Cache(tempfile.mkdtemp(), fetch=fake(urls))
        data = {"Owentank": ([], {1204: {"status": "rewarded"}, 1135: {"status": "available"},
                                  1222: {"status": "rewarded"}, 1955: {"status": "rewarded"}}),
                "Owenheal": ([], {1204: {"status": "rewarded"}, 1135: {"status": "rewarded"},
                                  1222: {"status": "rewarded"}, 1955: {"status": "available"}})}
        p, _ = self.party(data)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), unittest.mock.patch("sys.stderr", err):
            quests.main(["--zone", "15", "--min", "30", "--max", "41", "--no-npc", "--classes", "战士"],
                        cache=cache, zones=Zones(), party=p)
        text = out.getvalue()
        self.assertNotIn("Q1204", text)
        self.assertNotIn("Q1222", text)
        self.assertIn("Q1135", text)
        self.assertIn("坦可接 牧完", text)
        self.assertIn("另有 2 个五人都已完成", err.getvalue())
        p2, _ = self.party(data)
        out = io.StringIO()
        with redirect_stdout(out), unittest.mock.patch("sys.stderr", io.StringIO()):
            quests.main(["--zone", "15", "--min", "30", "--max", "41", "--no-npc", "--show-done"],
                        cache=cache, zones=Zones(), party=p2)
        self.assertIn("Q1204", out.getvalue())


if __name__ == "__main__":
    import unittest.mock  # noqa: F401
    unittest.main()
