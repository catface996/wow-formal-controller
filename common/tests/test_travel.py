"""Travelling, hold fire (common/travel.py, user 2026-12-06: "如果是在做任务，需要跑到目的地，但是经常会被怪物打断，
是否可以设置受到攻击的血量上限的检查，比如50%，只要没有低于50%且在运动中，就不发起攻击", agreed refinements: any attacked
member below 50 % -> all fight; 3 mobs or an elite -> fight; the healer only instants), with the fixes of
reviews/review-travel-hold-20261206.md. Run from the project root:
    python -m unittest discover -s common/tests -t ."""
import json
import tempfile
import unittest
from pathlib import Path

from common import config, runner
from common.pipeline import Pipeline
from common.tests.test_common import IDS, NAMES

RUN = 7.0   # yd a second: a run


def mem(name, pos, hp=100, attackers=(), target=None, state="alive", map_=0, flying=False, seen=()):
    """attackers: the mob ids on it; seen: the ones somebody's look shows (seen: true), the others only its own status
    lists (seen: false), as collector/record.py attackers_of writes them."""
    if state == "unreadable":
        return {"server": "wow_x", "id": IDS[name], "ok": False, "error": "timeout", "pos": None, "hp": None,
                "power": None, "alive": None, "life": None, "combat": None, "attacked": None, "attackers": [],
                "map": None}
    att = [{"id": a, "name": "Mob " + a, "seen": a in seen} for a in attackers]
    alive = state == "alive"
    return {"server": "wow_x", "id": IDS[name], "ok": True, "error": None,
            "pos": [float(v) for v in pos] if pos is not None else None, "map": map_,
            "hp": {"cur": hp, "max": 100, "pct": hp}, "power": {"type": "mana", "cur": 90, "max": 100, "pct": 90},
            "alive": alive, "life": "alive" if alive else state, "combat": bool(att), "attacked": bool(att),
            "attackers": att, "target": {"id": target, "name": "Mob " + target} if target else None,
            "flying": flying}


class Party:
    """Records `poll` seconds apart through a real module-2 pipeline; everybody stands at x (the party walks along +x).
    Per member: hp, attackers, target, state (alive / dead / unreadable), map (where it is not on self.map), combat
    (where it is not bool(attackers)); the main's position can be withheld. An attacker in self.mobs is seen: true,
    any other one seen: false; far: attackers seen only from beyond range_yd (seen: true, not in the record's mobs)."""

    def __init__(self, poll=1.0, **cfg):
        self.pipe = Pipeline({**config.defaults(), **cfg})
        self.poll = poll
        self.ts, self.seq, self.x, self.map = 1000.0, 0, 0.0, 0
        self.hp, self.att, self.target, self.state, self.mobs = {}, {}, {}, {}, []
        self.maps, self.combat = {}, {}
        self.no_pos, self.flying, self.far = set(), set(), set()
        self.log = []

    def round(self, step=0.0):
        """`step` yd a second (so poll * step a record)."""
        self.x += step * self.poll
        self.seq += 1
        seen = {m["id"] for m in self.mobs} | self.far
        members = {n: mem(n, None if n in self.no_pos else (self.x, 0, 0), self.hp.get(n, 100), self.att.get(n, ()),
                          self.target.get(n), self.state.get(n, "alive"), self.maps.get(n, self.map), n in self.flying,
                          seen=seen) for n in NAMES}
        for n, c in self.combat.items():
            if members[n]["ok"]:
                members[n]["combat"] = c
        rec = {"schema": 1, "seq": self.seq, "ts": self.ts, "pid": 1, "poll_s": self.poll, "members": members,
               "mobs": list(self.mobs)}
        res = self.pipe.process(rec, self.ts)
        self.ts += self.poll
        self.log += res["travel_changes"]
        outs = res["outputs"]
        for o in outs.values():
            assert o["travel"] == outs["Owentank"]["travel"]  # one judgement, the same for all five
        return outs["Owentank"]["travel"]

    def walk(self, rounds, step=RUN):
        for _ in range(rounds):
            t = self.round(step)
        return t

    def attacked(self, name, *mobs, rank="normal", seen=True, seen_by=NAMES):
        """mobs on `name`, the only ones in the record (seen_by: the members whose look shows them; seen False:
        nobody's, only its status lists them)."""
        self.att[name] = mobs
        self.mobs = [self.mob(m, rank, seen_by) for m in mobs] if seen else []

    def mob(self, mid, rank="normal", seen_by=NAMES):
        return {"id": mid, "name": "Mob " + mid, "rank": rank, "reaction": "hostile", "pos": [self.x, 1.0, 0.0],
                "seen_by": {n: 1.0 for n in seen_by}}

    def calm(self):
        self.att, self.mobs = {}, []


