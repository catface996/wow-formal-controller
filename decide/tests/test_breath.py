"""Under water (user 2026-12-05: "guard中，增加是否在水下的监控，如果是，并且快要溺水死亡，主动浮出水面，否则，不做操作，
无法呼吸时，从正常提示，到重要提示，到警告，三阶段输出日志"): decide/trees/breath.py, the first node of all five trees; and the
drowning fixes W1-W3 of 2026-12-09 (Supervisor msg_9405d7109706; incident 2026-12-09 12:09 UTC Hillsbrad).
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import unittest

from decide.tests.party import BUFFS, Party, act, mob
from decide.trees import TREES, breath

HEAL, FROST, TANK = "Owenheal", "Owenfrost", "Owentank"


def under(p, name, left, state="draining", pos=None, max_s=60, age=0.2, swimming=True, **kw):
    """`name` with this breath bar (left = remaining_sec as the status read it, age = status_age_s)."""
    if pos is not None or kw:
        p.set(name, **({"pos": pos} if pos is not None else {}), **kw)
    m = p.party[name]
    m["swimming"] = swimming
    m["breath"] = None if left is None else {"remaining_sec": left, "max_sec": max_s, "state": state}
    m["status_age_s"] = age


def on_land(p, name, pos=None, age=0.2):
    """`name` out of the water (its status says swimming false)."""
    if pos is not None:
        p.set(name, pos=pos)
    p.party[name].update(swimming=False, breath=None, status_age_s=age)


def lines(p, name):
    path = p.tmp / "logs" / f"decide_{name}.jsonl"
    if not path.exists():
        return []
    return [r for r in (json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()) if "breath" in r]


def events(p, name):
    return [r["breath"] for r in lines(p, name)]


def case(d):
    """The A_breath row that decided (<Member>/A_breath/<case>), or None when another node did."""
    parts = (d["by"] or "").split("/")
    return parts[2] if len(parts) > 2 and parts[1] == "A_breath" else None


def tools(p, name, since=0):
    """The tools the game was asked to run for `name` (spellbook / events reads left out), from call `since` on."""
    return [c[1] for c in p.games[name].acts()[since:]]


def buffed(name):
    """Every buff the healer / mage would cast out of combat already on (so their out-of-combat rounds only follow)."""
    return list(BUFFS[name]) + ["Power Word: Fortitude", "Arcane Intellect"] + \
        {HEAL: ["Inner Fire"], FROST: ["Frost Armor"]}.get(name, [])


def surface_start(t, p, name, left, pos, **kw):
    """The first surfacing round: stop_follow (W1), then the first way up the next round; -> that move."""
    under(p, name, left, pos=pos, **kw)
    d = p.round()[name]
    t.assertEqual((case(d), act(d).get("do")), ("unfollow", "stop_follow"))
    under(p, name, left - 1, pos=pos, **kw)
    d = p.round()[name]
    t.assertEqual((case(d), act(d).get("do")), ("surface_first", "move"))
    return act(d)


class Stages(unittest.TestCase):
    def setUp(self):
        self.p = Party(who=(HEAL,))
        self.p.walked(HEAL, [(0, 0, 0), (5, 0, 0)])

    def test_three_stages_once_each_and_nothing_done_before_the_warning(self):
        p = self.p
        for left in (58, 50, 40, 31, 30, 26, 22, 21):
            under(p, HEAL, left, pos=(0, 0, -12 + left / 10.0))   # it moves: not stuck (W3)
            d = p.round()[HEAL]
            self.assertIsNone(case(d), f"{left} s left: the tree decides as usual")
        self.assertEqual(events(p, HEAL), ["notice", "important"])
        notice, important = lines(p, HEAL)
        self.assertEqual((notice["level"], notice["stage"], notice["left_s"], notice["max_s"]), ("提示", 1, 57.8, 60))
        self.assertEqual((important["level"], important["from"], important["left_s"]), ("重要", 1, 29.8))
        under(p, HEAL, 20, pos=(0, 0, -12))                  # 19.8 s once the status age is counted: warning
        d = p.round()[HEAL]
        self.assertEqual(events(p, HEAL)[2:], ["warning", "unfollow"])
        warning = lines(p, HEAL)[2]
        self.assertEqual((warning["level"], warning["stage"], warning["from"], warning["at"]), ("警告", 3, 2, [0.0, 0.0, -12.0]))
        self.assertEqual((case(d), act(d)["do"]), ("unfollow", "stop_follow"))
        under(p, HEAL, 19, pos=(0, 0, -12))
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["do"]), ("surface_first", "move"))
        self.assertEqual(events(p, HEAL)[4:], ["surface"])

    def test_the_warning_repeats_every_5_s_while_it_still_cannot_breathe(self):
        p = self.p
        for k in range(11):
            under(p, HEAL, 18 - k, pos=(0, 0, -40 + 3 * k))  # rises 3 yd a round
            p.round()
        warns = [r for r in lines(p, HEAL) if r["breath"] == "warning"]
        self.assertEqual(len(warns), 3)                     # at 0, 5 and 10 s
        self.assertTrue(warns[1]["again"])
        self.assertEqual(warns[2]["risen_yd"], 27.0)        # from the first move (round 1, the stop_follow before it)
        self.assertEqual(warns[2]["how"], "up")

    def test_breathing_again_ends_the_episode_and_the_tree_decides(self):
        p = self.p
        surface_start(self, p, HEAL, 15, (0, 0, -10))
        under(p, HEAL, 13, pos=(0, 0, -4))
        p.round()
        under(p, HEAL, 20, state="recovering", pos=(0, 0, 0.5))
        d = p.round()[HEAL]
        self.assertIsNone(case(d))
        ok = lines(p, HEAL)[-1]
        self.assertEqual(ok["breath"], "ok")
        self.assertEqual((ok["surfaced"], ok["risen_yd"], ok["low_s"], ok["sends"], ok["how"], ok["early"]),
                         (True, 10.5, 12.8, 1, "up", False))
        under(p, HEAL, None, pos=(0, 0, 0.5))               # the bar is gone: nothing more is logged
        p.round()
        self.assertEqual(lines(p, HEAL)[-1]["breath"], "ok")

    def test_out_of_water_nothing_is_logged(self):
        p = self.p
        for _ in range(3):
            under(p, HEAL, None)
            p.round()
        self.assertEqual(lines(p, HEAL), [])

    def test_a_longer_bar_takes_it_back_to_a_lower_stage(self):
        p = self.p
        under(p, HEAL, 15, pos=(0, 0, -10))
        self.assertEqual(case(p.round()[HEAL]), "unfollow")
        under(p, HEAL, 170, max_s=180)                      # a potion of Underwater Breathing
        d = p.round()[HEAL]
        self.assertIsNone(case(d))
        last = lines(p, HEAL)[-1]
        self.assertEqual((last["breath"], last["level"], last["from"]), ("notice", "提示", 3))
        under(p, HEAL, 15)                                  # down to 15 s again: it starts over with the stop_follow
        self.assertEqual(case(p.round()[HEAL]), "unfollow")


class StatusAge(unittest.TestCase):
    def setUp(self):
        self.p = Party(who=(HEAL,))

    def test_an_old_status_counts_down(self):
        under(self.p, HEAL, 22, pos=(0, 0, -10), age=3.0)   # read 3 s ago: 19 s left now
        d = self.p.round()[HEAL]
        self.assertEqual(case(d), "unfollow")
        self.assertEqual(lines(self.p, HEAL)[0]["left_s"], 19.0)

    def test_a_stale_status_is_not_used(self):
        under(self.p, HEAL, 5, pos=(0, 0, -10), age=breath.STALE_S + 1)
        d = self.p.round()[HEAL]
        self.assertIsNone(case(d))
        self.assertEqual(lines(self.p, HEAL), [])

    def test_recovering_is_not_counted_down(self):
        under(self.p, HEAL, 25, state="recovering", pos=(0, 0, 0), age=5.0)
        self.p.round()
        self.assertEqual(lines(self.p, HEAL), [])


class Surfacing(unittest.TestCase):
    def setUp(self):
        self.p = Party(who=(HEAL,))

    def test_straight_up_then_hold_then_send_again_every_3_s(self):
        p = self.p
        a = surface_start(self, p, HEAL, 18, (10, 20, -15))
        self.assertEqual(a["pos"], [10.0, 20.0, 15.0])                 # its own x, y, z + 30
        self.assertEqual(p.games[HEAL].acts()[-1][1:], ("move_to", {"x": 10.0, "y": 20.0, "z": 15.0}))
        for z in (-12, -9):                                            # rising: the rounds between hold
            under(p, HEAL, 16, pos=(10, 20, z))
            d = p.round()[HEAL]
            self.assertIsNone(d["action"])
            self.assertEqual(d["by"], "Owenheal/A_breath/surface_wait")
        under(p, HEAL, 14, pos=(10, 20, -6))
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"]), ("surface_on", [10.0, 20.0, 24.0]))   # 3 s on: from where it is
        self.assertEqual(events(p, HEAL), ["warning", "unfollow", "surface"])  # the same way: no new surface line

    def test_no_rise_switches_to_the_last_point_with_air_then_back_up(self):
        p = self.p
        under(p, HEAL, None, pos=(30, 0, 1))                           # at the surface: air
        p.round()
        self.assertEqual(surface_start(self, p, HEAL, 15, (10, 0, -15))["pos"], [10.0, 0.0, 15.0])
        for _ in range(2):
            under(p, HEAL, 13, pos=(10, 0, -15))                       # a ceiling: it does not rise
            p.round()
        under(p, HEAL, 11, pos=(10, 0, -15))
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"]), ("surface_stalled", [30.0, 0.0, 1.0]))   # where it last breathed
        sw = lines(p, HEAL)[-1]
        self.assertEqual((sw["breath"], sw["how"], sw["why"], sw["progress_yd"]), ("surface", "air", "no_progress", 0.0))
        for _ in range(2):
            under(p, HEAL, 9, pos=(10, 0, -15))
            p.round()
        under(p, HEAL, 7, pos=(10, 0, -15))                            # stuck on that way too; no shore point
        d = p.round()[HEAL]
        self.assertEqual(act(d)["pos"], [10.0, 0.0, 15.0])
        self.assertEqual((lines(p, HEAL)[-1]["how"], lines(p, HEAL)[-1]["skipped"]), ("up", {"shore": "none"}))

    def test_a_refused_move_tries_the_other_way_next_round(self):
        p = self.p
        under(p, HEAL, None, pos=(30, 0, 1))
        p.round()
        under(p, HEAL, 15, pos=(10, 0, -15))
        self.assertEqual(act(p.round()[HEAL])["do"], "stop_follow")
        p.games[HEAL].fail["move_to"] = "ERR move: not started — no route"
        under(p, HEAL, 14, pos=(10, 0, -15))
        d = p.round()[HEAL]
        self.assertEqual(case(d), "surface_first")
        self.assertFalse(d["result"]["ok"])
        p.games[HEAL].fail.clear()
        under(p, HEAL, 13, pos=(10, 0, -15))
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"]), ("surface_refused", [30.0, 0.0, 1.0]))
        sw = lines(p, HEAL)[-1]
        self.assertEqual((sw["how"], sw["why"]), ("air", "refused"))
        self.assertIn("no route", sw["error"])

    def test_an_old_status_gives_no_verdict(self):
        """Status every 3 s: a reading from before the swim may still say "draining" (it is up already); the same
        way is sent again, the switch waits for a status read after RESEND_S."""
        p = self.p
        under(p, HEAL, None, pos=(30, 0, 1))
        p.round()
        surface_start(self, p, HEAL, 16, (10, 0, -15))
        for _ in range(2):
            under(p, HEAL, 15, pos=(10, 0, -15), age=2.5)
            p.round()
        under(p, HEAL, 15, pos=(10, 0, -15), age=2.9)                  # read before the window's 3 s were up
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"]), ("surface_unjudged", [10.0, 0.0, 15.0]))
        self.assertEqual(events(p, HEAL), ["warning", "unfollow", "surface"])

    def test_surfacing_beats_a_cast_bar_and_heals(self):
        p = self.p
        p.set("Owentank", hp=30, combat=True, attackers=("m1",))
        p.mobs = [mob("m1", (3, 0, 0), attacking="Owentank")]
        under(p, HEAL, 12, pos=(0, 0, -8), combat=True)
        p.guards[HEAL].memory["busy_until"] = p.now[0] + 2.0          # a cast bar is running
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["do"]), ("unfollow", "stop_follow"))
        under(p, HEAL, 11, pos=(0, 0, -8), combat=True)
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["do"]), ("surface_first", "move"))


class AllFive(unittest.TestCase):
    def test_every_tree_has_the_rule_first_and_surfaces(self):
        for name, tree in TREES.items():
            # the paladin's own save may go before it (Supervisor 2026-12-08: never while surfacing is urgent, 10 s)
            first = tree.children[1] if name == "Owenlight" and tree.children[0].name == "self_save" else tree.children[0]
            self.assertIs(first, breath.RULE, name)
        p = Party()
        p.mobs = [mob("m1", (3, 0, -10), attacking="Owentank")]
        for n in p.party:
            under(p, n, 10, pos=(0, 0, -10), combat=True, attackers=("m1",) if n == "Owentank" else ())
        res = p.round()
        for n, d in res.items():
            self.assertEqual((case(d), act(d).get("do")), ("unfollow", "stop_follow"), n)
        for n in p.party:
            under(p, n, 9, pos=(0, 0, -10), combat=True, attackers=("m1",) if n == "Owentank" else ())
        res = p.round()
        for n, d in res.items():
            self.assertEqual((case(d), act(d).get("do"), act(d).get("pos")), ("surface_first", "move", [0.0, 0.0, 20.0]), n)
            self.assertEqual(events(p, n), ["warning", "unfollow", "surface"], n)


class DryRun(unittest.TestCase):
    def test_breath_lines_of_a_dry_run_are_marked(self):
        p = Party(who=(HEAL,))
        p.guards[HEAL].dry_run = True
        under(p, HEAL, 15, pos=(0, 0, -10))
        p.round()
        under(p, HEAL, 14, pos=(0, 0, -10))
        p.round()
        got = lines(p, HEAL)
        self.assertEqual([r["breath"] for r in got], ["warning", "unfollow", "surface"])
        self.assertTrue(all(r.get("dry_run") for r in got))


class Table(unittest.TestCase):
    """The A_breath table (breath.TABLE, Supervisor msg_9405d7109706: a case table like tank.py FAR_LOCK): one test per
    row (it fails when the row is taken out: the next row decides otherwise), then the order. The node is
    <Member>/A_breath/<case>."""

    def setUp(self):
        self.p = Party(who=(HEAL,))
        self.p.set(HEAL, auras=buffed(HEAL))
        self.p.set(TANK, pos=(20, 0, 0), auras=buffed(TANK))   # the main 20 yd off: the follow is on before it goes under

    def following(self):
        under(self.p, HEAL, None, pos=(10, 0, -2))
        d = self.p.round()[HEAL]
        self.assertEqual(act(d).get("do"), "follow")

    def test_row_unfollow(self):
        """W1: the first step of surfacing is stop_follow (the server follow held them under water), the move only the
        round after; without the row the first round would be the move."""
        self.following()
        under(self.p, HEAL, 15, pos=(10, 0, -12))
        d = self.p.round()[HEAL]
        self.assertEqual((d["by"], act(d)["do"]), ("Owenheal/A_breath/unfollow", "stop_follow"))
        self.assertEqual(tools(self.p, HEAL)[-1], "stop_follow")
        u = lines(self.p, HEAL)[-1]
        self.assertEqual((u["breath"], u["early"], u["following"], u["left_s"]), ("unfollow", False, True, 14.8))
        under(self.p, HEAL, 14, pos=(10, 0, -12))
        self.assertEqual(case(self.p.round()[HEAL]), "surface_first")
        self.assertIsNone(self.p.guards[HEAL].memory.get("follow"), "the follow is over as far as the guard knows")

    def test_row_unfollow_also_when_the_guard_knows_of_no_follow(self):
        """A follow longmove or another hand sent is not in this guard's memory: stop_follow all the same."""
        under(self.p, HEAL, 15, pos=(10, 0, -12))
        self.assertIsNone(self.p.guards[HEAL].memory.get("follow"))
        d = self.p.round()[HEAL]
        self.assertEqual((case(d), act(d)["do"]), ("unfollow", "stop_follow"))
        self.assertFalse(lines(self.p, HEAL)[-1]["following"])

    def test_row_unfollow_with_the_second_action_on(self):
        """The live guards run a second pass (decide/pairing.py): a move after the stop_follow is two movement orders,
        never paired, so the move goes out the next round as the table says."""
        p = self.p
        p.settings = {HEAL: {"second_action": True}}
        self.following()
        n0 = len(p.games[HEAL].acts())
        under(p, HEAL, 15, pos=(10, 0, -12))
        d = p.round()[HEAL]
        self.assertEqual((case(d), d["second"]), ("unfollow", None))
        self.assertEqual(tools(p, HEAL, n0), ["stop_follow"])
        under(p, HEAL, 14, pos=(10, 0, -12))
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"], d["second"]), ("surface_first", [10.0, 0.0, 18.0], None))
        self.assertEqual(tools(p, HEAL, n0), ["stop_follow", "move_to"])
        self.assertEqual(events(p, HEAL)[-3:], ["warning", "unfollow", "surface"], "the second pass logged nothing")

    def test_row_surface_first(self):
        """The round after the stop_follow: straight up (without the row the others have no way to judge)."""
        under(self.p, HEAL, 15, pos=(10, 0, -12))
        self.p.round()
        under(self.p, HEAL, 14, pos=(10, 0, -12))
        d = self.p.round()[HEAL]
        self.assertEqual((d["by"], act(d)["pos"]), ("Owenheal/A_breath/surface_first", [10.0, 0.0, 18.0]))
        s = lines(self.p, HEAL)[-1]
        self.assertEqual((s["breath"], s["how"], s["why"]), ("surface", "up", "first"))

    def test_row_surface_refused(self):
        """A refused move: the next way the next round, not 3 s later (without the row: surface_wait holds)."""
        p = self.p
        under(p, HEAL, None, pos=(30, 0, 1))
        p.round()
        under(p, HEAL, 15, pos=(10, 0, -15))
        p.round()
        p.games[HEAL].fail["move_to"] = "ERR move: not started — no route"
        under(p, HEAL, 14, pos=(10, 0, -15))
        p.round()
        p.games[HEAL].fail.clear()
        under(p, HEAL, 13, pos=(10, 0, -15))
        d = p.round()[HEAL]
        self.assertEqual((d["by"], act(d)["pos"]), ("Owenheal/A_breath/surface_refused", [30.0, 0.0, 1.0]))

    def test_row_surface_wait(self):
        """Less than 3 s since the move: nothing is sent (without the row the move would go out again)."""
        p = self.p
        surface_start(self, p, HEAL, 15, (10, 0, -15))
        under(p, HEAL, 13, pos=(10, 0, -14))
        d = p.round()[HEAL]
        self.assertEqual((d["by"], d["action"]), ("Owenheal/A_breath/surface_wait", None))

    def test_row_surface_unjudged(self):
        """A status from before the way began: the same way again, no verdict (without the row: a switch)."""
        p = self.p
        under(p, HEAL, None, pos=(30, 0, 1))
        p.round()
        surface_start(self, p, HEAL, 16, (10, 0, -15))
        for _ in range(2):
            under(p, HEAL, 15, pos=(10, 0, -15), age=2.5)
            p.round()
        under(p, HEAL, 15, pos=(10, 0, -15), age=2.9)
        d = p.round()[HEAL]
        self.assertEqual((d["by"], act(d)["pos"]), ("Owenheal/A_breath/surface_unjudged", [10.0, 0.0, 15.0]))

    def test_row_surface_stalled(self):
        """3 s without a yard up: the next way (without the row it would send the same way again)."""
        p = self.p
        under(p, HEAL, None, pos=(30, 0, 1))
        p.round()
        surface_start(self, p, HEAL, 16, (10, 0, -15))
        for _ in range(2):
            under(p, HEAL, 14, pos=(10, 0, -15))
            p.round()
        under(p, HEAL, 12, pos=(10, 0, -14.5))                         # 0.5 yd: less than RISE_MIN_YD
        d = p.round()[HEAL]
        self.assertEqual((d["by"], act(d)["pos"]), ("Owenheal/A_breath/surface_stalled", [30.0, 0.0, 1.0]))
        self.assertEqual(lines(p, HEAL)[-1]["progress_yd"], 0.5)

    def test_row_surface_on(self):
        """Progress: the same way again every 3 s (without the row nothing would be sent: the tree goes on)."""
        p = self.p
        surface_start(self, p, HEAL, 16, (10, 0, -15))
        for z in (-13, -11):
            under(p, HEAL, 14, pos=(10, 0, z))
            p.round()
        under(p, HEAL, 12, pos=(10, 0, -9))
        d = p.round()[HEAL]
        self.assertEqual((d["by"], act(d)["pos"]), ("Owenheal/A_breath/surface_on", [10.0, 0.0, 21.0]))

    def test_no_row_holds_outside_surfacing(self):
        """Stage 2 not stuck, stage 1, breathing, a stale status: no row decides, the tree goes on."""
        p = self.p
        for left, kw in ((25, {}), (45, {}), (None, {}), (5, {"age": breath.STALE_S + 1})):
            under(p, HEAL, left, pos=(10, 0, -12 - (left or 0) / 5.0), **kw)
            self.assertIsNone(case(p.round()[HEAL]), left)

    def test_the_table_order(self):
        self.assertEqual([row[0] for row in breath.TABLE],
                         ["unfollow", "surface_first", "surface_refused", "surface_wait", "surface_unjudged",
                          "surface_stalled", "surface_on"])
        self.assertEqual(breath.RULE.name, "A_breath")
        self.assertEqual([r.name for r in breath.RULE.children], [row[0] for row in breath.TABLE], "the tree is the table")
        self.assertEqual([r.then for r in breath.RULE.children], [row[2] for row in breath.TABLE])
        self.assertLessEqual({row[2] for row in breath.TABLE},
                             {breath.t_unfollow, breath.t_first, breath.t_refused, breath.t_hold, breath.t_resend_keep,
                              breath.t_stalled, breath.t_resend},
                             "every then gives HOLD or an action, never None (a None would fall through)")
        self.assertIs(breath.RULE.prepare, breath.prepare)


