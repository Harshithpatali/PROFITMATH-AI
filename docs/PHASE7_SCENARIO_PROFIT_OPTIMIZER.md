# Phase 7 — Scenario-based contribution-profit allocation

## Objective

Compare no-action, a random uniform offer, a simple high-value targeting heuristic and a constrained mixed-integer allocation. The module shows how a retailer could reason about offer allocation when response and cost data are incomplete. It is a scenario simulator, not an empirical estimate of causal uplift or actual profit.

## Customer forecast baseline

The base receipt forecast uses the candidate selected by Phase 4B across four expanding-window validation folds: historical purchase-day rate multiplied by each repeat household's mean historical retailer receipts per purchase day. The forecast horizon equals the most recent rolling validation window length. The decision population contains repeat buyers with positive predicted receipts.

The final 15% of ordered DAY indices remains sealed. Phase 7 queries customer-day events only through the 85% decision boundary and does not open the final holdout.

## Explicit scenario assumptions

The committed JSON assumption file supplies illustrative:
- demand uplift by predicted-receipt segment and discount depth;
- gross margin rate;
- incremental variable operating cost rate;
- redemption share on baseline sales;
- retailer-funded share of discount;
- campaign cost per contacted household;
- promotional budget and maximum contact share.

None of these values are learned from Dunnhumby outcomes. The source has retailer receipt data but no complete COGS, fulfilment, payment, service, returns or campaign-cost ledger. The response uplifts are not causal and the cost inputs are not actual costs.

## Contribution formula

Incremental contribution = incremental receipts × gross margin rate − discount funding − incremental variable operating cost − campaign cost.

Discount funding = offer depth × retailer-funded share × (baseline receipts × assumed baseline redemption share + incremental receipts).

Promotional budget spend = discount funding + campaign cost.

The optimizer maximizes scenario contribution subject to at most one offer per customer, the overall budget cap and the maximum contact count.

## Benchmarks

1. No action.
2. Uniform offer: fixed benchmark offer to a deterministic random subset within the budget and contact cap.
3. High-value heuristic: same offer to customers with the highest predicted base receipts within the same constraints.
4. MILP optimized: choose no offer or one of the supported depths for each customer, maximizing assumed contribution.

## Completed scenario-run result

The completed run scored 2,489 repeat households using the rolling-origin-selected historical-rate × customer-mean receipt baseline. The decision population's forecast base receipts total 865,961.74 dataset monetary units. The budget cap was 25,978.85 units and the contact cap was 497 households.

Under all three committed assumption sets, the MILP selected no offers. The fixed 5% offer benchmarks generated negative expected scenario contribution:

| Scenario | Uniform 5% offer | High-value 5% heuristic | MILP allocation |
|---|---:|---:|---:|
| Conservative | -1,619.07 | -4,186.44 | 0.00 (no action) |
| Base | -1,922.12 | -5,065.25 | 0.00 (no action) |
| Optimistic | -2,089.86 | -5,156.46 | 0.00 (no action) |

These are outputs of the illustrative assumptions, not observed or causal profit estimates. The no-action allocation is the optimizer's economically consistent choice under this parameter set. The result should prompt calibration of discount funding, baseline redemption, margin and response assumptions; it does not establish that real retailer promotions are unprofitable.

## Outputs

- phase7_scenario_profit_summary.json
- phase7_policy_comparison.csv

The outputs are aggregate only. No household identifiers or raw customer-level allocation file is generated.

## Decision boundary

The results are expected scenario economics, not actual contribution profit, causal ROI or evidence that any uplift will occur. Operational deployment requires retailer-specific finance inputs, measured redemption and discount funding, verified cost rates, experimentally supported response curves and out-of-time decision validation.