def held(**cfg):
    """The party walked 4 s, then a mob hits the tank while it walks on: the hold."""
    p = Party(**cfg)
    t = p.walk(4)
    assert t["state"] == "travelling", t
    p.attacked("Owentank", "m1")
    return p, p.round(RUN)


class Hold(unittest.TestCase):
    def test_attacked_while_travelling_nobody_fights_back(self):
        p, t = held()
        self.assertEqual((t["hold"], t["state"], t["attackers"]), (True, "hold", 1))
        self.assertIn("Owentank attacked while travelling", t["why"])
        self.assertEqual([x["travel"] for x in p.log], ["hold"])
        self.assertEqual((p.log[0]["mobs"], p.log[0]["main"]), (["Mob m1"], "Owentank"))
        p.attacked("Owentank", "m1", "m2")
        for _ in range(5):
            self.assertTrue(p.round(RUN)["hold"], "2 mobs, full hp, walking on")

    def test_dazed_is_still_walking(self):
        """Classic Dazed: a run at half speed (~3.5 yd/s)."""
        p, _t = held()
        for _ in range(5):
            self.assertTrue(p.round(3.5)["hold"])

    def test_a_low_member_who_is_not_attacked_changes_nothing(self):
        p, _t = held()
        p.hp["Owenfrost"] = 30
        self.assertTrue(p.round(RUN)["hold"])

    def test_a_fight_that_begins_while_standing_is_fought(self):
        p = Party()
        p.walk(4)
        p.walk(4, step=0.0)                     # arrived
        p.attacked("Owentank", "m1")
        t = p.round()
        self.assertEqual((t["hold"], t["state"]), (False, "fight"))
        self.assertEqual([(x["travel"], x["why"]) for x in p.log], [("fight", "Owentank had stopped (0.0 yd/s): fought")],
                         "no hold; the line says why")
        for _ in range(3):
            self.assertFalse(p.round(RUN)["hold"], "a walk inside a fight does not start a hold")
        self.assertEqual(len(p.log), 1)

    def test_a_fight_from_idle_logs_nothing(self):
        p = Party()
        p.walk(10, step=0.0)
        p.attacked("Owentank", "m1")
        self.assertEqual(p.round()["state"], "fight")
        self.assertEqual(p.log, [], "no walk before it: nothing to explain")

    def test_a_slow_poll_still_holds(self):
        """Review item 4: the speed window follows poll_s (a 2.5 s window never saw two 3 s readings)."""
        for poll in (2.0, 3.0, 5.0):
            p = Party(poll=poll)
            p.walk(4)
            p.attacked("Owentank", "m1")
            t = p.round(RUN)
            self.assertTrue(t["hold"], (poll, t))
            self.assertTrue(p.round(RUN)["hold"], poll)

    def test_the_main_unread_a_round_or_two_keeps_the_hold(self):
        p, _t = held()
        p.no_pos.add("Owentank")
        self.assertTrue(p.walk(2)["hold"])
        p.no_pos.clear()
        self.assertTrue(p.round(RUN)["hold"])


