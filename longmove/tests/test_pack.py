"""Packs in the danger check (wow commander 2026-12-12, msg_c68c1cb72e3b plan 3): normal mobs 3+ levels above the
main count when 3+ of them stand within 30 yd; one alone does not; elites / NPCs keep their own line."""
import json
import unittest

from longmove import config
from longmove import danger as D

L = D.Levels(7, 3, True, 3, 3, 30.0)


def mob(i, x, level=39, name="Thundering Exile", rank="normal", kind="creature", y=0.0):
    return {"id": i, "name": name, "reaction": "hostile", "alive": True, "level": level, "rank": rank, "kind": kind,
            "pos": [float(x), float(y), 0.0]}


CAMP = [mob(1, 0), mob(2, 10), mob(3, 25)]


class InPacks(unittest.TestCase):
    def test_three_together(self):
        self.assertEqual(len(D.in_packs(CAMP, 35, L)), 3)

    def test_one_or_two_alone_do_not(self):
        self.assertEqual(D.in_packs(CAMP[:2], 35, L), set())
        self.assertEqual(D.in_packs([mob(1, 0), mob(2, 40), mob(3, 80)], 35, L), set())   # 40 yd apart

    def test_only_the_ones_within_yd_of_enough(self):
        far = mob(4, 200)
        got = D.in_packs(CAMP + [far], 35, L)
        self.assertEqual(got, {id(m) for m in CAMP})

    def test_level_line(self):
        self.assertEqual(D.in_packs([mob(i, i, level=37) for i in range(3)], 35, L), set())   # 2 above
        self.assertEqual(len(D.in_packs([mob(i, i, level=38) for i in range(3)], 35, L)), 3)  # 3 above

    def test_mixed_names_count_together(self):
        mixed = [mob(1, 0, name="A"), mob(2, 5, name="B"), mob(3, 9, name="C")]
        self.assertEqual(len(D.in_packs(mixed, 35, L)), 3)

    def test_npcs_elites_dead_friendly_are_not_pack_mobs(self):
        odd = [mob(1, 0), mob(2, 5), mob(3, 9, kind="npc"), mob(4, 9, rank="elite")]
        dead = dict(mob(5, 3), alive=False)
        friendly = dict(mob(6, 3), reaction="friendly")
        self.assertEqual(D.in_packs(odd + [dead, friendly], 35, L), set())

    def test_off(self):
        self.assertEqual(D.in_packs(CAMP, 35, D.Levels(7, 3, True)), set())
        self.assertEqual(D.in_packs(CAMP, 35, D.Levels(7, 3, True, 0)), set())
        self.assertFalse(D.Levels(0, 0, False, 0))
        self.assertTrue(D.Levels(0, 0, False, 3))


class Memory(unittest.TestCase):
    def test_learnt_with_the_pack_flag_and_kept(self):
        m = D.Memory()
        self.assertTrue(m.learn(CAMP, 0, 35, L, 1000.0))
        e = m.entries["0|Thundering Exile"]
        self.assertTrue(e["pack"])
        again = D.Memory(json.loads(json.dumps(m.to_json())))
        self.assertTrue(again.entries["0|Thundering Exile"]["pack"])

    def test_one_alone_is_not_learnt(self):
        m = D.Memory()
        self.assertFalse(m.learn([mob(1, 0)], 0, 35, L, 1000.0))
        self.assertEqual(m.entries, {})

    def test_hits_and_its_text(self):
        m = D.Memory()
        m.learn(CAMP, 0, 35, L, 1000.0)
        h = m.hits(0, [[-60.0, 0.0, 0.0], [60.0, 0.0, 0.0]], 40, 35, L, here=[-300.0, 0.0, 0.0])
        self.assertEqual([x["name"] for x in h], ["Thundering Exile"])
        self.assertTrue(h[0]["pack"])
        self.assertIn("成群出现", D.describe(h[0], "Owentank", 35))

    def test_the_party_outgrows_it(self):
        m = D.Memory()
        m.learn(CAMP, 0, 35, L, 1000.0)
        e = m.entries["0|Thundering Exile"]
        self.assertTrue(D.entry_counts(e, 36, L))
        self.assertFalse(D.entry_counts(e, 37, L))     # 39 is only 2 above now
        self.assertFalse(m.hits(0, [[-60.0, 0.0, 0.0], [60.0, 0.0, 0.0]], 40, 37, L, here=[-300.0, 0.0, 0.0]))

    def test_one_that_counts_by_its_own_line_is_no_pack_hit(self):
        m = D.Memory()
        m.learn([mob(1, 0, level=45)], 0, 35, L, 1000.0)
        h = m.hits(0, [[-60.0, 0.0, 0.0], [60.0, 0.0, 0.0]], 40, 35, L, here=[-300.0, 0.0, 0.0])
        self.assertEqual(len(h), 1)
        self.assertNotIn("pack", h[0])

    def test_state_says_pack(self):
        m = D.Memory()
        m.learn(CAMP, 0, 35, L, 1000.0)
        st = m.state(35, L)
        self.assertTrue(st[0]["pack"] and st[0]["counts_now"])