class Stuck(unittest.TestCase):
    """W3 (Supervisor msg_9405d7109706): in water, the bar draining, moved < STUCK_YD in STUCK_S -> surface from stage 2
    (IMPORTANT_S) on, logged as early ("卡住提前"); the follow is not sent again meanwhile."""

    def setUp(self):
        self.p = Party(who=(HEAL,))

    def test_still_for_10_s_it_surfaces_at_30_s_not_20(self):
        p = self.p
        got = []
        for left in range(45, 18, -1):
            under(p, HEAL, left, pos=(5, 5, -20))
            got.append((left, case(p.round()[HEAL])))
        first = next(lf for lf, c in got if c)
        self.assertEqual((first, dict(got)[first]), (30, "unfollow"), "stage 2 (29.8 s), not stage 3")
        stuck = [r for r in lines(p, HEAL) if r["breath"] == "stuck"]
        self.assertEqual(len(stuck), 1, "once an episode")
        self.assertEqual((stuck[0]["stage"], stuck[0]["still_s"], stuck[0]["moved_yd"]), (1, 10.0, 0.0))
        u = next(r for r in lines(p, HEAL) if r["breath"] == "unfollow")
        self.assertTrue(u["early"])
        s = next(r for r in lines(p, HEAL) if r["breath"] == "surface")
        self.assertEqual((s["why"], s.get("early")), ("first", True))

    def test_moving_under_water_is_not_stuck(self):
        p = self.p
        for k, left in enumerate(range(45, 21, -1)):
            under(p, HEAL, left, pos=(5 + 2 * k, 5, -20))            # 2 yd a round
            self.assertIsNone(case(p.round()[HEAL]), left)
        self.assertNotIn("stuck", events(p, HEAL))
        under(p, HEAL, 20, pos=(60, 5, -20))
        self.assertEqual(case(p.round()[HEAL]), "unfollow", "the warning as before")

    def test_still_less_than_10_s_is_not_stuck_yet(self):
        p = self.p
        for k, left in enumerate(range(45, 34, -1)):
            under(p, HEAL, left, pos=(5 + 2 * k, 5, -20))            # moving down to 35 s
            p.round()
        got = []
        for left in range(34, 20, -1):                                 # still from 34 s on
            under(p, HEAL, left, pos=(100, 5, -20))
            got.append((left, case(p.round()[HEAL])))
        first = next(lf for lf, c in got if c)
        self.assertEqual(first, 24, "10 s still: at 23.8 s (stage 2), not at 29.8 s")

    def test_just_under_a_yard_is_still_stuck_a_yard_is_not(self):
        for step, want in ((0.09, "unfollow"), (0.11, None)):
            p = Party(who=(HEAL,))
            for k, left in enumerate(range(45, 29, -1)):
                under(p, HEAL, left, pos=(5 + step * k, 5, -20))     # 10 rounds: 0.9 yd / 1.1 yd in 10 s
                d = p.round()[HEAL]
            self.assertEqual(case(d), want, step)

    def test_it_needs_the_bar_draining(self):
        p = self.p
        for _ in range(14):
            under(p, HEAL, 30, state="recovering", pos=(5, 5, -2))
            self.assertIsNone(case(p.round()[HEAL]))
        under(p, HEAL, None, pos=(5, 5, -2))
        self.assertIsNone(case(p.round()[HEAL]))
        self.assertEqual(lines(p, HEAL), [])

    def test_once_begun_it_goes_on_although_it_moves_again(self):
        """Stuck at stage 2 -> surfacing; the stop_follow frees it and it rises: no longer stuck, still stage 2: it
        goes on surfacing (no tree, no follow) until it breathes."""
        p = self.p
        for left in range(45, 30, -1):
            under(p, HEAL, left, pos=(5, 5, -20))
            p.round()
        under(p, HEAL, 30, pos=(5, 5, -20))
        self.assertEqual(case(p.round()[HEAL]), "unfollow")
        n0 = len(p.games[HEAL].acts())
        for k, left in enumerate(range(29, 23, -1)):
            under(p, HEAL, left, pos=(5, 5, -20 + 3 * k))
            self.assertIn(case(p.round()[HEAL]), ("surface_first", "surface_wait", "surface_on"), left)
        self.assertNotIn("follow", tools(p, HEAL, n0))
        under(p, HEAL, 26, state="recovering", pos=(5, 5, 0))
        self.assertIsNone(case(p.round()[HEAL]))
        ok = lines(p, HEAL)[-1]
        self.assertEqual((ok["breath"], ok["early"], ok["how"]), ("ok", True, "up"))


