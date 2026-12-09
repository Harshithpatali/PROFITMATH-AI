import unittest

from scripts.promotion_experiment_design import (
    calculate_two_arm_sample_size,
    experiment_protocol,
)


class PromotionExperimentDesignTests(unittest.TestCase):
    def test_equal_allocation_returns_balanced_sample(self):
        result = calculate_two_arm_sample_size(
            baseline_standard_deviation=100,
            minimum_detectable_effect=20,
            alpha=0.05,
            power=0.80,
        )
        self.assertEqual(result["control_sample_size"], result["treatment_sample_size"])
        self.assertGreater(result["total_sample_size"], 0)

    def test_smaller_effect_requires_larger_sample(self):
        large_effect = calculate_two_arm_sample_size(100, 30)
        small_effect = calculate_two_arm_sample_size(100, 15)
        self.assertGreater(small_effect["total_sample_size"], large_effect["total_sample_size"])

    def test_rejects_invalid_inputs(self):
        with self.assertRaises(ValueError):
            calculate_two_arm_sample_size(0, 10)
        with self.assertRaises(ValueError):
            calculate_two_arm_sample_size(10, -1)
        with self.assertRaises(ValueError):
            calculate_two_arm_sample_size(10, 1, alpha=1.0)

    def test_protocol_uses_intention_to_treat_and_household_randomization(self):
        protocol = experiment_protocol()
        self.assertEqual(protocol["randomization_unit"], "Household")
        self.assertIn("intention-to-treat", protocol["primary_analysis"].lower())
        self.assertEqual(len(protocol["arms"]), 4)
        self.assertIn("Design template only", protocol["status"])


if __name__ == "__main__":
    unittest.main()