class LiveHits(unittest.TestCase):
    def test_a_camp_on_the_path_ahead(self):
        hits = D.live_hits(CAMP, [-100.0, 0.0, 0.0], [[100.0, 0.0, 0.0]], 40, 35, L)
        self.assertEqual(len(hits), 3)
        self.assertTrue(all(h.get("pack") for h in hits))

    def test_one_alone_on_the_path_does_not_stop(self):
        self.assertEqual(D.live_hits(CAMP[:1], [-100.0, 0.0, 0.0], [[100.0, 0.0, 0.0]], 40, 35, L), [])


class Config(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual((config.DEFAULTS["danger_pack_levels"], config.DEFAULTS["danger_pack_n"],
                          config.DEFAULTS["danger_pack_yd"]), (3, 3, 30.0))

    def test_to_json(self):
        self.assertEqual(L.to_json()["pack"], {"levels": 3, "n": 3, "yd": 30.0})


if __name__ == "__main__":
    unittest.main()


class Crowds(unittest.TestCase):
    """Crowds (wow commander 2026-12-12 msg_d65f7a852fe8, the 17:42 Mirefin wipe): crowd_n normal mobs within crowd_yd
    at crowd_levels or more above the main (here 6, -2, 30) count, even when none is 3 above it."""
    C = D.Levels(7, 3, True, 3, 3, 30.0, 6, -2, 30.0)
    NEST = [mob(i, i * 4, level=35 + i % 4, name="Mirefin Murloc") for i in range(8)]   # 35-38, 28 yd wide

    def test_a_nest_of_eight_counts_a_pack_rule_alone_does_not(self):
        self.assertEqual(D.in_packs(self.NEST, 35, L), set(), "none of them 3+ above except one 38")
        self.assertEqual(len(D.in_crowds(self.NEST, 35, self.C)), 8)
        self.assertEqual(len(D.in_packs(self.NEST, 35, self.C)), 8, "in_packs counts the crowd's too")

    def test_too_few_too_low_or_spread_do_not(self):
        self.assertEqual(D.in_crowds(self.NEST[:5], 35, self.C), set())
        self.assertEqual(D.in_crowds([mob(i, i, level=32) for i in range(8)], 35, self.C), set(), "3 below")
        self.assertEqual(D.in_crowds([mob(i, i * 40, level=36) for i in range(8)], 35, self.C), set())

    def test_off_by_default(self):
        self.assertEqual(D.in_crowds(self.NEST, 35, L), set())
        self.assertEqual(config.DEFAULTS_RANGED["danger_crowd_n"][0] if hasattr(config, "DEFAULTS_RANGED") else 0, 0)
        self.assertTrue(D.Levels(0, 0, False, 0, 3, 30.0, 6))

    def test_learnt_with_the_crowd_flag_counts_at_the_crowd_line(self):
        m = D.Memory()
        self.assertTrue(m.learn(self.NEST, 1, 35, self.C, 1000.0))
        e = m.entries["1|Mirefin Murloc"]
        self.assertTrue(e["crowd"])
        self.assertTrue(D.entry_counts(e, 35, self.C))
        self.assertTrue(D.entry_counts(e, 40, self.C), "38 >= 40 - 2")
        self.assertFalse(D.entry_counts(e, 41, self.C))
        again = D.Memory(json.loads(json.dumps(m.to_json())))
        self.assertTrue(again.entries["1|Mirefin Murloc"]["crowd"])
        h = m.hits(1, [[-60.0, 0.0, 0.0], [60.0, 0.0, 0.0]], 40, 35, self.C, here=[-300.0, 0.0, 0.0])
        self.assertEqual([x["name"] for x in h], ["Mirefin Murloc"])