class Shore(unittest.TestCase):
    """W2 (Supervisor msg_9405d7109706): a third way, out of the water: where the main stands (not in water, alive, this
    map, within SHORE_MAX_YD), else its own nearest dry point; up -> air -> shore -> up, a way without a point
    skipped."""

    def setUp(self):
        self.p = Party(who=(HEAL,))

    def breathed_here(self, p, pos=(5, 0, -9)):
        """It last breathed (at the water's surface, swimming) within ARRIVE_YD of where it gets stuck: "air" has no
        point (12-09: the last air point was within 2 yd)."""
        under(p, HEAL, None, pos=pos)
        p.round()

    def stall(self, p, left, pos):
        """Up made no progress: three more rounds without a yard; -> the round's decision of the switch."""
        surface_start(self, p, HEAL, left, pos)
        for _ in range(2):
            under(p, HEAL, left - 3, pos=pos)
            p.round()
        under(p, HEAL, left - 5, pos=pos)
        return p.round()[HEAL]

    def test_the_main_on_land_within_40_yd(self):
        p = self.p
        on_land(p, TANK, pos=(30, 0, 2))
        d = self.stall(p, 18, (0, 0, -10))
        self.assertEqual((case(d), act(d)["pos"]), ("surface_stalled", [30.0, 0.0, 2.0]))
        s = lines(p, HEAL)[-1]
        self.assertEqual((s["how"], s["why"], s["to_ref"], s["skipped"]),
                         ("shore", "no_progress", {"source": "main", "member": TANK, "yd": 32.3}, {"air": "none"}))

    def test_the_main_in_water_its_own_dry_point(self):
        p = self.p
        for x in (40, 34, 28, 22):                                     # it walked in: dry every 6 yd
            on_land(p, HEAL, pos=(x, 0, 1))
            p.round()
        self.breathed_here(p)
        under(p, TANK, None, pos=(30, 0, 0))                           # the main swims (its status: swimming)
        d = self.stall(p, 18, (5, 0, -10))
        self.assertEqual(act(d)["pos"], [22.0, 0.0, 1.0], "the nearest one")
        s = lines(p, HEAL)[-1]
        self.assertEqual((s["how"], s["to_ref"]["source"], s["to_ref"]["yd"], s["skipped"]),
                         ("shore", "own_dry", 20.2, {"air": "here"}))

    def test_the_main_too_far_or_unread_its_own_dry_point_or_none(self):
        for main, dry, want in (((60, 0, 2), True, [22.0, 0.0, 1.0]),    # main 56 yd: its own point
                                ((30, 0, 2), False, [30.0, 0.0, 2.0]),   # control: the main
                                ((60, 0, 2), False, [5.0, 0.0, 20.0])):  # nothing within 40 yd: up again
            p = Party(who=(HEAL,))
            if dry:
                on_land(p, HEAL, pos=(22, 0, 1))
                p.round()
            self.breathed_here(p)
            on_land(p, TANK, pos=main)
            d = self.stall(p, 18, (5, 0, -10))
            self.assertEqual(act(d)["pos"], want, (main, dry))

    def test_the_main_whose_status_is_old_is_not_taken(self):
        p = self.p
        on_land(p, TANK, pos=(30, 0, 2), age=breath.STALE_S + 1)
        d = self.stall(p, 18, (5, 0, -10))
        self.assertEqual(act(d)["pos"], [5.0, 0.0, 20.0])

    def test_a_dry_point_needs_a_fresh_status(self):
        p = self.p
        on_land(p, HEAL, pos=(22, 0, 1), age=breath.DRY_FRESH_S + 0.5)
        p.round()
        self.assertEqual(p.guards[HEAL].memory.get(breath.DRY) or [], [])
        on_land(p, HEAL, pos=(22, 0, 1))
        p.round()
        self.assertEqual([q["pos"] for q in p.guards[HEAL].memory[breath.DRY]], [[22.0, 0.0, 1.0]])

    def test_the_cycle_up_air_shore_up(self):
        p = self.p
        under(p, HEAL, None, pos=(-20, 0, 0))                          # the last air, 20 yd off
        p.round()
        on_land(p, TANK, pos=(25, 0, 2))
        surface_start(self, p, HEAL, 19, (0, 0, -10))
        hows = []
        for left in range(17, 4, -1):
            under(p, HEAL, left, pos=(0, 0, -10))                      # nothing works
            d = p.round()[HEAL]
            if case(d) == "surface_stalled":
                hows.append(lines(p, HEAL)[-1]["how"])
        self.assertEqual(hows, ["air", "shore", "up", "air"])

    def test_the_shore_move_follows_the_main(self):
        p = self.p
        on_land(p, TANK, pos=(30, 0, 2))
        self.stall(p, 18, (0, 0, -10))
        for x in (2, 4):
            under(p, HEAL, 12, pos=(x, 0, -10))
            p.round()
        on_land(p, TANK, pos=(30, 8, 2))                               # the main walks on
        under(p, HEAL, 11, pos=(6, 0, -10))
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"]), ("surface_on", [30.0, 8.0, 2.0]))


