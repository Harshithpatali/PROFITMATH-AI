import unittest
import numpy as np
from scripts.phase4b_rolling_origin_validation import (
    forecast_calibration_bins, forecast_error_distribution,
    make_splits, metric, paired_mae_difference_ci,
)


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

    def test_calibration_bins_are_aggregate_only_and_ordered(self):
        rows = forecast_calibration_bins(
            np.arange(1, 101, dtype=float),
            np.arange(2, 102, dtype=float),
            fold=1, target="purchase_days", model="bg_nbd", bins=10,
        )
        self.assertEqual(len(rows), 10)
        self.assertEqual(sum(row["households"] for row in rows), 100)
        self.assertEqual([row["forecast_bin"] for row in rows], list(range(1, 11)))
        self.assertNotIn("household_key", rows[0])

    def test_error_distribution_reports_bootstrap_and_residual_quantiles(self):
        result = forecast_error_distribution(
            [1, 2, 3, 4], [2, 2, 5, 2], fold=2,
            target="retailer_receipts", model="customer_mean", seed=8, replicates=200,
        )
        self.assertEqual(result["households"], 4)
        self.assertLessEqual(result["mae_bootstrap_95ci_low"], result["mae"])
        self.assertGreaterEqual(result["mae_bootstrap_95ci_high"], result["mae"])
        self.assertLess(result["residual_p05"], result["residual_p95"])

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
