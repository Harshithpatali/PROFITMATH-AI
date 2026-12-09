import unittest

import numpy as np
import pandas as pd

from scripts.phase4b_final_holdout_evaluation import (
    build_customer_history,
    forecast_metrics,
    historical_rate_prediction,
    make_holdout_split,
    paired_mae_difference_ci,
)


class FinalHoldoutTests(unittest.TestCase):
    def test_split_preserves_final_fifteen_percent(self):
        split = make_holdout_split(list(range(1, 201)), 0.85)
        self.assertEqual(split["development_day_count"], 170)
        self.assertEqual(split["train_end_day"], 170)
        self.assertEqual(split["holdout_start_day"], 171)
        self.assertEqual(split["holdout_day_count"], 30)
        self.assertEqual(split["forecast_horizon_day_index_difference"], 30)

    def test_split_rejects_unsorted_and_short_day_series(self):
        with self.assertRaises(ValueError):
            make_holdout_split([1, 3, 2] + list(range(4, 105)))
        with self.assertRaises(ValueError):
            make_holdout_split(list(range(1, 50)))

    def test_historical_rate_forecast(self):
        result = historical_rate_prediction([0, 1, 4], [10, 10, 20], 30)
        np.testing.assert_allclose(result, [0.0, 3.0, 6.0])

    def test_forecast_metrics_and_wape(self):
        result = forecast_metrics([2, 4, 0], [1, 2, 3])
        self.assertAlmostEqual(result["mae"], 2.0)
        self.assertAlmostEqual(result["wape"], 1.0)
        self.assertAlmostEqual(result["actual_total"], 6.0)
        self.assertAlmostEqual(result["predicted_total"], 6.0)

    def test_paired_bootstrap_is_reproducible(self):
        p = np.array([1.0, 2.0, 3.0, 4.0])
        b = np.array([2.0, 2.0, 2.0, 2.0])
        y = np.array([1.5, 1.5, 2.5, 4.5])
        first = paired_mae_difference_ci(p, b, y, seed=7, replicates=200)
        second = paired_mae_difference_ci(p, b, y, seed=7, replicates=200)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 2)

    def test_customer_history_uses_only_data_before_cutoff(self):
        events = pd.DataFrame({
            "household_key": ["a", "a", "a", "b", "b"],
            "day_index": [1, 3, 8, 2, 9],
            "receipts": [10.0, 20.0, 100.0, 5.0, 50.0],
        })
        result = build_customer_history(events, train_end_day=5).set_index("household_key")
        self.assertEqual(len(result), 2)
        self.assertEqual(int(result.loc["a", "purchase_days"]), 2)
        self.assertEqual(float(result.loc["a", "mean_day_receipts"]), 15.0)
        self.assertEqual(int(result.loc["a", "T"]), 4)
        self.assertEqual(int(result.loc["b", "purchase_days"]), 1)
        self.assertEqual(int(result.loc["b", "T"]), 3)


if __name__ == "__main__":
    unittest.main()