class FollowWhileStuck(unittest.TestCase):
    """W3, the follow half: shared.b_follow sends no follow (and no walk to the main) while stuck under water."""

    def test_no_follow_while_stuck(self):
        p = Party(who=(HEAL,))
        p.set(HEAL, auras=buffed(HEAL))
        p.set(TANK, pos=(-780.0, -280.0, 20.0), auras=buffed(TANK))   # 12-09 12:09:48: the main 8 yd off, above
        sent = []
        for left in range(60, 36, -1):
            under(p, HEAL, left, pos=SPOT)
            d = p.round()[HEAL]
            if act(d).get("do") == "follow":
                sent.append((left, act(d)["why"]))
        self.assertTrue(sent and all(lf > 50 for lf, _ in sent), sent)
        self.assertEqual(sent[-1][1], "Owentank 8 yd, not moving 3 s", "as live, until it is stuck")

    def test_the_follow_goes_on_when_it_moves_or_breathes(self):
        for moving, bar, state in ((True, 40, "draining"), (False, None, None), (False, 30, "recovering")):
            p = Party(who=(HEAL,))
            p.set(HEAL, auras=buffed(HEAL))
            p.set(TANK, pos=(40, 0, 0), auras=buffed(TANK))
            n = 0
            for k in range(20):
                under(p, HEAL, bar, state=state, pos=(2 * k if moving else 0, 0, -3))
                n += act(p.round()[HEAL]).get("do") == "follow"
            self.assertGreaterEqual(n, 6, (moving, bar, state))

    def test_b_follow_itself(self):
        """The rule alone: stuck -> HOLD in the round a re-send was due (every 3 s beyond 10 yd)."""
        p = Party(who=(HEAL,))
        p.set(HEAL, auras=buffed(HEAL))
        p.set(TANK, pos=(40, 0, 0), auras=buffed(TANK))
        sent = []
        for left in range(60, 48, -1):
            under(p, HEAL, left, pos=(0, 0, -3))
            sent.append(act(p.round()[HEAL]).get("do") == "follow")
        self.assertEqual(sent, [True, False, False] * 4, "every 3 s until it is stuck")
        under(p, HEAL, 48, pos=(0, 0, -3))
        d = p.round()[HEAL]
        self.assertEqual((d["by"], d["action"]), ("Owenheal/B_out_of_combat/follow_main", None))


