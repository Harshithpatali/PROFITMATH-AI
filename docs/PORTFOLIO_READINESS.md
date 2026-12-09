# Portfolio readiness and completion gates

This document distinguishes completed repository capabilities from research objectives. A phase is not complete merely because its data downloaded, its script ran, or its report was uploaded.

## Current readiness

| Capability | Evidence required for completion | Current state |
|---|---|---|
| Source integrity | Source identity, acquisition date, byte size, SHA-256, schema and license/use review | Implemented for current acquisition workflows; maintain manifests |
| Analytical contract | Documented row eligibility, key/grain checks and leakage-safe time boundaries | Implemented |
| Customer behaviour | Multiple chronological backtests, baseline comparison, stability and uncertainty | Four rolling-origin folds plus a one-time final 15% assessment completed; BG/NBD modestly outperformed historical rate on purchase-day MAE |
| Monetary forecasting | Assumption diagnostics, temporal stability, baseline comparison and uncertainty | Four rolling-origin folds plus one-time holdout completed; customer-specific historical-rate receipt baseline beat global-mean alternatives, but holdout MAE increased and total receipts were underpredicted by 7.68% |
| Product intelligence | Product/category definitions, quantity eligibility and customer affinity | Phase 8 aggregates classified-merchandise receipts, uses Phase 2E eligibility for within-product quantity, and keeps customer-level affinity private |
| Profit decision analysis | Scenario economics, decision constraints, benchmarks, sensitivity and uncertainty | Phase 8 compares five policies under budget/contact caps; optimizer selects no action under all three current scenarios; positive sensitivity appears only at a 4× uplift stress point |
| Observational price response | Defensible variation, availability/promotion controls and identification strategy | Current Complete Journey price panel does not identify causal elasticity |
| Dominick's replication | Verified randomization unit, treatment roster/reconstruction, experiment calendar, balance and correct inference | Not approved; Phase 6A–6D source and descriptive timing diagnostics complete, but assignment and exact experiment dates remain unverified |
| Stakeholder delivery | Clear dashboard, reproducible report, data dictionary and limitations | Streamlit aggregate research dashboard implemented in `app.py`; not deployed and not a live profit cockpit |

## Phase 4B — final holdout conclusion

The one-time final holdout workflow [48296003418](https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48296003418) succeeded. Source hash, row count and temporal boundary were verified; six evaluator tests passed; the private holdout-consumption marker was written before scoring; and only aggregate output files were published.

- Source: 2,595,732 transaction rows, 711 distinct DAY values.
- Development/holdout: DAY 1–604 for development; DAY 605–711 for the final 107-index holdout.
- Scoreable cohort: 2,498 known households; two new households were counted but not scored.
- BG/NBD (penalizer 0.01) purchase-day MAE: 5.7337 versus 5.8829 historical-rate MAE. Paired household-bootstrap 95% interval for selected-minus-baseline MAE: [-0.2212, -0.0867].
- Historical-rate × customer-mean receipt MAE: 234.3873 versus 338.2489 historical-rate × global-mean and 331.1940 BG/NBD × global-mean.
- Selected receipt model underpredicted aggregate retailer receipts by 7.68%; holdout MAE 234.39 was materially worse than its four-fold mean MAE 150.25.

The holdout is consumed and must never be rerun or used to tune models. Full metrics and limitations are in [Phase 4B final holdout evaluation](PHASE4B_FINAL_HOLDOUT_EVALUATION.md).

## Phase 8 — completed customer, product and scenario decision analysis

The [Phase 8 workflow](https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48297719302) passed source verification, eight unit tests, development-window analysis, aggregate-output validation and private Neon Object Storage uploads.

- 2,498 customer profiles scored; 2,489 had positive forecast retailer receipts and formed the promotion decision population.
- The high forecast-receipt tercile accounted for 71.13% of forecast receipts. This is model segmentation by predicted receipts, not profit segmentation.
- Product/category analysis used classified merchandise only. The Phase 2E non-merchandise classes (gasoline/fuel and miscellaneous sales) were excluded from product rankings and separately disclosed.
- Five policies were compared under a 3% forecast-receipt budget cap and 20% contact cap: no action, random 5%, forecast-value 5%, RFM-priority 5%, and scenario MILP.
- Under conservative, base and optimistic assumptions, the MILP selected no offers. All three fixed-offer heuristics had negative expected scenario contribution.
- Base uplift sensitivity first produced a positive MILP allocation at 4× the assumed response curve: 497 five-percent offers, 1,324.74 units of scenario contribution and 14,067.46 units of assumed promotional spend.
- The scenario thresholds are not causal response estimates or observed company profit. They show what the current economic assumptions require before allocating budget.

