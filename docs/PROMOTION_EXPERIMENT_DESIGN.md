# Promotion experiment design and sample-size planning

## Why an experiment is needed

The current promotion optimizer is mathematically valid under its configured assumptions, but the response uplift, gross margin, variable operating cost, redemption rate, discount funding share and campaign cost are illustrative. Historical coupon redemption is not randomized treatment assignment and cannot identify causal incremental sales by itself.

The next evidence step is a prospective randomized test. Do not describe the current 4× uplift sensitivity result as an expected real campaign response.

## Proposed pilot

Randomize at the household level. Use four arms:

| Arm | Offer |
|---|---|
| Control | No promotion |
| Treatment 5 | 5% discount |
| Treatment 10 | 10% discount |
| Treatment 15 | 15% discount |

Stratify assignment by forecast-sales tier (low, medium, high) and pre-period purchase-frequency band. Assign before sending offers; keep the assignment stable across stores and channels to avoid cross-arm contamination.

## Primary outcome and analysis

Pre-register one primary outcome before launch: **net contribution per randomized household over a fixed calendar follow-up period**. Build it from actual receipts, COGS or approved gross-margin amounts, discount funding, incremental fulfilment/payment/service costs, campaign contact costs, returns and cancellations. Record stock availability because stockouts can change observed sales.

Estimate treatment effects by intention-to-treat (ITT): compare households by their assigned arm, whether or not they redeem. Redemption is a post-assignment behaviour, not a randomized treatment. Compare each offer arm with control and adjust the family-wise error rate for the three planned comparisons (for example, Bonferroni alpha = 0.05 / 3). Pre-register follow-up length, missing-data rules, stopping rules and subgroup analyses.

## Sample-size calculator

The helper in `scripts/promotion_experiment_design.py` implements a normal-approximation sample size for a two-arm difference in means. It requires:

- baseline standard deviation of the pre-specified primary outcome, estimated from a suitable pre-period or pilot;
- minimum detectable effect (MDE) chosen by the business in the same units as the outcome;
- two-sided alpha and desired statistical power;
- treatment-to-control allocation ratio.

It returns required control and treatment sample sizes. The dashboard defaults to alpha 0.0167 to represent a simple Bonferroni adjustment for three treatment-versus-control comparisons. This is still a planning approximation; allow for attrition, multiple-arm design details, household clustering and any covariate-adjustment plan. Do not use the scenario optimizer's uplift assumptions as baseline variance or MDE.

## Readiness checklist

Before launching a real campaign, obtain and approve:

1. Measured pre-period standard deviation and a business-agreed MDE.
2. Verified household eligibility and a stable randomization key.
3. Real COGS/gross-margin, discount-funding and campaign-cost definitions.
4. Offer delivery and exposure logs, redemption, returns and stock availability.
5. A pre-registered ITT analysis, multiplicity adjustment, follow-up window and stopping rule.
6. Data access, retention and privacy approval for the experiment roster and outcome records.

## Current project status

This is an experiment-design template and sample-size helper only. No campaign has been randomized, no causal effect has been estimated, and no real campaign profitability claim is supported by the current dataset.
