import unittest
import numpy as np

from scripts.phase7_scenario_profit_optimizer import compute_action_economics, solve_optimizer


class ScenarioOptimizerTests(unittest.TestCase):
    def test_contribution_formula_is_explicit(self):
        config = {
            "base_uplift_by_segment_and_depth": {
                "low": [0.05], "medium": [0.05], "high": [0.05],
            }
        }
        scenario = {
            "uplift_multiplier": 1.0,
            "gross_margin_rate": 0.30,
            "incremental_variable_cost_rate": 0.08,
            "existing_sales_redemption_share": 0.30,
            "retailer_discount_funding_share": 1.0,
            "campaign_cost_per_contact": 0.15,
        }
        result = compute_action_economics(np.array([100.0]), ["medium"], [0.10], config, scenario)
        self.assertAlmostEqual(result["incremental_contribution"][0, 0], -2.55)
        self.assertAlmostEqual(result["promo_spend"][0, 0], 3.65)

    def test_optimizer_obeys_budget_contact_and_single_offer_constraints(self):
        contribution = np.array([
            [10.0, 12.0], [8.0, 11.0], [4.0, 6.0], [-2.0, -1.0],
        ])
        spend = np.array([
            [4.0, 6.0], [4.0, 6.0], [4.0, 6.0], [4.0, 6.0],
        ])
        selected = solve_optimizer(contribution, spend, budget_cap=10.0, contact_cap=2)
        self.assertLessEqual(len(selected), 2)
        self.assertLessEqual(sum(spend[i, j] for i, j in selected), 10.0 + 1e-9)
        self.assertEqual(len({i for i, _ in selected}), len(selected))
        self.assertTrue(all(contribution[i, j] > 0 for i, j in selected))
        self.assertEqual(set(selected), {(0, 1), (1, 0)})

    def test_optimizer_returns_no_action_if_every_offer_is_negative(self):
        contribution = np.array([[-2.0, -1.0], [-3.0, -4.0]])
        spend = np.ones((2, 2))
        self.assertEqual(solve_optimizer(contribution, spend, budget_cap=10.0, contact_cap=2), [])


if __name__ == "__main__":
    unittest.main()
