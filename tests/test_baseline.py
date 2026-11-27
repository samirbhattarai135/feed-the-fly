import unittest

from pipeline import baseline


class BaselineTest(unittest.TestCase):
    def test_same_seed_is_deterministic(self):
        first = baseline.run_one(200, 0, seed=7, t_run_ms=50)
        second = baseline.run_one(200, 0, seed=7, t_run_ms=50)
        self.assertEqual(first, second)
        self.assertGreater(len(first), 0)

    def test_silent_without_input(self):
        self.assertEqual(baseline.run_one(0, 0, seed=7, t_run_ms=50), {})

    def test_store_restore_matches_rebuild(self):
        report = baseline.check_equivalence(cases=((200, 0, (1, 2)), (100, 100, (3,))), t_run_ms=100)
        self.assertTrue(all(r["identical"] for r in report), report)
        self.assertGreater(sum(r["n_spikes_rebuild"] for r in report), 0)

    def test_w_in_reset_is_a_noop(self):
        report = baseline.check_w_reset_tiny()
        self.assertGreater(report["n_spikes_in_50ms"], 0)
        self.assertTrue(report["syn_w_identical_before_after"])
        self.assertFalse(report["w_is_neurongroup_variable"])

    def test_taste_levels_rule(self):
        # mean MN9 = Hz / 2, so it reaches 25/50/75% of its 100 Hz maximum at 50/100/150 Hz
        dose = {hz: {"mn9_hz_mean": hz / 2} for hz in baseline.DOSE_RATES}
        self.assertEqual(baseline.taste_levels(dose), [0, 50, 100, 150, 200])

    def test_seeds_are_disjoint(self):
        dose = {baseline.dose_seed(hz, t) for hz in baseline.DOSE_RATES for t in range(30)}
        grid = {baseline.grid_seed(s, b, t) for s in range(5) for b in range(5) for t in range(30)}
        self.assertEqual(len(dose), 21 * 30)
        self.assertEqual(len(grid), 25 * 30)
        self.assertFalse(dose & grid)


if __name__ == "__main__":
    unittest.main()