# ---------- the incident: 2026-12-09 12:09-12:11 UTC, Hillsbrad (Supervisor msg_65f987b845e3) ----------
SPOT = (-777.6, -280.8, 12.6)      # Owenheal and Owenfrost from 12:09:50 until they died, under water
SHORE = (-764.0, -311.0, 16.0)     # Owentank on the shore, not in water (33 yd)
PAIR = (HEAL, FROST)


class Hillsbrad20261209(unittest.TestCase):
    """Rebuilt from logs/decide_Owenheal.jsonl, decide_Owenfrost.jsonl, longmove.jsonl: both stood at SPOT (they
    breathed there until 12:09:56, so the last point with air is where they stand), the bar from 60 s down, the server
    follow accepted and nobody moving for 75 s; every move answered OK and rose 0 yd; the main on the shore at SHORE,
    not in water. main 2ffe527: follow re-sent every 3 s, the first surfacing at 19.8 s, ten moves up, 0.0 yd,
    drowned."""

    def setUp(self):
        p = self.p = Party(who=PAIR)
        for n, pos in ((TANK, SHORE), ("Owenlight", (-762.0, -309.0, 16.0)), ("Owenblade", (-766.0, -313.0, 16.0))):
            p.set(n, pos=pos, auras=buffed(n))
            on_land(p, n)
        for n in PAIR:
            p.set(n, pos=SPOT, auras=buffed(n))
        self.got = []   # [(t, raw seconds left or None, {member: decision})]

    def run_for(self, seconds, breathe_s=6):
        """breathe_s rounds at SPOT with air (12:09:50-56), then the bar drains 1 s a round from 60."""
        p = self.p
        for k in range(seconds):
            left = None if k < breathe_s else 60 - (k - breathe_s)
            for n in PAIR:
                under(p, n, max(left, 0) if left is not None else None)
            self.got.append((k, left, p.round()))

    def first(self, name, pred):
        return next((k, left, res[name]) for k, left, res in self.got if pred(res[name]))

    def test_w1_stop_follow_before_surfacing(self):
        self.run_for(45)
        for n in PAIR:
            k, left, d = self.first(n, lambda d: case(d) is not None)
            self.assertEqual((case(d), act(d)["do"]), ("unfollow", "stop_follow"), n)
            nxt = self.got[k + 1][2][n]
            self.assertEqual((case(nxt), act(nxt)["do"], act(nxt)["pos"]),
                             ("surface_first", "move", [-777.6, -280.8, 42.6]), n)
            later = [res[n] for kk, _l, res in self.got if kk > k]
            self.assertFalse([d for d in later if act(d).get("do") == "follow"], f"{n}: no follow after the stop")
        self.assertIn("stop_follow", tools(self.p, HEAL))

    def test_w2_after_up_made_no_progress_it_swims_to_the_main_on_the_shore(self):
        self.run_for(50)
        for n in PAIR:
            k, left, d = self.first(n, lambda d: case(d) == "surface_stalled")
            self.assertEqual(act(d)["pos"], [-764.0, -311.0, 16.0], n)
            s = [r for r in lines(self.p, n) if r["breath"] == "surface"]
            self.assertEqual([(r["how"], r["why"]) for r in s[:2]], [("up", "first"), ("shore", "no_progress")], n)
            self.assertEqual((s[1]["skipped"], s[1]["to_ref"], s[1]["progress_yd"]),
                             ({"air": "here"}, {"source": "main", "member": TANK, "yd": 33.3}, 0.0), n)
        acts = [c for c in self.p.games[HEAL].acts() if c[1] == "move_to"]
        self.assertEqual(acts[1][2], {"x": -764.0, "y": -311.0, "z": 16.0})

    def test_w2_the_ways_keep_turning_while_nothing_works(self):
        self.run_for(66)
        hows = [r["how"] for r in lines(self.p, HEAL) if r["breath"] == "surface"]
        self.assertEqual(hows[:5], ["up", "shore", "up", "shore", "up"], "air is where it stands: skipped")

    def test_w3_stuck_10_s_it_starts_at_30_s_not_20_and_no_follow_meanwhile(self):
        self.run_for(45)
        for n in PAIR:
            k, left, d = self.first(n, lambda d: case(d) is not None)
            self.assertEqual(left, 30, f"{n}: at stage 2 (29.8 s), main 2ffe527: at 20 s")
            st = next(r for r in lines(self.p, n) if r["breath"] == "stuck")
            self.assertEqual((st["stage"], st["still_s"], st["moved_yd"], st["left_s"]), (1, 10.0, 0.0, 55.8), n)
            u = next(r for r in lines(self.p, n) if r["breath"] == "unfollow")
            self.assertTrue(u["early"], n)
            follows = [(kk, l) for kk, l, res in self.got if act(res[n]).get("do") == "follow"]
            self.assertTrue(follows, n)
            self.assertLess(max(kk for kk, _l in follows), 10, f"{n}: no follow once stuck (10 s after 12:09:50)")

    def test_w3_the_same_rounds_without_being_stuck_wait_for_the_warning(self):
        """Control: the same bar, but they move 2 yd a round (not stuck): nothing until 20 s, as before."""
        p = self.p
        for k in range(47):
            left = None if k < 6 else 60 - (k - 6)
            for n in PAIR:
                under(p, n, left, pos=(SPOT[0] + 2 * k, SPOT[1], SPOT[2]))
            res = p.round()
            for n in PAIR:
                if left is not None and left > 20:
                    self.assertIsNone(case(res[n]), (n, left))
        self.assertEqual((left, case(res[HEAL]), case(res[FROST])), (20, "unfollow", "unfollow"))
        self.assertNotIn("stuck", events(p, HEAL))


if __name__ == "__main__":
    unittest.main()