Full details: [Phase 8 report](PHASE8_CUSTOMER_PRODUCT_PROFIT_DECISIONS.md). The artifact contains eight aggregate-only files; household IDs, customer-level forecasts and allocations were not exported.

## Remaining work

### 1. Improve business-economics evidence

Phase 8 is an executable decision-science simulator, but its response and cost inputs remain illustrative. Replace gross-margin, fulfilment/payment/service/returns, discount-funding, redemption, campaign-cost and response assumptions with defensible retailer or published evidence when available. Until then, keep all contribution outputs labelled as scenario results.

Possible next research improvements:
- quantify the receipt forecast error and recalibrate on a separate future dataset, not the consumed holdout;
- investigate why household-level receipts underpredict and segment error remains substantial;
- validate customer response through a properly randomized design if suitable assignment records are obtained;
- document finance assumptions and perform a broader scenario/regret audit;
- assess strategy performance on a future, separately governed time period.

### 2. Gate the Dominick's experiment replication

Phase 6E documents the public Study 1 design: randomization at the store–category-pair level across the 86-store field experiment, Control/Hi-Lo/EDLP conditions, a 26-week pre-test baseline and tests lasting at least 16 weeks. Abrams et al. report 378 Cereals-RTE store-week observations and 352 correctly recovered labels (93%), but this is aggregate validation, not the original assignment roster. The exact cereal-RTE start/end weeks and full assignment panel remain unverified.

Do not infer assignment from outcome patterns and then claim randomization. Archive authoritative documentation before causal treatment-effect estimation.

### 3. Stakeholder presentation layer

A Streamlit research dashboard is implemented in `app.py`, with a committed aggregate snapshot and the ability to refresh from a Phase 8 aggregate artifact ZIP. It presents the frozen holdout evaluation, forecast-receipt segments, classified-merchandise rankings, policy comparisons and scenario sensitivity. The app is not deployed and does not connect to live customer data or campaign execution.

Dashboard checks compile and run the app through Streamlit's AppTest harness; [run 48299151250 passed](https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48299151250). See [Phase 8 dashboard documentation](PHASE8_DASHBOARD.md). The app is implemented but not deployed. Do not brand it as a validated profit cockpit.

## Portfolio claims that are currently safe

- Built reproducible retail data acquisition, integrity and analytical-contract workflows.
- Evaluated BG/NBD against historical purchase-rate baselines over four rolling-origin folds and one final chronological holdout; BG/NBD modestly improved purchase-day MAE on the holdout.
- Evaluated a customer-specific historical receipt forecast against global-mean alternatives; the selected baseline was materially better on the final holdout, while still underpredicting aggregate receipts by 7.68%.
- Connected frozen customer forecasts to classified-merchandise product/category analytics, RFM-style ranking and a constrained scenario optimizer.
- Built a Streamlit research dashboard showing aggregate holdout evidence, customer forecast tiers, product intelligence and scenario policy decisions.
- Compared five targeting policies under common budget and contact constraints and identified model-implied break-even uplift requirements through sensitivity analysis.
- Built observational price-support and endogeneity diagnostics and withheld causal elasticity claims where identification was not established.
- Audited Dominick's sources and public study evidence; original assignment records and exact cereal experiment dates remain unverified.

## Claims to avoid

- "Production-ready CLV" or "customer lifetime profit".
- "Causal price elasticity" from the current Complete Journey observational panel.
- "Randomized treatment effect" from inferred or unverified Dominick's labels.
- "Actual ROI" or "profit uplift" based only on assumed costs or observational associations.
- "Validated profit optimization" until financial inputs and response effects have defensible empirical support.

## Current product direction

**PROFITMATH AI is a retail customer intelligence and scenario-based decision-science research platform.** It now has a completed one-time out-of-time forecasting assessment and an executable customer/product/decision layer. A local Streamlit research dashboard is implemented and CI-tested; validated causal profit optimization remains a separate, evidence-dependent research goal.