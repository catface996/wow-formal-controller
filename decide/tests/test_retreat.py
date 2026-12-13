"""The whole party retreats (user 2026-12-06: "整个team大撤退 ... 使用队列里的点位，自动move到对应的下一个点位，直到脱离战斗，
或者[没]有位置可选"). Module 2 decides and hands out the ways back (common/retreat.py); here the five real guards walk them
(each tree's R_retreat group), all on one record (decide/tests/party.py).
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import math
import re
import types
import unittest

from decide.tests.party import IDS, SPELL, Party, act, dmg_targets, mob

OFF = {"Owentank": (0, 0), "Owenlight": (-2, 1), "Owenblade": (-2, -1), "Owenheal": (-4, 0), "Owenfrost": (-4, 2)}
BARS = {SPELL["Owenheal"][n] for n in ("Heal", "Lesser Heal") if n in SPELL["Owenheal"]}


class Back:
    """The party walked 88 yd east (their trails), stood 4 s; then mobs come at it from the east."""

    def __init__(self):
        self.p = Party()
        self.x = 0.0
        for _ in range(8):
            self.x += 11.0
            self.place()
            self.p.round()
        for _ in range(4):
            self.p.round()
        self.speed = 5.0

    def place(self, **kw):
        for n, (dx, dy) in OFF.items():
            self.p.set(n, pos=(self.x + dx, dy, 0), **kw.get(n, {}))

    def coming(self, n=6, at=30.0):
        self.p.mobs += [mob(f"m{k}", (self.x + at, k * 2.0 - n, 0)) for k in range(n)]
        for m in self.p.mobs:
            m["target"], m["attacking"] = None, None

    def round(self):
        res = self.p.round()
        for m in self.p.mobs:
            if not m.get("attacking"):
                m["pos"] = [m["pos"][0] - self.speed, m["pos"][1], 0.0]
        return res

    def lines(self, who):
        path = self.p.tmp / "logs" / f"decide_{who}.jsonl"
        return [d for d in (json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()) if "retreat" in d]


def by(res, n):
    return res[n]["by"] or ""


def retreating(b, rounds=3):
    """Mobs come; the rounds until the retreat is on (it starts once their closing speed is measured)."""
    b.coming()
    for _ in range(rounds):
        res = b.round()
        if b.p.pipe.retreat.state == "retreat":
            return res
    raise AssertionError(f"no retreat: {b.p.pipe.retreat.state}")


class RogueEscape(unittest.TestCase):
    def test_hit_in_a_retreat_it_sprints_then_walks(self):
        """wow commander 2026-12-12 msg_143ab8e4e5f9: the rogue, hit while the party retreats, uses Sprint first (not
        already running), then walks back as before."""
        b = Back()
        retreating(b)
        m = b.p.mobs[0]
        bx = b.p.pos("Owenblade")
        m["pos"], m["attacking"], m["target"] = [bx[0] + 2.0, bx[1], 0.0], "Owenblade", {"id": IDS["Owenblade"],
                                                                                        "name": "Owenblade"}
        b.p.set("Owenblade", combat=True)
        res = b.p.round()
        a = act(res["Owenblade"])
        self.assertEqual((a.get("do"), a.get("spell"), res["Owenblade"]["by"]),
                         ("cast", SPELL["Owenblade"]["Sprint"], "Owenblade/R_retreat/escape"), res["Owenblade"])


class Walk(unittest.TestCase):
    def test_everyone_walks_its_way_back_and_nobody_attacks(self):
        b = Back()
        b.p.walkers = {n: 7.0 for n in IDS}
        res = retreating(b)
        start = {n: list(b.p.pos(n)) for n in IDS}
        for n in IDS:
            self.assertEqual((act(res[n]).get("do"), by(res, n)), ("move", f"{n}/R_retreat/walk"), n)
            self.assertLess(act(res[n])["pos"][0], start[n][0], f"{n}: west, the way it came")
        for _ in range(4):
            res = b.round()
            self.assertEqual(dmg_targets(res), {})
            for n in IDS:
                self.assertTrue(by(res, n).startswith(f"{n}/R_retreat"), (n, res[n]["by"]))
        for n in IDS:
            self.assertLess(b.p.pos(n)[0], start[n][0] - 20, f"{n} ran back")
            legs = [x for x in b.lines(n) if x["retreat"] == "leg"]
            self.assertGreaterEqual(len(legs), 2, n)
            self.assertEqual(legs[0]["leg"], 1)

    def test_an_attack_order_is_stopped_once(self):
        b = Back()
        b.p.guards["Owentank"].memory["attacking"] = "m0"
        res = retreating(b)
        self.assertEqual((act(res["Owentank"]).get("do"), by(res, "Owentank")),
                         ("stop_attack", "Owentank/R_retreat/stop_attack"))
        b.p.guards["Owentank"].memory["attacking"] = "m0"
        self.assertEqual(act(b.round()["Owentank"]).get("do"), "move")

    def test_the_mage_roots_two_melee_mobs_first(self):
        b = Back()
        retreating(b)
        mx, my = b.p.pos("Owenfrost")[0], b.p.pos("Owenfrost")[1]
        b.p.mobs += [mob("a", (mx + 2, my, 0), "Owenfrost"), mob("b", (mx + 1, my + 2, 0), "Owenfrost")]
        b.p.set("Owenfrost", attackers=["a", "b"], combat=True)
        res = b.round()
        a = act(res["Owenfrost"])
        self.assertEqual((a.get("spell"), by(res, "Owenfrost")), (SPELL["Owenfrost"]["Frost Nova"],
                                                                 "Owenfrost/R_retreat/frost_nova"))
        self.assertIn("frost_nova", [x["retreat"] for x in b.lines("Owenfrost")])

    def test_the_healer_heals_nobody_in_a_retreat_unless_it_is_an_emergency(self):
        """User 2026-12-07 "撤退时，除非救急，否则不加血": 2026-12-06 20:54 and 2026-12-07 00:33 it renewed / shielded
        the tank (85 %, 73 %) while running, the chasers turned on it and it died both times."""
        b = Back()
        b.p.walkers = {n: 7.0 for n in IDS}
        b.place(Owentank={"hp": 60, "combat": True, "attackers": ["m0"]})
        res = retreating(b)
        for _ in range(5):
            res = b.round()
            self.assertNotEqual(act(res["Owenheal"]).get("do"), "cast", ("no heal for 60 %", res["Owenheal"]))
            self.assertTrue(by(res, "Owenheal").startswith("Owenheal/R_retreat"), res["Owenheal"]["by"])
        b.place(Owentank={"hp": 15, "combat": True, "attackers": ["m0"]})
        spells = []
        for _ in range(4):
            res = b.round()
            a = act(res["Owenheal"])
            if a.get("do") == "cast":
                self.assertEqual(by(res, "Owenheal"), "Owenheal/R_retreat/instant_heal")
                self.assertEqual(a.get("target"), IDS["Owentank"])
                spells.append(a["spell"])
        self.assertTrue(spells, "the tank at 15 %: a Shield / Renew while running")
        self.assertFalse(set(spells) & BARS, spells)

    def test_the_healer_in_danger_itself_saves_itself_while_running(self):
        b = Back()
        b.p.walkers = {n: 7.0 for n in IDS}
        retreating(b)
        b.place(Owenheal={"hp": 14, "combat": True, "attackers": ["m0"]})
        spells = []
        for _ in range(4):
            res = b.round()
            a = act(res["Owenheal"])
            if a.get("do") == "cast":
                self.assertIsNone(a.get("target"), "on itself")
                spells.append(a["spell"])
        self.assertTrue(spells, "Desperate Prayer / Shield / Renew on itself")
        self.assertFalse(set(spells) & BARS, spells)

    def test_the_paladin_in_danger_saves_itself_and_walks_on(self):
        """Supervisor 2026-12-08: Owenlight died in the 09:17 retreat at 12 % while it only walked."""
        b = Back()
        b.p.walkers = {n: 7.0 for n in IDS}
        retreating(b)
        b.place(Owenlight={"hp": 14, "combat": True, "attackers": ["m0"]})
        got = [(by(r, "Owenlight"), act(r["Owenlight"]).get("do"), act(r["Owenlight"]).get("spell"))
               for r in (b.round() for _ in range(4))]
        self.assertEqual(got[0], ("Owenlight/self_save", "cast", SPELL["Owenlight"]["Divine Protection"]))
        self.assertIn("Owenlight/R_retreat/walk", [g[0] for g in got[1:]], "then the walk goes on")

    def test_in_a_retreat_the_paladin_saves_itself_even_with_nothing_on_it_now(self):
        """"撤退中（或者任何时候被打）": in the retreat its status need not show an attacker (a mob may have just turned)."""
        b = Back()
        b.p.walkers = {n: 7.0 for n in IDS}
        retreating(b)
        b.place(Owenlight={"hp": 14, "attackers": []})
        b.p.guards["Owenlight"].memory["hp_seen"] = []   # no fall seen and no attacker within 10 yd: only the retreat
        res = b.round()
        self.assertEqual((by(res, "Owenlight"), act(res["Owenlight"]).get("spell")),
                         ("Owenlight/self_save", SPELL["Owenlight"]["Divine Protection"]))

    def test_in_a_retreat_it_does_not_yield_to_the_healer_s_saves(self):
        """Follow-up review 4: in a retreat the rescue group never runs: its own save goes out even with Owenheal low."""
        b = Back()
        b.p.walkers = {n: 7.0 for n in IDS}
        retreating(b)
        b.place(Owenlight={"hp": 14, "combat": True, "attackers": ["m0"]},
                Owenheal={"hp": 10, "combat": True, "attackers": ["m1"]})
        m1 = next(m for m in b.p.mobs if m["id"] == "m1")
        m1.update(target={"id": IDS["Owenheal"], "name": "Owenheal"}, attacking="Owenheal")   # the rescue flag is on
        res = b.round()
        self.assertEqual((by(res, "Owenlight"), act(res["Owenlight"]).get("spell")),
                         ("Owenlight/self_save", SPELL["Owenlight"]["Divine Protection"]))

    def test_at_the_end_of_its_way_it_waits_and_says_so(self):
        """The rogue runs faster than the rest: it reaches its last point first and waits there."""
        b = Back()
        b.p.walkers = {n: 7.0 for n in IDS}
        b.p.walkers["Owenblade"] = 30.0
        b.place(Owentank={"combat": True, "attackers": ["m0"]})   # the fight goes on: the retreat too
        retreating(b)
        g = b.p.guards["Owenblade"]
        for _ in range(10):
            res = b.round()
            if g.memory["retreat_walk"]["done"]:
                break
        self.assertTrue(g.memory["retreat_walk"]["done"])
        self.assertEqual((res["Owenblade"]["action"], by(res, "Owenblade")), (None, "Owenblade/R_retreat/hold"))
        done = [x for x in b.lines("Owenblade") if x["retreat"] == "done"]
        self.assertEqual(len(done), 1)
        self.assertEqual(b.p.pipe.retreat.state, "retreat", "the others still run")


class StuckTo(unittest.TestCase):
    """Supervisor 2026-12-08 after the 17:42 death in Hillsbrad ("撤退时坦克卡住就改为朝治疗方向走"): a stuck leg of the
    tank's way back turns its walk toward Owenheal for the rest of the retreat; the others still skip the point."""

    def stuck(self, second=False):
        """A retreat with the tank and the paladin not moving (their walks are found stuck after 2 rounds); second:
        the second action of a round on for every guard (as decide/config.json has it)."""
        b = Back()
        b.p.settings = {n: {"second_action": True} for n in IDS} if second else {}
        b.p.settings.setdefault("Owentank", {})["retreat_stuck_to"] = True   # decide/config.json switch (default off)
        b.p.walkers = {n: 7.0 for n in IDS}
        b.p.walkers["Owentank"] = b.p.walkers["Owenlight"] = 0.0
        b.place(Owentank={"combat": True, "attackers": ["m0"]})
        retreating(b)
        return b

    def switched(self, b):
        g = b.p.guards["Owentank"]
        for _ in range(6):
            b.round()
            if g.memory["retreat_walk"].get("to"):
                return g
        raise AssertionError("no stuck_to")

    def test_switch_off_the_tank_skips_the_point_as_before(self):
        """Supervisor msg_1d63b9bd5104: retreat_stuck_to off (the default): the stuck leg is skipped, no stuck_to."""
        b = self.stuck()
        b.p.settings = {}
        for _ in range(6):
            b.round()
        got = [x for x in b.lines("Owentank")]
        self.assertIn("stuck_skip", [x["retreat"] for x in got])
        self.assertNotIn("stuck_to", [x["retreat"] for x in got])
        self.assertFalse([x for x in got if x.get("not_to")], "no member named while it is off")

    def test_switch_turned_off_mid_walk_back_to_its_own_way(self):
        b = self.stuck()
        g = self.switched(b)
        b.p.settings = {}
        b.p.walkers["Owentank"] = 7.0
        b.round()
        self.assertIsNone(g.memory["retreat_walk"]["to"])
        ends = [x for x in b.lines("Owentank") if x["retreat"] == "stuck_to_end"]
        self.assertEqual([x["why"] for x in ends], ["off"])

    def test_the_stuck_lines_say_why(self):
        """Review item 3: hp, attackers, debuffs, the last steps, how far the leg got in how long."""
        b = self.stuck()
        # a slow, not a root: a root (Frost Nova ...) holds the walk instead (shared.held, test_rooted.py)
        b.p.party["Owentank"]["auras"].append({"name": "Dazed", "type": "debuff", "remaining_sec": 4})
        self.switched(b)
        to = next(x for x in b.lines("Owentank") if x["retreat"] == "stuck_to")
        self.assertEqual((to["hp"], to["hit_by"], to["debuffs"]), (100, 1, ["Dazed"]))
        self.assertTrue(to["steps"] and all(s < 1.0 for s in to["steps"]), to)
        self.assertEqual(to["moved_yd"], 0.0)
        self.assertGreaterEqual(to["leg_s"], 2.0)
        skip = next(x for x in b.lines("Owenlight") if x["retreat"] == "stuck_skip")
        self.assertIn("debuffs", skip)
        self.assertNotIn("not_to", skip, "the paladin has no member to walk to")

    def test_with_the_second_action_on_one_switch_one_line(self):
        b = self.stuck(second=True)
        for _ in range(6):
            b.round()
        self.assertEqual([x["retreat"] for x in b.lines("Owentank")].count("stuck_to"), 1)

    def test_owenheal_not_read_for_a_round_the_walk_keeps_heading_for_it(self):
        """Review item 1: one round unread is no reason to go back to the stuck way; 3 s unread is."""
        b = self.stuck()
        g = self.switched(b)
        b.p.walkers["Owentank"] = 5.0                     # it follows Owenheal (7 yd a round): the retreat goes on
        b.p.party["Owenheal"] = {**b.p.party["Owenheal"], "ok": False}
        res = b.round()
        self.assertEqual(g.memory["retreat_walk"]["to"], "Owenheal")
        self.assertIsNone(res["Owentank"]["action"], "it waits")
        res = b.round()                                   # read again
        self.assertEqual(act(res["Owentank"]).get("why"), "retreat: stuck, to Owenheal")
        self.assertNotIn("stuck_to_end", [x["retreat"] for x in b.lines("Owentank")])
        for k in range(4):
            b.p.party["Owenheal"] = {**b.p.party["Owenheal"], "ok": False}
            b.round()
            if k < 2:
                self.assertEqual(g.memory["retreat_walk"]["to"], "Owenheal", "the count starts at this unread spell")
        self.assertEqual(b.p.pipe.retreat.state, "retreat")
        ends = [x for x in b.lines("Owentank") if x["retreat"] == "stuck_to_end"]
        self.assertEqual([x["why"] for x in ends], ["unread"])
        self.assertIsNone(g.memory["retreat_walk"]["to"])

    def test_a_new_retreat_starts_without_it(self):
        b = self.stuck()
        g = self.switched(b)
        b.p.walkers["Owentank"] = 5.0
        g.memory.pop("move_stuck", None)
        g.memory["retreat_walk"]["since"] = -1.0          # as if this were an older retreat
        res = b.round()
        self.assertIsNone(g.memory["retreat_walk"]["to"])
        self.assertRegex(act(res["Owentank"]).get("why") or "", r"^retreat \d+/\d+$")

    def test_it_arrives_once(self):
        b = self.stuck()
        self.switched(b)
        b.p.walkers["Owentank"], b.p.walkers["Owenheal"] = 30.0, 0.0
        for _ in range(4):
            b.round()
        arrived = [x for x in b.lines("Owentank") if x["retreat"] == "stuck_to_arrived"]
        self.assertEqual(len(arrived), 1)
        self.assertEqual(arrived[0]["member"], "Owenheal")
        hx, hy, _ = b.p.pos("Owenheal")                   # pushed 15 yd off, then it walks back: logged again
        b.p.set("Owentank", pos=(hx + 15, hy, 0), combat=True, attackers=["m0"])
        for _ in range(3):
            b.round()
        self.assertEqual(len([x for x in b.lines("Owentank") if x["retreat"] == "stuck_to_arrived"]), 2)

    def test_a_split_party_owenheal_300_yd_off_is_not_walked_to(self):
        """Review item 2: never a walk toward a member farther than STUCK_TO_MAX_YD."""
        b = Back()
        b.p.settings = {"Owentank": {"retreat_stuck_to": True}}
        b.p.walkers = {n: 7.0 for n in IDS}
        b.p.walkers["Owentank"] = b.p.walkers["Owenheal"] = 0.0
        b.place(Owentank={"combat": True, "attackers": ["m0"]})
        retreating(b)
        b.p.set("Owenheal", pos=(b.x - 300, 0, 0))
        for _ in range(5):
            b.round()
        skip = [x for x in b.lines("Owentank") if x["retreat"] == "stuck_skip"]
        self.assertTrue(skip)
        self.assertEqual(skip[0]["not_to"], {"member": "Owenheal", "why": "far"})
        self.assertNotIn("stuck_to", [x["retreat"] for x in b.lines("Owentank")])

    def test_stuck_target_whys(self):
        from decide.trees import shared as S
        pos = [0.0, 0.0, 0.0]

        def ctx(h, routes=("Owenheal",)):
            return types.SimpleNamespace(members={} if h is None else {"Owenheal": h}, my={"pos": pos, "map": 0},
                                         info={"retreat": {"routes": {n: [pos] for n in routes}}})
        ok = {"state": "alive", "pos": [50.0, 0.0, 0.0], "map": 0}
        cases = [(None, "missing"), ({**ok, "state": "dead"}, "dead"), ({**ok, "state": "ghost"}, "ghost"),
                 ({**ok, "state": "unreadable", "pos": None}, "unread"), ({**ok, "flying": True}, "flying"),
                 ({**ok, "transport": True}, "transport"), ({**ok, "map": 1}, "map"),
                 ({**ok, "state": "away", "pos": [250.0, 0.0, 0.0]}, "far")]
        for h, why in cases:
            self.assertEqual(S.stuck_target(ctx(h), "Owenheal"), (None, why), why)
        self.assertEqual(S.stuck_target(ctx(ok, routes=("Owentank",)), "Owenheal"), (None, "not_in_retreat"))
        self.assertEqual(S.stuck_target(ctx({**ok, "state": "away", "pos": [150.0, 0.0, 0.0]}), "Owenheal"),
                         ([150.0, 0.0, 0.0], None), "away by distance only: walked to")

    def test_a_stuck_tank_walks_toward_owenheal_the_paladin_skips_the_point(self):
        b = self.stuck()
        moves = []
        for _ in range(6):
            healer = list(b.p.pos("Owenheal"))   # where this round's record has it
            res = b.round()
            a = act(res["Owentank"])
            if a.get("do") == "move":
                moves.append((a["why"], a["pos"], healer))
        lines = b.lines("Owentank")
        to = [x for x in lines if x["retreat"] == "stuck_to"]
        self.assertEqual(len(to), 1, lines)
        self.assertEqual((to[0]["member"], to[0]["leg"]), ("Owenheal", 1))
        self.assertFalse([x for x in lines if x["retreat"] == "stuck_skip"], "the tank never skips")
        walks = [(p, h) for why, p, h in moves if why == "retreat: stuck, to Owenheal"]
        self.assertTrue(walks, moves)
        for p, h in walks:
            self.assertLess(math.dist(p[:2], h[:2]), 0.1, "to where Owenheal stands")
        self.assertGreaterEqual(len({tuple(p) for p, _ in walks}), 2, "re-sent as Owenheal walks on")
        light = [x["retreat"] for x in b.lines("Owenlight")]
        self.assertIn("stuck_skip", light)
        self.assertNotIn("stuck_to", light)

    def test_with_owenheal_dead_the_tank_skips_as_before(self):
        b = Back()
        b.p.settings = {"Owentank": {"retreat_stuck_to": True}}
        b.p.walkers = {n: 7.0 for n in IDS}
        b.p.walkers["Owentank"] = 0.0
        b.place(Owentank={"combat": True, "attackers": ["m0"]}, Owenheal={"alive": False})
        retreating(b)
        for _ in range(5):
            b.round()
        got = [x["retreat"] for x in b.lines("Owentank")]
        self.assertIn("stuck_skip", got)
        self.assertNotIn("stuck_to", got)

    def test_owenheal_flying_aboard_or_on_another_map_the_tank_skips_as_before(self):
        for key, value in (("flying", True), ("transport", {"on": True}), ("map", 1)):
            b = Back()
            b.p.settings = {"Owentank": {"retreat_stuck_to": True}}
            b.p.walkers = {n: 7.0 for n in IDS}
            b.p.walkers["Owentank"] = b.p.walkers["Owenheal"] = 0.0
            b.place(Owentank={"combat": True, "attackers": ["m0"]})
            b.p.party["Owenheal"][key] = value
            retreating(b)
            for _ in range(5):
                b.p.party["Owenheal"][key] = value
                b.round()
            got = [x["retreat"] for x in b.lines("Owentank")]
            self.assertIn("stuck_skip", got, key)
            self.assertNotIn("stuck_to", got, key)

    def test_owenheal_dies_meanwhile_back_to_its_own_way(self):
        b = self.stuck()
        g = b.p.guards["Owentank"]
        for _ in range(6):
            b.round()
            if g.memory["retreat_walk"].get("to"):
                break
        self.assertEqual(g.memory["retreat_walk"]["to"], "Owenheal")
        b.p.walkers["Owentank"] = 7.0
        b.p.set("Owenheal", alive=False)
        whys = [act(b.round()["Owentank"]).get("why") or "" for _ in range(3)]
        self.assertIsNone(g.memory["retreat_walk"]["to"])
        ends = [x for x in b.lines("Owentank") if x["retreat"] == "stuck_to_end"]
        self.assertEqual([x["member"] for x in ends], ["Owenheal"])
        self.assertTrue([w for w in whys if re.fullmatch(r"retreat \d+/\d+", w)], ("its own way again", whys))
        self.assertNotIn("retreat: stuck, to Owenheal", whys)

    def test_next_to_owenheal_it_stays(self):
        b = self.stuck()
        g = b.p.guards["Owentank"]
        for _ in range(6):
            b.round()
            if g.memory["retreat_walk"].get("to"):
                break
        hx, hy, _ = b.p.pos("Owenheal")
        b.p.set("Owentank", pos=(hx + 2, hy, 0), combat=True, attackers=["m0"])
        b.p.walkers["Owenheal"] = 0.0
        res = b.round()
        self.assertEqual((res["Owentank"]["action"], by(res, "Owentank")), (None, "Owentank/R_retreat/hold"))


