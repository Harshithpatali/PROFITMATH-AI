import unittest

import pandas as pd

from scripts.interactive_promotion_optimizer import optimize_interactive_scenario


class InteractiveOptimizerTests(unittest.TestCase):
    def setUp(self):
        self.profiles = pd.DataFrame({
            "forecast_receipts": [100.0, 200.0, 300.0, 400.0],
            "segment": ["low", "medium", "high", "high"],
            "rfm_priority_score": [0.2, 0.5, 0.8, 0.9],
        })
        self.uplift = {
            "low": [0.01, 0.02, 0.03],
            "medium": [0.02, 0.04, 0.06],
            "high": [0.025, 0.05, 0.075],
        }
        self.depths = [0.05, 0.10, 0.15]

    def test_negative_economics_recommend_no_action(self):
        result = optimize_interactive_scenario(
            self.profiles, self.uplift, self.depths,
            uplift_multiplier=0.0, gross_margin_rate=0.2,
            variable_cost_rate=0.1, existing_sales_redemption_share=0.5,
            discount_funding_share=1.0, campaign_cost_per_contact=1.0,
            budget_share=0.5, contact_share=0.5,
        )
        self.assertEqual(result["households_selected"], 0)
        self.assertEqual(result["expected_incremental_contribution"], 0.0)

    def test_positive_economics_obey_budget_and_contact_limits(self):
        result = optimize_interactive_scenario(
            self.profiles, self.uplift, self.depths,
            uplift_multiplier=10.0, gross_margin_rate=0.8,
            variable_cost_rate=0.01, existing_sales_redemption_share=0.0,
            discount_funding_share=0.0, campaign_cost_per_contact=0.01,
            budget_share=0.2, contact_share=0.5,
        )
        self.assertGreater(result["households_selected"], 0)
        self.assertLessEqual(result["households_selected"], result["contact_cap"])
        self.assertLessEqual(result["promotion_spend"], result["budget_cap"] + 1e-8)
        self.assertGreater(result["expected_incremental_contribution"], 0)
        self.assertFalse(result["selected_customer_rows_or_assignments_exported"])

    def test_rejects_invalid_scenario_inputs(self):
        with self.assertRaises(ValueError):
            optimize_interactive_scenario(
                self.profiles, self.uplift, self.depths,
                uplift_multiplier=1.0, gross_margin_rate=1.5,
                variable_cost_rate=0.1, existing_sales_redemption_share=0.2,
                discount_funding_share=1.0, campaign_cost_per_contact=0.1,
                budget_share=0.2, contact_share=0.5,
            )


if __name__ == "__main__":
    unittest.main()
