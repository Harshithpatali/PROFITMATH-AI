"""Power and allocation helpers for a pre-registered retail promotion experiment.

The functions deliberately require measured baseline variance and a stakeholder-chosen
minimum detectable effect. They do not infer or invent treatment uplift from historical
coupon redemption or from the scenario assumptions used by the optimizer.
"""
from __future__ import annotations

import math
from scipy.stats import norm


def calculate_two_arm_sample_size(
    baseline_standard_deviation: float,
    minimum_detectable_effect: float,
    alpha: float = 0.05,
    power: float = 0.80,
    treatment_to_control_ratio: float = 1.0,
) -> dict:
    """Normal-approximation sample size for a two-sided difference in means."""
    values = (
        baseline_standard_deviation, minimum_detectable_effect, alpha,
        power, treatment_to_control_ratio,
    )
    if not all(math.isfinite(float(value)) for value in values):
        raise ValueError("All sample-size inputs must be finite")
    if baseline_standard_deviation <= 0 or minimum_detectable_effect <= 0:
        raise ValueError("Baseline standard deviation and MDE must be positive")
    if not 0 < alpha < 1 or not 0 < power < 1 or treatment_to_control_ratio <= 0:
        raise ValueError("Invalid alpha, power or allocation ratio")

    z_alpha = float(norm.ppf(1 - alpha / 2))
    z_power = float(norm.ppf(power))
    ratio = float(treatment_to_control_ratio)
    control_n = math.ceil(
        (z_alpha + z_power) ** 2
        * float(baseline_standard_deviation) ** 2
        * (1 + 1 / ratio)
        / float(minimum_detectable_effect) ** 2
    )
    treatment_n = math.ceil(control_n * ratio)
    return {
        "control_sample_size": int(control_n),
        "treatment_sample_size": int(treatment_n),
        "total_sample_size": int(control_n + treatment_n),
        "alpha_two_sided": float(alpha),
        "power": float(power),
        "minimum_detectable_effect": float(minimum_detectable_effect),
        "baseline_standard_deviation": float(baseline_standard_deviation),
        "treatment_to_control_ratio": ratio,
        "method": "Normal approximation for an independent two-arm difference in means; increase sample size for multiple-arm multiplicity, attrition and household clustering.",
    }


def experiment_protocol() -> dict:
    """Return a conservative, pre-registration-ready retail promotion design."""
    return {
        "randomization_unit": "Household",
        "stratification": [
            "Forecast-sales tier (low, medium, high)",
            "Pre-period purchase-frequency band",
        ],
        "arms": [
            {"arm": "Control", "offer": "No promotion"},
            {"arm": "Treatment_5", "offer": "5% discount"},
            {"arm": "Treatment_10", "offer": "10% discount"},
            {"arm": "Treatment_15", "offer": "15% discount"},
        ],
        "primary_estimand": "Intention-to-treat difference in net contribution per randomized household over a pre-specified calendar follow-up period.",
        "primary_analysis": "Intention-to-treat (ITT): compare every treatment arm with control using assigned treatment, not coupon redemption; pre-specify multiplicity adjustment for the three treatment-control comparisons.",
        "required_pre_period_inputs": [
            "Baseline per-household primary-outcome standard deviation",
            "Business-selected minimum detectable effect in the same outcome units",
            "Expected eligible population and expected attrition",
        ],
        "required_outcome_fields": [
            "Assignment arm and assignment timestamp",
            "Offer delivery and exposure status",
            "Eligible sales receipts",
            "COGS or approved gross-margin amount",
            "Discount amount and retailer funding share",
            "Incremental fulfilment/payment/service costs",
            "Campaign contact cost",
            "Returns and cancellations",
            "Stock availability or stockout exposure",
        ],
        "design_guardrails": [
            "Assign households before offer delivery and keep assignment stable across channels and stores.",
            "Analyze by assigned arm (intention-to-treat); redemption is a post-assignment behaviour, not randomized treatment.",
            "Pre-register the primary outcome, follow-up window, MDE, power, multiplicity correction and stopping rule.",
            "Do not claim causal uplift from this observational dataset or from the current scenario optimizer.",
            "Use a calendar-based prospective follow-up for the real campaign; historical DAY indices are not calendar dates.",
        ],
        "status": "Design template only; no experiment has been run and no treatment effect is estimated.",
    }