if __name__ == "__main__":
    unittest.main()


class HoldFor(unittest.TestCase):
    """wow commander 2026-12-13 msg_a9c2fea8663b: common/retreat.py's hold_for (a member rooted / stunned and hit,
    not winnable yet): nobody walks on farther than 30 yd (HOLD_FOR_YD) from him; one farther walks back to 20 yd of
    him; the held one himself is not held back."""

    def test_the_others_wait_within_30_yd_and_one_farther_walks_back(self):
        from unittest import mock
        from common import retreat as R
        from decide.trees import shared as S
        b = Back()
        retreating(b)
        hp = [b.x - 4.0, 0.0, 0.0]                                  # Owenheal's place (OFF)

        def never(self, ts, *a, **k):
            self.hold_for = {"member": "Owenheal", "pos": hp, "since": 1000.0, "aura": "Web"}
            return None, None
        with mock.patch.object(R.Retreat, "_never_abandon", never):
            # all stand by him (within 5 yd): every next point of the way back is within 30 yd at first; after some
            # rounds the next point is farther: no walk for the four, Owenheal (not held back) walks on
            walks = {n: [] for n in OFF}
            for _ in range(2):
                res = b.round()
                for n in OFF:
                    a = act(res[n]) if res[n].get("action") else {}
                    if a.get("do") == "move":
                        walks[n].append(a["pos"])
            for n in ("Owentank", "Owenlight", "Owenblade", "Owenfrost"):
                self.assertTrue(all(math.dist(q[:2], hp[:2]) <= S.HOLD_FOR_YD + 0.01 for q in walks[n]),
                                (n, walks[n]))
            # one 50 yd off: walks back to 20 yd from him (its hold_back line; the move itself may be the one it is
            # on already: go() sends nothing new for about the same place)
            far = [hp[0] - 50.0, 0.0, 0.0]
            b.p.set("Owenblade", pos=tuple(far))
            for _ in range(2):                                      # the new place shows a round later
                b.round()
            back = [x for x in b.lines("Owenblade") if x["retreat"] == "hold_back"][0]
            self.assertEqual((back["member"], back["yd"]), ("Owenheal", 50.0))
            self.assertAlmostEqual(math.dist(back["to"][:2], hp[:2]), S.HOLD_BACK_YD, delta=0.5)