class NoHold(unittest.TestCase):
    """Review items 1, 3, 10, 12: a fight that is no travel."""

    def test_the_main_attacks_one_of_them(self):
        """The agent walked the tank to a quest mob or gave it an attack order: its own target is on the party."""
        p = Party()
        p.walk(4)
        p.attacked("Owentank", "m1")
        p.target["Owentank"] = "m1"
        t = p.round(RUN)
        self.assertEqual((t["hold"], t["state"]), (False, "fight"))
        self.assertIn("Owentank attacks Mob m1", t["why"])
        self.assertEqual([(x["travel"], x["why"], x["mobs"], x["step_yd_s"]) for x in p.log],
                         [("fight", t["why"], ["Mob m1"], RUN)], "a fight on the way, not held: one line with its why")
        p.walk(3)
        self.assertEqual(len(p.log), 1, "logged once, when it began")

    def test_the_main_stopped_a_second_before(self):
        """Review item 3: 1-4 s after the stop it used to hold 4-1 rounds ("0.0 yd/s")."""
        for still in (1, 2, 3):
            p = Party()
            p.walk(4)
            p.walk(still, step=0.0)
            p.attacked("Owentank", "m1")
            t = p.round()
            self.assertEqual((t["hold"], t["state"]), (False, "fight"), still)

    def test_an_unknown_map_counts_as_an_instance(self):
        p = Party()
        p.walk(4)
        p.map = None
        p.attacked("Owentank", "m1")
        self.assertFalse(p.round(RUN)["hold"])

    def test_a_flight_path_is_no_walk(self):
        p = Party()
        p.flying.add("Owentank")
        self.assertEqual(p.walk(4, step=20.0)["state"], "idle")
        p.flying.clear()
        p.attacked("Owentank", "m1")
        self.assertFalse(p.round()["hold"], "landed and hit before it walked")


class Release(unittest.TestCase):
    def test_an_attacked_member_below_50_and_it_stays_released(self):
        p, _t = held()
        p.attacked("Owenheal", "m1")
        p.hp["Owenheal"] = 45
        t = p.round(RUN)
        self.assertEqual((t["hold"], t["state"]), (False, "released"))
        self.assertEqual(t["why"], "Owenheal below 50 %")
        self.assertEqual((p.log[-1]["travel"], p.log[-1]["low"], p.log[-1]["main"]),
                         ("release", {"Owenheal": 45}, "Owentank"))
        p.hp["Owenheal"] = 90
        for _ in range(3):
            self.assertFalse(p.round(RUN)["hold"], "no flip-flop: fought until the fight is over")

    def test_an_attacked_member_with_an_unknown_hp(self):
        p, _t = held()
        p.hp["Owentank"] = None
        t = p.round(RUN)
        self.assertEqual((t["hold"], t["why"]), (False, "Owentank hp unknown"))

    def test_three_mobs(self):
        p, _t = held()
        p.attacked("Owentank", "m1", "m2", "m3")
        t = p.round(RUN)
        self.assertEqual((t["hold"], t["why"]), (False, "3 mobs on the party (fight at 3)"))

    def test_an_elite_one_line_not_two(self):
        """Review item 13: released in its first round -> one release line (held_s 0) that names why it began."""
        p = Party()
        p.walk(4)
        p.attacked("Owentank", "e1", rank="elite")
        t = p.round(RUN)
        self.assertEqual((t["hold"], t["state"], t["why"]), (False, "released", "elite: Mob e1 (elite)"))
        self.assertEqual([(x["travel"], x["held_s"]) for x in p.log], [("release", 0.0)])
        self.assertIn("attacked while travelling", p.log[0]["hold_why"])

    def test_an_attacker_nobody_sees(self):
        """Review item 10: only in a status (behind a wall): its rank is unknown."""
        p = Party()
        p.walk(4)
        p.attacked("Owentank", "x9", seen=False)
        t = p.round(RUN)
        self.assertEqual((t["hold"], t["why"]), (False, "not seen, rank unknown: Mob x9"))

    def test_a_member_dies(self):
        """Review item 5: the rogue goes from 55 % to dead in one round; it used to hold on and log "outran"."""
        p, _t = held()
        p.attacked("Owenblade", "m1")
        p.hp["Owenblade"] = 55
        self.assertTrue(p.round(RUN)["hold"])
        p.state["Owenblade"] = "dead"
        p.attacked("Owentank", "m1")
        t = p.round(RUN)
        self.assertEqual((t["hold"], t["why"]), (False, "Owenblade dead"))

    def test_a_member_unreadable_one_round_is_no_reason_three_s_is(self):
        p, _t = held()
        p.state["Owenfrost"] = "unreadable"
        self.assertTrue(p.round(RUN)["hold"], "one busy round")
        self.assertTrue(p.round(RUN)["hold"])
        self.assertTrue(p.round(RUN)["hold"])
        t = p.round(RUN)
        self.assertEqual((t["hold"], t["why"]), (False, "Owenfrost unreadable"))

    def test_the_main_dies(self):
        p, _t = held()
        p.state["Owentank"] = "dead"
        t = p.round(RUN)
        self.assertFalse(t["hold"])
        self.assertIn("Owentank dead", t["why"])

    def test_the_main_turns_on_one_of_them(self):
        p, _t = held()
        p.target["Owentank"] = "m1"
        t = p.round(RUN)
        self.assertEqual((t["hold"], t["why"]), (False, "Owentank attacks Mob m1"))

    def test_the_main_unread_too_long(self):
        p, _t = held()
        p.no_pos.add("Owentank")
        rounds = 0
        while p.round(RUN)["hold"]:
            rounds += 1
            self.assertLess(rounds, 10)
        self.assertIn("position unknown", p.log[-1]["why"])
        self.assertEqual(rounds, 6)

    def test_a_short_pause_keeps_the_hold_a_stop_ends_it(self):
        """A pause between two move_to of the agent is not the end of the walk; standing > 3 s is."""
        p, _t = held()
        p.walk(2, step=0.0)
        self.assertTrue(p.walk(3)["hold"], "2 s still, then on")
        rounds = 0
        while p.round()["hold"]:
            rounds += 1
            self.assertLess(rounds, 10)
        self.assertEqual(p.pipe.travel.state, "released")
        self.assertIn("Owentank stopped", p.log[-1]["why"])
        self.assertEqual(rounds, 4, "the speed over 2 s falls below 1.5 yd/s a round after the stop, then 3 s")

    def test_max_attackers_1_turns_it_off(self):
        p = Party(travel_max_attackers=1)
        p.walk(4)
        p.attacked("Owentank", "m1")
        self.assertFalse(p.round(RUN)["hold"])

    def test_not_in_an_instance(self):
        """cmangos turns the leash off in dungeons: running never sheds the mobs there (user asked 2026-12-06 "如果在
        副本中，要多远的距离，才能脱离怪物的攻击")."""
        for inside, want in ((0, False), (1, True)):
            p = Party(travel_hold_in_instances=inside)
            p.map = 36                                   # the Deadmines
            p.walk(4)
            p.attacked("Owentank", "m1")
            t = p.round(RUN)
            self.assertEqual(t["hold"], want, inside)
            if not want:
                self.assertEqual(t["state"], "fight")
                self.assertIn("instance", t["why"])

    def test_no_main(self):
        p, _t = held()
        p.pipe.travel.step({"members": {}, "party": {}}, {"members": {}, "mobs": []}, None, p.ts, p.pipe.cfg)
        self.assertEqual(p.pipe.travel.state, "released")


