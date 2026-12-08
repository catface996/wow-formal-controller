"""Under water (user 2026-12-05: "guard中，增加是否在水下的监控，如果是，并且快要溺水死亡，主动浮出水面，否则，不做操作，
无法呼吸时，从正常提示，到重要提示，到警告，三阶段输出日志"): decide/trees/breath.py, the first node of all five trees.
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import unittest

from decide.tests.party import Party, act, mob, node
from decide.trees import TREES, breath


def under(p, name, left, state="draining", pos=None, max_s=60, age=0.2, **kw):
    """`name` with this breath bar (left = remaining_sec as the status read it, age = status_age_s)."""
    if pos is not None or kw:
        p.set(name, **({"pos": pos} if pos is not None else {}), **kw)
    m = p.party[name]
    m["swimming"] = True
    m["breath"] = None if left is None else {"remaining_sec": left, "max_sec": max_s, "state": state}
    m["status_age_s"] = age


def lines(p, name):
    path = p.tmp / "logs" / f"decide_{name}.jsonl"
    if not path.exists():
        return []
    return [r for r in (json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()) if "breath" in r]


def events(p, name):
    return [r["breath"] for r in lines(p, name)]


HEAL = "Owenheal"


class Stages(unittest.TestCase):
    def setUp(self):
        self.p = Party(who=(HEAL,))
        self.p.walked(HEAL, [(0, 0, 0), (5, 0, 0)])

    def test_three_stages_once_each_and_nothing_done_before_the_warning(self):
        p = self.p
        for left in (58, 50, 40, 31, 30, 26, 22, 21):
            under(p, HEAL, left, pos=(0, 0, -12))
            d = p.round()[HEAL]
            self.assertNotEqual(node(d), "A_breath", f"{left} s left: the tree decides as usual")
        self.assertEqual(events(p, HEAL), ["notice", "important"])
        notice, important = lines(p, HEAL)
        self.assertEqual((notice["level"], notice["stage"], notice["left_s"], notice["max_s"]), ("提示", 1, 57.8, 60))
        self.assertEqual((important["level"], important["from"], important["left_s"]), ("重要", 1, 29.8))
        under(p, HEAL, 20)                                  # 19.8 s once the status age is counted: warning
        d = p.round()[HEAL]
        self.assertEqual(events(p, HEAL)[2:], ["warning", "surface"])
        warning = lines(p, HEAL)[2]
        self.assertEqual((warning["level"], warning["stage"], warning["from"], warning["at"]), ("警告", 3, 2, [0.0, 0.0, -12.0]))
        self.assertEqual((node(d), act(d)["do"]), ("A_breath", "move"))

    def test_the_warning_repeats_every_5_s_while_it_still_cannot_breathe(self):
        p = self.p
        for k in range(11):
            under(p, HEAL, 18 - k, pos=(0, 0, -40 + 3 * k))  # rises 3 yd a round
            p.round()
        warns = [r for r in lines(p, HEAL) if r["breath"] == "warning"]
        self.assertEqual(len(warns), 3)                     # at 0, 5 and 10 s
        self.assertTrue(warns[1]["again"])
        self.assertEqual(warns[2]["risen_yd"], 30.0)
        self.assertEqual(warns[2]["how"], "up")

    def test_breathing_again_ends_the_episode_and_the_tree_decides(self):
        p = self.p
        under(p, HEAL, 15, pos=(0, 0, -10))
        p.round()
        under(p, HEAL, 14, pos=(0, 0, -4))
        p.round()
        under(p, HEAL, 20, state="recovering", pos=(0, 0, 0.5))
        d = p.round()[HEAL]
        self.assertNotEqual(node(d), "A_breath")
        ok = lines(p, HEAL)[-1]
        self.assertEqual(ok["breath"], "ok")
        self.assertEqual((ok["surfaced"], ok["risen_yd"], ok["low_s"], ok["sends"]), (True, 10.5, 13.8, 1))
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
        self.assertEqual(node(p.round()[HEAL]), "A_breath")
        under(p, HEAL, 170, max_s=180)                      # a potion of Underwater Breathing
        d = p.round()[HEAL]
        self.assertNotEqual(node(d), "A_breath")
        last = lines(p, HEAL)[-1]
        self.assertEqual((last["breath"], last["level"], last["from"]), ("notice", "提示", 3))


class StatusAge(unittest.TestCase):
    def setUp(self):
        self.p = Party(who=(HEAL,))

    def test_an_old_status_counts_down(self):
        under(self.p, HEAL, 22, pos=(0, 0, -10), age=3.0)   # read 3 s ago: 19 s left now
        d = self.p.round()[HEAL]
        self.assertEqual(node(d), "A_breath")
        self.assertEqual(lines(self.p, HEAL)[0]["left_s"], 19.0)

    def test_a_stale_status_is_not_used(self):
        under(self.p, HEAL, 5, pos=(0, 0, -10), age=breath.STALE_S + 1)
        d = self.p.round()[HEAL]
        self.assertNotEqual(node(d), "A_breath")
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
        under(p, HEAL, 18, pos=(10, 20, -15))
        d = p.round()[HEAL]
        self.assertEqual(act(d)["pos"], [10.0, 20.0, 15.0])            # its own x, y, z + 30
        self.assertEqual(p.games[HEAL].acts()[-1][1:], ("move_to", {"x": 10.0, "y": 20.0, "z": 15.0}))
        for z in (-12, -9):                                            # rising: the rounds between hold
            under(p, HEAL, 17, pos=(10, 20, z))
            d = p.round()[HEAL]
            self.assertIsNone(d["action"])
            self.assertEqual(d["by"], "Owenheal/A_breath")
        under(p, HEAL, 15, pos=(10, 20, -6))
        d = p.round()[HEAL]
        self.assertEqual(act(d)["pos"], [10.0, 20.0, 24.0])            # 3 s on: again, from where it is now
        self.assertEqual(events(p, HEAL), ["warning", "surface"])      # the same way: no new surface line

    def test_no_rise_switches_to_the_last_point_with_air_then_back_up(self):
        p = self.p
        under(p, HEAL, None, pos=(30, 0, 1))                           # at the surface: air
        p.round()
        under(p, HEAL, 15, pos=(10, 0, -15))
        self.assertEqual(act(p.round()[HEAL])["pos"], [10.0, 0.0, 15.0])
        for _ in range(2):
            under(p, HEAL, 14, pos=(10, 0, -15))                       # a ceiling: it does not rise
            p.round()
        under(p, HEAL, 12, pos=(10, 0, -15))
        d = p.round()[HEAL]
        self.assertEqual(act(d)["pos"], [30.0, 0.0, 1.0])              # where it last breathed
        sw = lines(p, HEAL)[-1]
        self.assertEqual((sw["breath"], sw["how"], sw["why"], sw["progress_yd"]), ("surface", "air", "no_progress", 0.0))
        for _ in range(2):
            under(p, HEAL, 10, pos=(10, 0, -15))
            p.round()
        under(p, HEAL, 8, pos=(10, 0, -15))                            # stuck on that way too
        d = p.round()[HEAL]
        self.assertEqual(act(d)["pos"], [10.0, 0.0, 15.0])
        self.assertEqual(lines(p, HEAL)[-1]["how"], "up")

    def test_a_refused_move_tries_the_other_way_next_round(self):
        p = self.p
        under(p, HEAL, None, pos=(30, 0, 1))
        p.round()
        p.games[HEAL].fail["move_to"] = "ERR move: not started — no route"
        under(p, HEAL, 15, pos=(10, 0, -15))
        d = p.round()[HEAL]
        self.assertFalse(d["result"]["ok"])
        p.games[HEAL].fail.clear()
        under(p, HEAL, 14, pos=(10, 0, -15))
        d = p.round()[HEAL]
        self.assertEqual(act(d)["pos"], [30.0, 0.0, 1.0])
        sw = lines(p, HEAL)[-1]
        self.assertEqual((sw["how"], sw["why"]), ("air", "refused"))
        self.assertIn("no route", sw["error"])

    def test_an_old_status_gives_no_verdict(self):
        """Status every 3 s: a reading from before the swim may still say "draining" (it is up already); the same
        way is sent again, the switch waits for a status read after RESEND_S."""
        p = self.p
        under(p, HEAL, None, pos=(30, 0, 1))
        p.round()
        under(p, HEAL, 15, pos=(10, 0, -15))
        p.round()
        for _ in range(2):
            under(p, HEAL, 15, pos=(10, 0, -15), age=2.5)
            p.round()
        under(p, HEAL, 15, pos=(10, 0, -15), age=2.9)                  # read before the window's 3 s were up
        d = p.round()[HEAL]
        self.assertEqual(act(d)["pos"], [10.0, 0.0, 15.0])
        self.assertEqual(events(p, HEAL), ["warning", "surface"])

    def test_surfacing_beats_a_cast_bar_and_heals(self):
        p = self.p
        p.set("Owentank", hp=30, combat=True, attackers=("m1",))
        p.mobs = [mob("m1", (3, 0, 0), attacking="Owentank")]
        under(p, HEAL, 12, pos=(0, 0, -8), combat=True)
        p.guards[HEAL].memory["busy_until"] = p.now[0] + 2.0          # a cast bar is running
        d = p.round()[HEAL]
        self.assertEqual((node(d), act(d)["do"]), ("A_breath", "move"))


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
            self.assertEqual((node(d), act(d).get("do"), act(d).get("pos")), ("A_breath", "move", [0.0, 0.0, 20.0]), n)
            self.assertEqual(events(p, n), ["warning", "surface"], n)


class DryRun(unittest.TestCase):
    def test_breath_lines_of_a_dry_run_are_marked(self):
        p = Party(who=(HEAL,))
        p.guards[HEAL].dry_run = True
        under(p, HEAL, 15, pos=(0, 0, -10))
        p.round()
        got = lines(p, HEAL)
        self.assertEqual([r["breath"] for r in got], ["warning", "surface"])
        self.assertTrue(all(r.get("dry_run") for r in got))


if __name__ == "__main__":
    unittest.main()
