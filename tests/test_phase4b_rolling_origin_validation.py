import unittest
import numpy as np
from scripts.phase4b_rolling_origin_validation import make_splits, metric, paired_mae_difference_ci


class RollingOriginTests(unittest.TestCase):
    def test_four_expanding_folds_stop_at_sealed_holdout(self):
        days = list(range(1, 712))
        folds = make_splits(days)
        self.assertEqual(len(folds), 4)
        self.assertEqual([row["train_end_index"] for row in folds], [318, 390, 461, 532])
        self.assertEqual([row["validation_end_index"] for row in folds], [390, 461, 532, 603])
        for left, right in zip(folds, folds[1:]):
            self.assertEqual(left["validation_end_index"], right["train_end_index"])
        self.assertLess(folds[-1]["validation_end_index"], 604)

    def test_metric_values_and_shape_validation(self):
        result = metric([2, 4, 6], [1, 4, 8])
        self.assertAlmostEqual(result["mae"], 1.0)
        self.assertAlmostEqual(result["rmse"], np.sqrt(5 / 3))
        with self.assertRaisesRegex(ValueError, "matching shapes"):
            metric([1], [1, 2])
        with self.assertRaisesRegex(ValueError, "finite"):
            metric([np.nan], [0])

    def test_paired_bootstrap_is_reproducible(self):
        predicted = np.array([2.0, 3.0, 4.0, 5.0])
        baseline = np.array([2.5, 3.5, 4.5, 5.5])
        actual = np.array([2.0, 3.0, 4.0, 5.0])
        a = paired_mae_difference_ci(predicted, baseline, actual, seed=7, replicates=50)
        b = paired_mae_difference_ci(predicted, baseline, actual, seed=7, replicates=50)
        self.assertEqual(a, b)
        self.assertEqual(len(a), 2)


if __name__ == "__main__":
    unittest.main()