class SameMap(unittest.TestCase):
    """Supervisor msg_7bcc777453c9 item 4 ("赶路不还手也只按同一张地图算 ... 规则要统一"): the hold counts what is on the
    main's map by the retreat's rule (common/samemap.py). The tank (the main) and the paladin walk on map 0; the
    other three are on map 33 (Shadowfang Keep: 2026-12-08 10:51 the helmsman walked the tank out while they fought
    inside)."""
    INSIDE = ("Owenheal", "Owenfrost", "Owenblade")

    def party(self):
        p = Party()
        p.maps = {n: 33 for n in self.INSIDE}
        t = p.walk(4)
        self.assertEqual(t["state"], "travelling")
        return p

    def test_a_fight_on_another_map_is_no_fight_of_this_walk(self):
        """Before: the three inside in combat made a fight of the tank's walk on map 0 (a hold, released at once by
        their 3 mobs; with 1 or 2 normal ones the three would have held fire inside)."""
        p = self.party()
        p.att = {n: (f"w{k}",) for k, n in enumerate(self.INSIDE)}
        p.mobs = [p.mob(f"w{k}", seen_by=self.INSIDE) for k in range(3)]
        for _ in range(3):
            t = p.round(RUN)
            self.assertEqual((t["hold"], t["state"], t["attackers"]), (False, "travelling", 0))
        self.assertEqual(p.log, [])

    def test_a_member_fighting_on_another_map_releases_the_hold(self):
        """The hold makes all five hold fire: the tank hit on map 0 must not leave Owenheal defenceless inside (before:
        one mob each, 2 < 3, held). The same with his map unknown (not on the main's map), and attacked there before his
        own combat flag shows it."""
        for where, shown, combat in ((33, "map 33", None), (None, "map unknown", None), (33, "map 33", False)):
            p = self.party()
            p.maps["Owenheal"] = where
            if combat is not None:
                p.combat = {"Owenheal": combat}
            p.att = {"Owentank": ("m1",), "Owenheal": ("x1",)}
            p.mobs = [p.mob("m1", seen_by=("Owentank",)), p.mob("x1", seen_by=("Owenheal",))]
            t = p.round(RUN)
            self.assertEqual((t["hold"], t["state"], t["why"]), (False, "released", f"Owenheal fights on {shown}"),
                             (where, combat))
            self.assertEqual([(x["travel"], x["attackers"], x["held_s"], x["why"]) for x in p.log],
                             [("release", 1, 0.0, f"Owenheal fights on {shown}")],
                             "the log line says who and on which map (Supervisor msg_9e5b77e04755)")
            self.assertIn("attacked while travelling", p.log[0]["hold_why"])

    def test_a_member_pulled_into_a_fight_on_another_map_during_the_hold(self):
        """Review review-common-same-map-20261208 item 1: the likelier order, the hold already running on map 0 when
        Owenheal is pulled into a fight inside: attacked there, or in combat with no attacker in the record yet."""
        for shape in ("attacked", "combat"):
            p = self.party()
            p.att = {"Owentank": ("m1",)}
            p.mobs = [p.mob("m1", seen_by=("Owentank",))]
            for _ in range(2):
                self.assertTrue(p.round(RUN)["hold"], shape)
            if shape == "attacked":
                p.att["Owenheal"] = ("x1",)
                p.mobs.append(p.mob("x1", seen_by=("Owenheal",)))
                p.combat = {"Owenheal": False}
            else:
                p.combat = {"Owenheal": True}
            t = p.round(RUN)
            self.assertEqual((t["hold"], t["state"], t["why"]), (False, "released", "Owenheal fights on map 33"), shape)
            self.assertEqual([x["travel"] for x in p.log], ["hold", "release"], shape)

    def test_on_the_mains_map_combat_alone_or_an_attacker_alone_is_a_fight(self):
        """The fight's signs on the main's map, each one alone: the paladin in combat with no attacker in the record,
        or the tank attacked before its own combat flag shows it. Either one makes a fight of the walk (a hold)."""
        for sign in ("combat", "attacker"):
            p = self.party()
            if sign == "combat":
                p.combat = {"Owenlight": True}
            else:
                p.att = {"Owentank": ("m1",)}
                p.mobs = [p.mob("m1", seen_by=("Owentank",))]
                p.combat = {"Owentank": False}
            t = p.round(RUN)
            self.assertEqual((t["hold"], t["state"], t["attackers"]), (True, "hold", 0 if sign == "combat" else 1),
                             sign)

    def test_mobs_inside_still_naming_the_tank_do_not_count(self):
        """The tank walked out with mobs on it; the three inside still see them target it (not in combat themselves):
        the record lists them on the tank. Before: 3 mobs, or an elite -> released."""
        for rank, more in (("normal", ("w1", "w2")), ("elite", ("e1",))):
            p = self.party()
            p.att = {"Owentank": ("m1",) + more}
            p.mobs = [p.mob("m1", seen_by=("Owentank",))] + [p.mob(m, rank, seen_by=self.INSIDE) for m in more]
            for _ in range(3):
                t = p.round(RUN)
                self.assertEqual((t["hold"], t["attackers"]), (True, 1), (rank, t))
            self.assertEqual([(x["travel"], x["attackers"], x["mobs"]) for x in p.log], [("hold", 1, ["Mob m1"])])

    def test_a_low_member_hit_only_from_another_map_is_not_attacked(self):
        """The paladin at 40 % next to the tank; its only attacker is a mob inside, still naming it (seen by the three
        there): no attacked member below 50 % on map 0. Before: released."""
        p = self.party()
        p.att = {"Owentank": ("m1",), "Owenlight": ("z",)}
        p.mobs = [p.mob("m1", seen_by=("Owentank",)), p.mob("z", seen_by=self.INSIDE)]
        p.combat = {"Owenlight": False}
        p.hp["Owenlight"] = 40
        for _ in range(3):
            self.assertTrue(p.round(RUN)["hold"], p.log)
        p.mobs[1]["seen_by"] = {"Owenlight": 1.0}     # the same mob on map 0: he is attacked, below 50 %
        t = p.round(RUN)
        self.assertEqual((t["hold"], t["why"]), (False, "Owenlight below 50 %"))

    def test_an_attacker_seen_only_from_beyond_range_yd_does_not_count(self):
        """Follow-up review item 1: seen: true but not in the record's mobs (beyond range_yd, 100 yd, of everyone who
        sees it): its viewers and map unknown. Before: "not seen, rank unknown" -> released. Seen: false (only a
        status lists it) on a member on the main's map still releases it (Release.test_an_attacker_nobody_sees)."""
        p = self.party()
        p.att = {"Owentank": ("m1", "f1")}
        p.mobs, p.far = [p.mob("m1", seen_by=("Owentank",))], {"f1"}
        for _ in range(3):
            t = p.round(RUN)
            self.assertEqual((t["hold"], t["attackers"]), (True, 1), t)

    def test_the_mains_map_unknown_everything_counts(self):
        """Its status lost in the hold: no filter, as in the retreat (the hold only starts on a known continent)."""
        p, _t = held()
        p.maps = {"Owentank": None, "Owenheal": 33}
        p.att = {"Owentank": ("m1", "w1", "w2")}
        p.mobs = [p.mob("m1"), p.mob("w1", seen_by=("Owenheal",)), p.mob("w2", seen_by=("Owenheal",))]
        t = p.round(RUN)
        self.assertEqual((t["hold"], t["why"]), (False, "3 mobs on the party (fight at 3)"))


