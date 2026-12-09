# Portfolio readiness and completion gates

This document distinguishes completed repository capabilities from research objectives. A phase is not complete merely because its data downloaded, its script ran, or its report was uploaded.

## Current readiness

| Capability | Evidence required for completion | Current state |
|---|---|---|
| Source integrity | Source identity, acquisition date, byte size, SHA-256, schema and license/use review | Implemented for current acquisition workflows; maintain manifests |
| Analytical contract | Documented row eligibility, key/grain checks and leakage-safe time boundaries | Implemented |
| Customer behaviour | Multiple chronological backtests, baseline comparison, stability and uncertainty | Four rolling-origin folds plus a one-time final 15% assessment completed; BG/NBD modestly outperformed historical rate on purchase-day MAE |
| Monetary forecasting | Assumption diagnostics, temporal stability, baseline comparison and uncertainty | Four rolling-origin folds plus one-time holdout completed; customer-specific historical-rate receipt baseline beat global-mean alternatives, but holdout MAE increased and total receipts were underpredicted by 7.68% |
| Observational price response | Defensible variation, availability/promotion controls and identification strategy | Current Complete Journey price panel does not identify causal elasticity |
| Dominick's replication | Verified randomization unit, treatment roster/reconstruction, experiment calendar, balance and correct inference | Not approved; Phase 6A–6D source and descriptive timing diagnostics complete, but assignment and exact experiment dates remain unverified |
| Profit optimization | Valid incremental response or explicitly scenario-based response, costs, constraints, uncertainty and benchmark policies | Phase 7 scenario-based MILP built with no-action, uniform and high-value benchmarks; current economics remain illustrative, not causal ROI or actual profit |
| Stakeholder delivery | Clear dashboard, reproducible report, data dictionary and limitations | Deferred until Phase 8 customer-economics and policy-robustness outputs are complete |

## Phase 4B — final holdout conclusion

The one-time final holdout workflow [48296003418](https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48296003418) succeeded. Source hash, row count and temporal boundary were verified; six evaluator tests passed; the private holdout-consumption marker was written before scoring; and only aggregate output files were published.

- Source: 2,595,732 transaction rows, 711 distinct DAY values.
- Development/holdout: DAY 1–604 for development; DAY 605–711 for the final 107-index holdout.
- Scoreable cohort: 2,498 known households; two new households were counted but not scored.
- BG/NBD (penalizer 0.01) purchase-day MAE: 5.7337 versus 5.8829 historical-rate MAE. Paired household-bootstrap 95% interval for selected-minus-baseline MAE: [-0.2212, -0.0867].
- Historical-rate × customer-mean receipt MAE: 234.3873 versus 338.2489 historical-rate × global-mean and 331.1940 BG/NBD × global-mean.
- Selected receipt model underpredicted aggregate retailer receipts by 7.68%; holdout MAE 234.39 was materially worse than its four-fold mean MAE 150.25.

The holdout is consumed and must never be rerun or used to tune models. Full metrics and limitations are in [Phase 4B final holdout evaluation](PHASE4B_FINAL_HOLDOUT_EVALUATION.md).

## Required work

### 1. Customer and product intelligence (Phase 8)

Use the frozen Phase 4B purchase-day and receipt forecasts as a baseline for a coherent decision-science layer. Produce customer-level features in memory, aggregate customer value segments and product/category intelligence, and feed transparent scenario contribution estimates into constrained policies. Any customer-level outputs remain private; the public repository should contain aggregate findings only.

The forecast target is receipts, not profit. Apply explicitly stated gross-margin and cost scenarios to form a forecast-horizon contribution proxy. Response effects must remain scenario assumptions unless supported by valid experimental evidence.

### 2. Strengthen business decision evaluation

Compare:
- no action;
- random uniform offers;
- a historical-value/RFM heuristic;
- constrained scenario optimization.

Respect common budget, eligibility and contact caps. Report expected scenario contribution, spend, budget utilization, decision stability, sensitivity and policy regret. Make clear when policy-regret results are simulated under assumptions rather than empirical.

### 3. Gate the Dominick's experiment replication

Phase 6E documents the public Study 1 design: randomization at the store–category-pair level across the 86-store field experiment, Control/Hi-Lo/EDLP conditions, a 26-week pre-test baseline and tests lasting at least 16 weeks. Abrams et al. report 378 Cereals-RTE store-week observations and 352 correctly recovered labels (93%), but this is aggregate validation, not the original assignment roster. The exact cereal-RTE start/end weeks and full assignment panel remain unverified.

Do not infer assignment from outcome patterns and then claim randomization. Archive authoritative documentation before causal treatment-effect estimation.

### 4. Calibrate scenario economics

The Phase 7/8 simulator uses illustrative inputs. Replace gross-margin, fulfilment/payment/service/returns, discount-funding, redemption, campaign-cost and response assumptions with documented retailer evidence when available. Without that evidence, publish a transparent scenario simulator, not actual profit or causal ROI.

### 5. Release a stakeholder interface only after validation

The interface should show source provenance, model version, time horizon, baseline comparisons, uncertainty, scenario assumptions, decision constraints and limitations. Provide aggregate downloads; do not expose private raw data or secrets.

## Portfolio claims that are currently safe

- Built reproducible retail data acquisition, integrity and analytical-contract workflows.
- Evaluated BG/NBD against historical purchase-rate baselines over four rolling-origin folds and one final chronological holdout; BG/NBD modestly improved purchase-day MAE on the holdout.
- Evaluated a customer-specific historical receipt forecast against global-mean alternatives; the selected baseline was materially better on the final holdout, while still underpredicting aggregate receipts by 7.68%.
- Built a scenario-based constrained allocation engine with no-action and heuristic benchmarks; assumptions are explicitly labelled and not presented as causal effects.
- Built observational price-support and endogeneity diagnostics and withheld causal elasticity claims where identification was not established.
- Audited Dominick's sources and public study evidence; original assignment records and exact cereal experiment dates remain unverified.

## Claims to avoid

- "Production-ready CLV" or "customer lifetime profit".
- "Causal price elasticity" from the current Complete Journey observational panel.
- "Randomized treatment effect" from inferred or unverified Dominick's labels.
- "Actual ROI" or "profit uplift" based only on assumed costs or observational associations.
- "Validated profit optimization" until financial inputs and response effects have defensible empirical support.

## Current product direction

**PROFITMATH AI is a retail customer intelligence and scenario-based decision-science research platform.** Its forecast models have passed rolling and one-time out-of-time evaluation, and its constrained optimizer is executable. The next analytical milestone is Phase 8: connect customer forecasts, product intelligence, scenario contribution economics and policy comparison. The stakeholder dashboard remains deliberately deferred.