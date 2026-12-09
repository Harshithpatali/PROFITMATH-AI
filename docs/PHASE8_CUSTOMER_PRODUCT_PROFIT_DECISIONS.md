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
- highest-receipt department in the development history, restricted to classified merchandise;
- a forecast-receipt tercile (low / medium / high) for positive-forecast households;
- an RFM-style priority score using recency, purchase frequency and forecast receipts.

The department affinity is descriptive observed-history information, not a causal preference estimate. The code does not export customer keys, individual predictions or offer assignments.

## Product intelligence

Phase 2E's eligibility contract controls product calculations:

- Department/commodity revenue mix is based on eligible positive \`SALES_VALUE\` receipts for **classified merchandise only** in the development window.
- Gasoline/fuel and miscellaneous-sale classes are excluded from merchandise product/category rankings and disclosed separately in the run summary.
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

## Completed run

The corrected Phase 8 workflow completed successfully:

- Workflow: [run 48297719302](https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48297719302).
- Aggregate artifact: [Phase 8 results](https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48297719302/artifacts/16280688622).
- The run verified the Phase 2E source SHA-256, the 2,595,732-row contract and the required schema; all eight Phase 8 unit tests passed.
- It queried transaction records only through the frozen development cutoff DAY 604. The final holdout was not queried.
- Eight aggregate-only outputs were uploaded to GitHub Actions and private Neon Object Storage.

### Customer and product summaries

The model scored 2,498 historical customer profiles. Of these, 2,489 had positive forecast receipts and formed the promotion decision population; nine one-purchase-day households had zero forecast receipts under the frozen historical-rate receipt baseline and remained outside the offer population.

| Forecast-receipt segment | Households | Forecast retailer receipts | Share of forecast receipts |
|---|---:|---:|---:|
| High | 830 | 928,244.31 | 71.13% |
| Medium | 829 | 293,822.44 | 22.51% |
| Low | 830 | 82,974.18 | 6.36% |
| No positive repeat forecast | 9 | 0.00 | 0.00% |

Amounts are dataset monetary units, not a verified currency or profit. The segments are terciles of the model's forecast receipts; they are not independently discovered customer classes.

Top classified-merchandise categories by observed retailer receipts included Soft Drinks (275,556.09; 4.54% of classified-merchandise receipts), Beef (262,604.02; 4.33%) and Fluid Milk Products (161,234.22; 2.66%). The Phase 2E audit excluded 20,805 gasoline/fuel receipt transactions (532,827.23 units) and 16,416 miscellaneous-sale receipt transactions (44,515.84 units) from merchandise product/category ranking. These receipts remain part of customer receipt history where eligible; they are simply not mislabeled as ordinary product demand.

### Scenario policies

The positive-forecast population was 2,489 households, with a budget cap of 39,151.23 dataset monetary units and a contact cap of 497 households (20%). Under the conservative, base and optimistic assumption sets, MILP selected no offers because every available customer-offer combination had non-positive expected contribution.

| Scenario | Random 5% | Forecast-value 5% | RFM-priority 5% | MILP |
|---|---:|---:|---:|---:|
| Conservative | -2,444.49 | -6,246.15 | -5,512.68 | 0.00 |
| Base | -2,982.76 | -7,595.74 | -6,706.24 | 0.00 |
| Optimistic | -3,124.31 | -7,745.80 | -6,855.53 | 0.00 |

All figures are expected incremental contribution **under illustrative assumptions**, not observed profit or causal campaign effects. The no-action solution is the model's correct response to these inputs; it is not evidence that real promotions are always unprofitable.

### Break-even and sensitivity

The base-scenario uplift sensitivity grid found no offers at 0.5×, 1×, 1.5×, 2× or 3× the assumed response curve. At the first positive tested point, 4×, the MILP selected 497 five-percent offers and produced 1,324.74 units of scenario contribution at 14,067.46 units of assumed promotional spend (35.93% of the available budget).

Median break-even response multipliers for a 5% offer were 9.74× in the low forecast-value segment, 4.54× in the medium segment and 3.57× in the high segment, relative to the segment/depth uplift schedule in the base assumptions. At the current 1× assumptions, zero customer-offer pairs were positive. These are model-implied thresholds under the scenario formula, not estimated customer treatment effects.

The optimizer selected no customers in all three standard scenarios. Consequently, cross-scenario customer-set Jaccard stability is marked **not informative**, rather than incorrectly reporting empty-set overlap as perfect stability.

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

## Limitations and next gate

- The target is retailer receipts, not gross margin, contribution profit or CLV profit.
- The Phase 4B receipt model has material out-of-time error and aggregate underprediction.
- Single-purchase-day households receive zero prediction under the frozen historical-rate model and are excluded from offer allocation.
- Product and category ranks reflect receipts, not profit or causal product lift.
- Cross-product quantity comparisons are not approved.
- The offer-response and cost inputs are scenario assumptions. No campaign uplift is estimated from coupon redemption or the conflicted causal panel.
- Positive sensitivity results are not observed retailer outcomes.
- Before making a stronger profitability claim, replace scenario parameters with defensible external/retailer cost inputs and experimentally supported response evidence.
- A stakeholder dashboard may now be built as a research interface, but must prominently disclose the forecast error, receipt/profit boundary and scenario-only decision assumptions.

**Portfolio positioning:** Phase 8 demonstrates how forecasts, descriptive product intelligence, transparent unit economics, break-even analysis and constrained optimization can be connected into a retail decision-support research prototype.

## Category-level sales forecasting extension

Phase 8 now builds a daily receipt series for each classified-merchandise department/commodity category using only eligible positive `SALES_VALUE` records through the frozen development cutoff (`DAY <= 604`). It compares two simple forecast baselines:

- trailing mean of the most recent 28 observed DAY-index values;
- seasonal-naive repetition of the last seven observed DAY-index values.

The candidates are compared using three expanding-window validation folds contained entirely inside the 604-day development period. The method with the lowest pooled weighted absolute percentage error (WAPE) is selected, then used to forecast 107 sequential DAY-index units by department/commodity.

Output: `phase8_product_category_forecast.csv`. The summary records the fold dates, candidate errors and selected method. This is a category-level retailer-receipt forecast, not an individual UPC forecast, unit-demand forecast or product-profit forecast. The seven-index candidate is included only as a baseline and is selected only if validation supports it. This extension has no separate sealed holdout because the original final holdout is consumed; it must be described as development-validated rather than final-holdout validated.

## Interactive scenario optimization

The workflow creates a separate compressed optimization input file with exactly two columns: forecast receipts and forecast tier. It contains **no household identifier**, and is uploaded to restricted object storage separately from the public aggregate GitHub Actions artifact.

The Streamlit dashboard reads that private file with a read-only object-storage credential. A stakeholder can adjust response multiple, gross margin, incremental variable cost, baseline redemption, retailer discount funding, campaign cost, budget share and contact share, then rerun the same MILP objective and constraints.

The dashboard displays aggregate totals and offer-depth counts only. It does not display, download or export selected household rows or a campaign contact list. This is interactive scenario re-optimization over existing forecast profiles; it is not new-household live scoring and it does not estimate new causal uplift.

The private profile file contains individual forecast amounts even though IDs are removed. Keep it in restricted object storage, do not include it in public artifacts, and use a dedicated read-only credential for the dashboard.

## Better economics: assumption register and experiment design

The assumptions file now labels the source and evidence status of every important commercial input. The current uplift curves, margin, variable operating cost, redemption share, discount funding share and campaign cost remain **illustrative**. The dashboard lets a stakeholder change them for scenario analysis but does not silently replace them with inferred values.

A separate household-randomized experiment design is documented in [Promotion Experiment Design](PROMOTION_EXPERIMENT_DESIGN.md). The proposed pilot has a no-offer control and 5%, 10% and 15% offer arms, with randomization stratified by forecast tier and pre-period purchase-frequency band. The primary analysis is intention-to-treat, not coupon redeemer versus non-redeemer.

A sample-size helper requires the user to supply a measured pre-period outcome standard deviation and a business-selected minimum detectable effect (MDE). It does not invent either input or calculate sample size from the optimizer's assumed uplift. It is a normal-approximation two-arm comparison helper; a four-arm campaign needs multiplicity control and allowance for attrition.

No randomized experiment has been run. The response assumptions are still not causal estimates, and all positive scenario contribution remains simulated rather than observed profit.


## New category forecast run results (2026-12-09)

The completed category-forecast extension selected **trailing 28-index mean** after three expanding-window development folds. Its pooled WAPE was **36.31%**, compared with **45.47%** for the repeating seven-index seasonal-naive baseline. The method was selected from development-only data (DAY ≤ 604); the sealed final holdout was not reopened.

The resulting forecast covers 345 department/commodity categories and 107 sequential DAY-index units, with total forecast classified-merchandise receipts of **1,251,448.69 dataset units**. The largest forecast categories included Beef (50,134.89), Soft Drinks (46,838.18), Fluid Milk Products (33,937.99), Cheese (30,899.31) and Frozen Meat/Meat Dinners (28,900.97).

These are category-level retailer-receipt forecasts. They are not forecasts of SKU units, stockout-adjusted demand, margin or profit. The category extension has no separate sealed holdout, so report its 36.31% result as development validation rather than final out-of-time accuracy. Some low-volume categories have much higher individual-category WAPE than the pooled score; avoid presenting the pooled value as every category's accuracy.
