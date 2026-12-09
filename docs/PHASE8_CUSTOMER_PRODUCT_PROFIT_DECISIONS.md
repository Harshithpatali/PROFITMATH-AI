# Phase 8 — Customer, product and scenario contribution decision intelligence

## Objective

Connect the frozen Phase 4B customer forecasts to product intelligence and constrained marketing decisions. The aim is to demonstrate a coherent retail decision-science workflow, not a claim of realized company profit.

Phase 8 uses only the Phase 4B development interval through \`DAY = 604\`. It does not access the final holdout interval (DAY 605–711), which was consumed once in the completed Phase 4B evaluation and must not be reopened.

## Frozen forecast inputs

- Purchase-day model: BG/NBD with penalizer 0.01.
- Retailer-receipt model: historical purchase-day rate × household mean eligible retailer receipts per purchase-day.
- Forecast horizon: 107 sequential DAY-index units.
- Forecast cohort: households with eligible positive receipt history and \`T > 0\`.
- Households with zero forecast receipts under the frozen historical-rate receipt model are retained in customer-segment reporting but excluded from the promotion decision population.

The forecast receipt formula is:

\`frequency / T × 107 × household mean eligible receipts per purchase-day\`.

This is a forecast-horizon retailer-receipt proxy, not lifetime customer value or contribution profit. The final holdout showed receipt MAE of 234.39 and 7.68% aggregate underprediction, so Phase 8 carries that uncertainty forward rather than assuming the forecast is exact.

## Customer intelligence

The in-memory customer profile combines:

- historical purchase-day frequency, recency and age;
- mean and median receipts per purchase-day;
- BG/NBD expected purchase days over the frozen horizon;
- frozen historical-rate × customer-mean receipt forecast;
- most-receipt department in the development history;
- a forecast-receipt tercile (low / medium / high) for positive-forecast households;
- an RFM-style priority score using recency, purchase frequency and forecast receipts.

The department affinity is descriptive observed-history information, not a causal preference estimate. The code does not export customer keys, individual predictions or offer assignments.

## Product intelligence

Phase 2E's eligibility contract controls product calculations:

- Department/commodity revenue mix is based on eligible positive \`SALES_VALUE\` receipts in the development window.
- Top products are ranked by retailer receipts and number of observed households.
- Native quantity is summarized only from rows flagged \`within_product_unit_demand_eligible\`, and is shown within each \`PRODUCT_ID\`. Quantities are not added or compared across products because their units are not harmonized.
- Product receipts are not product margin or product profit.

## Scenario economics and decision policies

The Phase 8 assumptions file copies the transparent Phase 7 assumption structure. It defines:

- offer depths of 5%, 10% and 15%;
- segment/depth response-uplift assumptions;
- gross-margin and incremental variable-cost rates;
- assumed baseline redemption and retailer discount-funding shares;
- campaign cost per contact;
- a budget cap equal to 3% of positive-forecast decision-population receipts;
- a maximum contact cap equal to 20% of the eligible decision population.

The scenario contribution formula is:

\`assumed incremental receipts × gross margin − discount funding − incremental variable cost − campaign cost\`.

The forecast-horizon contribution proxy before promotion costs is:

\`forecast retailer receipts × (assumed gross margin rate − assumed incremental variable cost rate)\`.

Neither is observed profit. All response and financial inputs are illustrative and not experimentally identified or retailer-approved.

The engine compares five policies under the same constraints:

1. No action.
2. Deterministic-seed random uniform 5% offers.
3. Highest predicted-receipt customers offered 5%.
4. RFM-priority customers offered 5%.
5. MILP selection of zero or one offer per customer and offer depth.

The MILP maximizes assumed incremental contribution, subject to total promotion budget and contact capacity. It can rationally choose no action when every offer has negative scenario contribution.

## Robustness and interpretation

The workflow reports:

- scenario-level contribution, incremental receipt, discount and campaign-cost assumptions;
- spend, remaining budget and budget utilization;
- scenario-model policy regret versus the MILP optimum under the same assumptions;
- Jaccard overlap of optimized customer sets across conservative/base/optimistic scenarios;
- base-scenario uplift-multiplier sensitivity;
- customer-offer break-even uplift multipliers by forecast-value segment and offer depth.

These regret, stability and sensitivity measures are diagnostics within a simulator. They are not empirical policy regret, causal treatment effects or evidence of incremental business profit.

## Outputs

- \`phase8_summary.json\`
- \`phase8_customer_segment_summary.csv\`
- \`phase8_product_category_intelligence.csv\`
- \`phase8_top_products_by_receipts.csv\`
- \`phase8_scenario_policy_comparison.csv\`
- \`phase8_decision_stability.csv\`
- \`phase8_uplift_sensitivity.csv\`
- \`phase8_break_even_uplift.csv\`

All outputs are aggregate only. Customer identifiers, individual predictions and allocation decisions remain in memory and are never exported. Outputs are retained in a GitHub Actions artifact and private Neon Object Storage.

## Reproducibility

Run the workflow [Phase 8 — Customer, Product and Profit Decision Intelligence](../.github/workflows/phase8-customer-profit-decisions.yml). It downloads the pinned Phase 2E artifact, validates the source hash and analytical contract, runs unit tests, and executes the analysis only through the frozen 85% development cutoff.

## Limitations and release gate

- The target is retailer receipts, not gross margin, contribution profit or CLV profit.
- The Phase 4B receipt model has material out-of-time error and aggregate underprediction.
- Single-purchase-day households receive zero under the frozen historical-rate forecast and are excluded from offer allocation.
- Product and category ranks reflect receipts, not profit or causal product lift.
- Cross-product quantity comparisons are not approved.
- The offer-response and cost inputs are scenario assumptions. No campaign uplift is estimated from coupon redemption or the conflicted causal panel.
- Positive scenario results, if any, are not observed retailer outcomes.
- Dashboard development remains deferred until Phase 8's aggregate results, tests and decision diagnostics are reviewed.

**Portfolio positioning:** Phase 8 demonstrates how forecasts, descriptive product intelligence, transparent unit economics and constrained optimization can be connected into a retail decision-support research prototype.