class End(unittest.TestCase):
    def test_outran_them_then_the_next_fight_on_the_way_holds_again(self):
        p, _t = held()
        p.walk(2)
        p.calm()
        t = p.walk(3)
        self.assertEqual((t["hold"], t["state"]), (False, "travelling"), "3 s calm: the fight is over")
        end = p.log[-1]
        self.assertEqual((end["travel"], end["how"], end["held_s"], end["main"]), ("end", "outran", 2.0, "Owentank"),
                         "held while hit (2 s), not counting the 3 s of calm (review item 13)")
        p.attacked("Owentank", "m4")
        self.assertTrue(p.round(RUN)["hold"])

    def test_fought_then_over(self):
        p, _t = held()
        p.hp["Owentank"] = 40
        p.round(RUN)
        p.calm()
        p.walk(4, step=0.0)
        end = p.log[-1]
        self.assertEqual((end["travel"], end["how"], end["held_s"], end["released"]),
                         ("end", "fought", 1.0, "Owentank below 50 %"))
        self.assertEqual(p.pipe.travel.state, "idle")


class Logged(unittest.TestCase):
    def test_changes_go_to_common_jsonl(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "config.json").write_text(json.dumps({}), encoding="utf-8")
        c = runner.Common(tmp / "config.json", tmp / "snapshot.json", tmp / "guards", tmp / "logs",
                          clock=lambda: 0.0, sleep=lambda s: None, out=lambda s: None)
        for i in range(6):
            ms = {n: mem(n, (i * RUN, 0, 0), attackers=("m1",) if i == 5 and n == "Owentank" else (), seen=("m1",))
                  for n in NAMES}
            mobs = [{"id": "m1", "name": "Mob m1", "rank": "normal", "reaction": "hostile", "pos": [35.0, 1.0, 0.0],
                     "seen_by": {"Owentank": 1.0}}]
            c.step({"schema": 1, "seq": i, "ts": 1000.0 + i, "pid": 1, "poll_s": 1, "members": ms, "mobs": mobs})
        lines = [json.loads(x) for x in (tmp / "logs" / "common.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([x["travel"] for x in lines if "travel" in x], ["hold"])
        guard = json.loads((tmp / "guards" / "Owenblade.json").read_text(encoding="utf-8"))
        self.assertTrue(guard["travel"]["hold"])


if __name__ == "__main__":
    unittest.main()
