"""Comparison arithmetic on a SYNTHETIC baseline (made-up numbers, not Brian2 output)."""
import math
import unittest

from pipeline.compare import combined_se_distance, compare, jaccard


def synthetic_baseline():
    return {"union_flywire_ids": [1, 2, 3, 4],
            "grid": {"0,0": {"mn9_hz_mean": 10.0, "mn9_hz_sem": 1.0, "n_active_neurons": 3, "active_flywire_ids": [1, 2, 3]},
                     "4,0": {"mn9_hz_mean": 90.0, "mn9_hz_sem": 0.0, "n_active_neurons": 4}}}


class Compare(unittest.TestCase):
    def test_distance(self):
        self.assertAlmostEqual(combined_se_distance(10, 3, 16, 4), 6 / 5)
        self.assertEqual(combined_se_distance(5, 0, 5, 0), 0.0)
        self.assertTrue(math.isinf(combined_se_distance(5, 0, 6, 0)))

    def test_jaccard(self):
        self.assertEqual(jaccard({1, 2}, {2, 3}), 1 / 3)
        self.assertEqual(jaccard(set(), set()), 1.0)

    def test_flags_two_vs_bonferroni(self):
        base = synthetic_baseline()
        rates = [12.5] * 30
        # constant rates: golden se = 0, so z = 2.5 / 1 = 2.5: fails 2 SE, passes 3.1 SE
        out = compare(base, {"0,0": {"rates": rates, "active_ids": [1, 2]},
                             "4,0": {"rates": [90.0] * 30, "active_ids": [1, 2, 3, 4]}})
        cell = out["cells"]["0,0"]
        self.assertAlmostEqual(cell["combined_se_distance"], 2.5)
        self.assertFalse(cell["within_2se"])
        self.assertTrue(cell["within_3p1se_bonferroni"])
        self.assertAlmostEqual(cell["jaccard"], 2 / 3)  # per-cell Brian2 set {1,2,3}
        self.assertAlmostEqual(out["cells"]["4,0"]["jaccard"], 1.0)  # no per-cell set: falls back to union
        self.assertTrue(out["cells"]["4,0"]["within_2se"])
        self.assertTrue(out["pass"])
        self.assertEqual((out["n_within_2se"], out["n_within_3p1se_bonferroni"]), (1, 2))


if __name__ == "__main__":
    unittest.main()
