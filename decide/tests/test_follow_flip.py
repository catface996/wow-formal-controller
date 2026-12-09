"""Follow hysteresis B (Supervisor msg_1a21e54db47f): after a "no main" stop_follow, shared.b_follow sends follow again
only when the main has been here FOLLOW_BACK_ROUNDS (2) rounds in a row and FOLLOW_BACK_S (1.5 s) since the first of
them (shared.main_track in the healer's and the mage's prepare, shared.main_steady).
Repro (live 2026-12-09 16:28-16:32 UTC, logs/decide_Owenfrost.jsonl): Owenfrost's own reported position flipped
between map 90 (-329.1, -3.2, -152.9) and map 0 (-5162.57, 927.841, 257.177), where the four others stood; every flip
to map 0 sent "follow Owentank 0 yd", the next round "stop_follow no main" (16:28:04/05, 16:29:48/49, 16:30:11/12,
16:30:31, 16:31:52/53: the last one two rounds 0.83 s apart).
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import unittest

from decide.context import Context
from decide.tests import test_healer as TH
from decide.tests import test_mage as TM
from decide.tests.party import Party
from decide.tree import HOLD
from decide.trees import shared as S

EXIT = (-5162.57, 927.841, 257.177)      # map 0: Gnomeregan's exit, where the four others stood
INSIDE = [-329.1, -3.2, -152.9]          # map 90: where its own reading put it in the other rounds


def mage_sim():
    s = TM.Sim()
    for n in s.party:
        s.set(n, pos=EXIT)
    return s


def healer_sim():
    s = TH.Sim()
    for n in s.party:
        s.set(n, pos=EXIT)
    return s


def at(s, name, inside):
    """Its own reading this round: map 90 inside, or back at the exit with the others (map 0)."""
    s.party[name] = {**s.party[name], "map": 90 if inside else 0, "pos": list(INSIDE) if inside else list(EXIT)}


def unread(s, name, yes=True):
    """Its look failed this round (live 2026-12-09: the collector's "Too many open files"): module 2 keeps it the main
    (common/lead.py, hold_s), the indicators give it no position."""
    s.party[name] = {**s.party[name], "ok": not yes}


def follow_acts(d):
    a = d["action"] or {}
    return (a.get("do"), a.get("why")) if a.get("do") in ("follow", "stop_follow") else None


def run(s, name, pattern, dt=1.0):
    """pattern: one flag a round, True = the reading inside (map 90). -> the follow / stop_follow of each round."""
    out = []
    for inside in pattern:
        at(s, name, inside)
        out.append(follow_acts(s.round(dt=dt)))
    return out


# the live pattern: mostly inside, one-round flips to the exit, once two rounds (0.83 s apart in the live log)
FLIPS = [True, True, True, False, True, True, True, False, True, True, False, True, True, True, False, False, True]


class Repro(unittest.TestCase):
    def test_one_round_flips_send_no_follow_pairs(self):
        s = mage_sim()
        got = run(s, "Owenfrost", [False])                     # with the others: it follows the tank
        self.assertEqual(got, [("follow", "Owentank 0 yd")])
        got = run(s, "Owenfrost", FLIPS)
        self.assertEqual(got[0], ("stop_follow", "no main"), "inside: the others are away, no main")
        self.assertEqual(got[1:], [None] * (len(FLIPS) - 1), "no follow / stop_follow pair for a one-round flip")
        self.assertIn("follow_lost", s.guard.memory, "still waiting for the main to stay")

    def test_the_two_quick_rounds_of_1631_are_not_enough(self):
        s = mage_sim()
        run(s, "Owenfrost", [False, True])                      # follow, then stop_follow no main
        got = run(s, "Owenfrost", [False, False, True], dt=0.83)  # back two rounds 0.83 s apart, then gone again
        self.assertEqual(got, [None, None, None])

    def test_a_main_back_for_two_rounds_and_1_5_s_is_followed(self):
        s = mage_sim()
        run(s, "Owenfrost", [False, True, True])
        got = run(s, "Owenfrost", [False, False, False, False])  # rounds of 1 s: 0 s, 1 s, 2 s (>= 1.5 s), 3 s
        self.assertEqual(got, [None, None, ("follow", "Owentank 0 yd"), None])

    def test_slower_rounds_follow_on_the_second(self):
        s = mage_sim()
        run(s, "Owenfrost", [False, True, True])
        got = run(s, "Owenfrost", [False, False], dt=1.6)       # 1.6 s apart: two rounds, >= 1.5 s
        self.assertEqual(got, [None, ("follow", "Owentank 0 yd")])

    def test_the_count_starts_again_after_a_flip_away(self):
        s = mage_sim()
        run(s, "Owenfrost", [False, True])
        got = run(s, "Owenfrost", [False, False, True, False, False, False])
        self.assertEqual(got, [None, None, None, None, None, ("follow", "Owentank 0 yd")])

    def test_the_healer_too(self):
        s = healer_sim()
        got = run(s, "Owenheal", [False, True] + FLIPS[1:] + [False, False, False])
        self.assertEqual(got[:2], [("follow", "Owentank 0 yd"), ("stop_follow", "no main")])
        self.assertEqual(got[2:-1], [None] * (len(got) - 3))
        self.assertEqual(got[-1], ("follow", "Owentank 0 yd"), "back three rounds (2 s): followed")


class Others(unittest.TestCase):
    def test_a_fresh_guard_follows_at_once(self):
        """Without a "no main" stop_follow before, a follow goes at once, as before."""
        s = mage_sim()
        self.assertEqual(run(s, "Owenfrost", [False]), [("follow", "Owentank 0 yd")])

    def test_the_lead_chain_away_waits_too(self):
        """The main away for another reason (the tank and the chain on another map): the same wait once back."""
        s = mage_sim()
        s.round()                                               # follow
        s.party["Owentank"] = {**s.party["Owentank"], "map": 1}  # the tank (and the chain) away
        s.party["Owenlight"] = {**s.party["Owenlight"], "map": 1}
        s.party["Owenblade"] = {**s.party["Owenblade"], "map": 1}
        self.assertEqual(follow_acts(s.round()), ("stop_follow", "no main"))
        self.assertEqual(follow_acts(s.round()), None)
        for n in ("Owentank", "Owenlight", "Owenblade"):
            s.party[n] = {**s.party[n], "map": 0}
        self.assertEqual([follow_acts(s.round()) for _ in range(3)], [None, None, ("follow", "Owentank 0 yd")])

    def test_after_the_follow_went_out_the_wait_is_over(self):
        s = mage_sim()
        got = run(s, "Owenfrost", [False, True, False, False, False])  # follow, stop, back: followed at the third round
        self.assertEqual(got[-1], ("follow", "Owentank 0 yd"))
        self.assertNotIn("follow_lost", s.guard.memory)
        s.set("Owenfrost", pos=(EXIT[0] + 8, EXIT[1], EXIT[2]))   # 8 yd off later, the follow broke: re-sent as before
        got = [follow_acts(s.round()) for _ in range(4)]
        self.assertIn(("follow", "Owentank 8 yd, not moving 3 s"), got)

    def test_a_no_main_round_without_a_follow_on_does_not_wait(self):
        """review-small1-20261210 low 3 (r4): nothing to stop, nothing remembered: once the main is here (the first
        round after a fight, a fresh guard) the follow goes at once."""
        s = mage_sim()
        self.assertEqual(run(s, "Owenfrost", [True, True, False]), [None, None, ("follow", "Owentank 0 yd")])
        self.assertNotIn("follow_lost", s.guard.memory)

    def test_a_follow_still_on_is_re_sent_without_the_wait(self):
        """review-small1-20261210 low 3 (r5): the wait is for a new follow only. A follow still on (here the server
        refused the "no main" stop_follow once, STOP_FOLLOW_GIVE_UP 2) goes on as before: the main 20 yd off, the
        follow sent 4 s ago: sent again at once."""
        s = mage_sim()
        self.assertEqual(run(s, "Owenfrost", [False, False, False])[0], ("follow", "Owentank 0 yd"))
        s.game.fail["stop_follow"] = "ERR busy"
        self.assertEqual(run(s, "Owenfrost", [True]), [("stop_follow", "no main")])
        self.assertIsNotNone(s.guard.memory.get("follow"), "refused once: the follow counts as on")
        self.assertIn("follow_lost", s.guard.memory)
        del s.game.fail["stop_follow"]
        s.set("Owentank", pos=(EXIT[0] + 20, EXIT[1], EXIT[2]))
        self.assertEqual(run(s, "Owenfrost", [False]), [("follow", "Owentank 20 yd")])


class UnreadMain(unittest.TestCase):
    """review-small1-20261210 item 1: the main is there, only its look failed this round (common/lead.py keeps it the
    main, the indicators give it pos None; live 2026-12-09 33 of Owenheal's 35 and 30 of Owenfrost's 35 "no main"
    stop_follows were such rounds, "Too many open files"). The follow stops ("no main", as before), nothing starts
    the hysteresis, and the next round with the main's position follows again."""

    def walk(self, fails, rounds=10):
        """The five guards (decide/tests/party.py); the tank walks off 7 yd a round, its look fails in `fails`.
        -> the party, per round {member: its follow / stop_follow} of the healer and the mage. self.lost: the rounds
        after which either had memory["follow_lost"]."""
        p = Party()
        got, self.lost = [], []
        for r in range(rounds):
            p.set("Owentank", ok=r not in fails)
            if r not in fails:
                p.set("Owentank", pos=(r * 7.0, 0, 0))
            res = p.round()
            got.append({n: follow_acts(res[n]) for n in ("Owenheal", "Owenfrost") if follow_acts(res[n])})
            self.lost += [(r, n) for n in ("Owenheal", "Owenfrost") if "follow_lost" in p.guards[n].memory]
        return p, got

    def both(self, act):
        return {"Owenheal": act, "Owenfrost": act}

    def test_one_failed_read_follows_the_next_round(self):
        _p, got = self.walk({2})
        stop = self.both(("stop_follow", "no main"))
        self.assertEqual(got[:4], [self.both(("follow", "Owentank 0 yd")), {}, stop,
                                   self.both(("follow", "Owentank 21 yd"))],
                         "21 yd as before 56d6eb0 (35 yd with the hysteresis)")
        self.assertEqual(self.lost, [], "the failed read started no wait")

    def test_one_failed_read_in_three(self):
        _p, got = self.walk({2, 5, 8})
        stop = self.both(("stop_follow", "no main"))
        self.assertEqual([got[r] for r in (2, 3, 5, 6, 8, 9)],
                         [stop, self.both(("follow", "Owentank 21 yd")), stop, self.both(("follow", "Owentank 42 yd")),
                          stop, self.both(("follow", "Owentank 63 yd"))],
                         "every time the round after (with the hysteresis: no follow from round 2 to 11)")
        self.assertEqual(self.lost, [])

    def test_two_failed_reads_in_a_row(self):
        """The second one finds the follow off already: HOLD, nothing remembered; the round after it follows."""
        _p, got = self.walk({2, 3}, rounds=5)
        self.assertEqual(got[2:], [self.both(("stop_follow", "no main")), {}, self.both(("follow", "Owentank 28 yd"))])
        self.assertEqual(self.lost, [])

    def test_an_unread_round_does_not_restart_the_count(self):
        """After a real "no main" (its own map flipped away) the main is back; one round its look fails: that round
        is no round of the run, nor its end. Back at 0 s, unread at 1 s, read at 2 s: two rounds, 2 s: followed."""
        s = mage_sim()
        run(s, "Owenfrost", [False, True])                        # follow, then stop_follow no main (follow_lost)
        self.assertIn("follow_lost", s.guard.memory)
        got = run(s, "Owenfrost", [False])
        unread(s, "Owentank")
        got.append(follow_acts(s.round()))
        unread(s, "Owentank", False)
        got += run(s, "Owenfrost", [False])
        self.assertEqual(got, [None, None, ("follow", "Owentank 0 yd")])

    def test_the_flips_still_wait_with_unread_rounds_between(self):
        """The 16:28-16:32 pattern with the tank's look failing in some rounds at the exit: still no follow pairs."""
        s = mage_sim()
        run(s, "Owenfrost", [False])
        got = []
        for k, inside in enumerate(FLIPS):
            unread(s, "Owentank", not inside and k % 2 == 0)
            at(s, "Owenfrost", inside)
            got.append(follow_acts(s.round()))
        self.assertEqual(got[0], ("stop_follow", "no main"))
        self.assertEqual(got[1:], [None] * (len(FLIPS) - 1))


class Track(unittest.TestCase):
    def ctx(self, memory, now, main_map=0, main=("Owentank", "2136"), main_pos=(0.0, 0.0, 0.0)):
        ind = {n: {"id": i, "state": "alive", "pos": [0.0, 0.0, 0.0], "map": 0 if n == "Owenfrost" else main_map}
               for n, i in (("Owenfrost", "2138"), ("Owentank", "2136"), ("Owenlight", "2135"))}
        info = {"self": "Owenfrost", "indicators": {"members": ind},
                "main": {"name": main[0], "id": main[1], "pos": list(main_pos) if main_pos else None, "since": None},
                "collected": {"members": {}, "mobs": []}}
        return Context(info, memory, now=now)

    def test_an_unread_round_of_the_main_is_skipped(self):
        """review-small1-20261210 item 1: the run's main there without a position: not counted, not ended."""
        m = {}
        S.main_track(self.ctx(m, 10.0))
        self.assertEqual(S.main_track(self.ctx(m, 11.0, main_pos=None)), {"id": "2136", "since": 10.0, "n": 1, "t": 10.0})
        S.main_track(self.ctx(m, 12.0))
        self.assertEqual(m["main_run"], {"id": "2136", "since": 10.0, "n": 2, "t": 12.0})
        self.assertTrue(S.main_steady(self.ctx(m, 12.0)))
        S.main_track(self.ctx(m, 13.0, main=("Owenlight", "2135"), main_pos=None))
        self.assertNotIn("main_run", m, "another main without a position ends it")

    def test_another_main_starts_a_new_run(self):
        m = {}
        S.main_track(self.ctx(m, 10.0))
        S.main_track(self.ctx(m, 11.0))
        S.main_track(self.ctx(m, 12.0, main=("Owenlight", "2135")))    # the tank died: the paladin leads
        self.assertEqual(m["main_run"], {"id": "2135", "since": 12.0, "n": 1, "t": 12.0})
        self.assertFalse(S.main_steady(self.ctx(m, 12.0, main=("Owenlight", "2135"))))

    def test_main_track(self):
        m = {}
        S.main_track(self.ctx(m, 10.0))
        self.assertEqual(m["main_run"], {"id": "2136", "since": 10.0, "n": 1, "t": 10.0})
        S.main_track(self.ctx(m, 10.0))
        self.assertEqual(m["main_run"]["n"], 1, "the second pass of a round is not a round")
        S.main_track(self.ctx(m, 11.0))
        self.assertEqual((m["main_run"]["n"], m["main_run"]["since"]), (2, 10.0))
        self.assertFalse(S.main_steady(self.ctx(m, 11.0)), "two rounds, 1 s")
        S.main_track(self.ctx(m, 11.6))
        self.assertTrue(S.main_steady(self.ctx(m, 11.6)), "three rounds, 1.6 s")
        S.main_track(self.ctx(m, 12.0, main_map=1))
        self.assertNotIn("main_run", m, "a round without the main ends the run")

    def test_two_rounds_1_5_s_apart_are_steady(self):
        m = {}
        S.main_track(self.ctx(m, 10.0))
        self.assertFalse(S.main_steady(self.ctx(m, 11.6)), "one round only (not tracked at 11.6 yet)")
        S.main_track(self.ctx(m, 11.5))
        self.assertTrue(S.main_steady(self.ctx(m, 11.5)))
        S.main_track(self.ctx(m, 12.0, main_map=1))
        S.main_track(self.ctx(m, 13.0))
        self.assertEqual(m["main_run"], {"id": "2136", "since": 13.0, "n": 1, "t": 13.0}, "a new run")

    def test_limits(self):
        self.assertEqual((S.FOLLOW_BACK_ROUNDS, S.FOLLOW_BACK_S), (2, 1.5))


if __name__ == "__main__":
    unittest.main()
