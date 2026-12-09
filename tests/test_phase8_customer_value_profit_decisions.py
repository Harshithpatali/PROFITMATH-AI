import unittest

import numpy as np
import pandas as pd

from scripts.phase8_customer_value_profit_decisions import (
    break_even_uplift_summary,
    calculate_action_economics,
    forecast_category_sales,
    jaccard,
    make_value_segments,
    select_fixed_offer,
    solve_optimizer,
    validate_assumptions,
)


class Phase8DecisionTests(unittest.TestCase):
    def setUp(self):
        self.uplift = {
            "low": [0.01, 0.02, 0.03],
            "medium": [0.02, 0.04, 0.06],
            "high": [0.03, 0.05, 0.08],
        }
        self.scenario = {
            "uplift_multiplier": 1.0,
            "gross_margin_rate": 0.40,
            "incremental_variable_cost_rate": 0.05,
            "existing_sales_redemption_share": 0.10,
            "retailer_discount_funding_share": 0.25,
            "campaign_cost_per_contact": 0.10,
        }
        self.depths = [0.05, 0.10, 0.15]

    def test_assumption_validation_rejects_missing_segment(self):
        config = {
            "offer_depths": self.depths,
            "base_uplift_by_segment_and_depth": {"low": [0.01], "medium": [0.02], "high": [0.03]},
            "scenarios": {"base": self.scenario},
            "budget_share_of_forecast_receipts": 0.03,
            "maximum_contact_share": 0.2,
        }
        with self.assertRaises(ValueError):
            validate_assumptions(config)

    def test_contribution_formula(self):
        result = calculate_action_economics(
            np.array([100.0]), ["low"], [0.10],
            {"low": [0.20], "medium": [0.20], "high": [0.20]},
            self.scenario,
        )
        # Incremental receipts 20; gross increment 8; discount 0.1*(10+20)*0.25=0.75;
        # variable cost 1; campaign cost 0.1; contribution = 6.15.
        self.assertAlmostEqual(result["incremental_receipts"][0, 0], 20.0)
        self.assertAlmostEqual(result["discount_cost"][0, 0], 0.75)
        self.assertAlmostEqual(result["incremental_contribution"][0, 0], 6.15)

    def test_milp_enforces_budget_contact_and_one_offer(self):
        contribution = np.array([
            [5.0, 8.0, 11.0],
            [6.0, 9.0, 12.0],
            [3.0, 4.0, 5.0],
        ])
        spend = np.array([
            [2.0, 4.0, 6.0],
            [2.0, 4.0, 6.0],
            [2.0, 4.0, 6.0],
        ])
        selected = solve_optimizer(contribution, spend, budget_cap=8.0, contact_cap=2)
        self.assertLessEqual(len(selected), 2)
        self.assertLessEqual(sum(spend[i, j] for i, j in selected), 8.0 + 1e-9)
        self.assertEqual(len({i for i, _ in selected}), len(selected))
        self.assertTrue(all(contribution[i, j] > 0 for i, j in selected))

    def test_milp_chooses_no_action_for_negative_contribution(self):
        contribution = np.array([[-5.0, -2.0], [-1.0, -3.0]])
        spend = np.array([[1.0, 2.0], [1.0, 2.0]])
        selected = solve_optimizer(contribution, spend, budget_cap=10.0, contact_cap=2)
        self.assertEqual(selected, [])

    def test_fixed_benchmark_obeys_budget_and_contact(self):
        spend = np.array([[2.0], [3.0], [4.0], [1.0]])
        selected = select_fixed_offer(
            spend, offer_index=0, budget_cap=5.0, contact_cap=2,
            order=[0, 1, 2, 3],
        )
        self.assertLessEqual(len(selected), 2)
        self.assertLessEqual(sum(spend[i, j] for i, j in selected), 5.0 + 1e-9)

    def test_value_segments_are_deterministic_and_keep_zero_forecast_group(self):
        frame = pd.DataFrame({
            "forecast_receipts": [0.0, 10.0, 20.0, 30.0, 40.0, 50.0],
            "days_since_last_purchase": [100, 20, 30, 10, 4, 2],
            "purchase_days": [1, 2, 3, 4, 5, 6],
        })
        first = make_value_segments(frame)
        second = make_value_segments(frame)
        self.assertEqual(first["forecast_value_segment"].tolist(), second["forecast_value_segment"].tolist())
        self.assertEqual(first.loc[0, "forecast_value_segment"], "no_positive_repeat_forecast")
        self.assertEqual(set(first.loc[1:, "forecast_value_segment"]), {"low", "medium", "high"})
        self.assertTrue(first["rfm_priority_score"].between(0, 1).all())

    def test_category_forecast_uses_development_only_folds_and_emits_horizon(self):
        days = list(range(1, 201))
        rows = []
        for day in days:
            rows.append({
                "day_index": day, "department": "GROCERY",
                "commodity": "A", "retailer_receipts": float(10 + (day % 7)),
            })
            rows.append({
                "day_index": day, "department": "MEAT",
                "commodity": "B", "retailer_receipts": float(5 + (day % 3)),
            })
        forecast, summary = forecast_category_sales(
            pd.DataFrame(rows), days, horizon=30
        )
        self.assertEqual(len(forecast), 2)
        self.assertTrue((forecast["forecast_retailer_receipts"] >= 0).all())
        self.assertEqual(set(forecast["forecast_horizon_day_index_units"]), {30})
        self.assertIn(summary["selected_method"], {"trailing_28_mean", "seasonal_naive_7"})
        self.assertEqual(len(summary["validation_folds"]), 6)
        self.assertTrue(all(
            fold["validation_end_DAY"] <= days[-1]
            for fold in summary["validation_folds"]
        ))

    def test_jaccard_empty_and_partial_sets(self):
        self.assertIsNone(jaccard(set(), set()))
        self.assertEqual(jaccard(set(), {1}), 0.0)
        self.assertAlmostEqual(jaccard({1, 2}, {2, 3}), 1.0 / 3.0)

    def test_break_even_thresholds_are_positive_or_missing(self):
        values = break_even_uplift_summary(
            np.array([100.0, 200.0, 300.0]),
            ["low", "medium", "high"],
            [0.05, 0.10, 0.15],
            self.uplift,
            self.scenario,
        )
        self.assertEqual(len(values), 9)
        for row in values:
            threshold = row["break_even_uplift_multiplier_median"]
            self.assertTrue(threshold is None or threshold > 0)


if __name__ == "__main__":
    unittest.main()