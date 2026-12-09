# PROFITMATH AI

**Retail sales forecasting, customer insights and promotion decision support.**

PROFITMATH AI is a research-led data science project built around a practical question: **how can a retailer understand future customer behaviour, identify valuable products and allocate limited marketing resources toward higher expected contribution?**

The repository combines household purchase modelling, retailer-receipt forecasting, data-quality engineering, observational price diagnostics and a separate experimental-pricing research track using Dominick's scanner data. It distinguishes prediction, association, causal effects and scenario economics.

## What is implemented

| Workstream | Current evidence | Status |
|---|---|---|
| Complete Journey acquisition and integrity | Source archive, checksums, schema and data-quality audits | Implemented |
| Analytical data contract | Purpose-specific eligibility flags and Parquet views | Implemented |
| Customer behaviour | BG/NBD and historical-rate purchase-day forecasts | Four rolling-origin folds and one final holdout complete; BG/NBD modestly improved holdout MAE |
| Customer monetary forecasting | Historical purchase-rate × customer mean daily receipts | Four rolling folds and one-time holdout complete; selected baseline beat global-mean alternatives but underpredicted holdout aggregate receipts by 7.68% |
| Product intelligence and forecasting | Classified-merchandise historical receipt mix plus category-level 107-index sales forecasts selected from two baselines using three development-only folds | Historical ranking and development-validated category forecast implemented; not an SKU/unit-demand forecast |
| Scenario contribution decisions | Customer-level scenario economics and constrained MILP, benchmarked against no-action, random, forecast-value and RFM policies | Batch MILP completed; standard scenarios select no offers; interactive aggregate-only scenario re-optimization added |
| Observational price research | Transaction-level price candidates, support and endogeneity diagnostics | Feasibility only; no causal elasticity |
| Dominick's experimental pricing | Official source audit, mixture feasibility, price-history change windows and public Study 1 evidence audit | Descriptive evidence complete; original store–category roster and exact cereal experiment weeks remain unverified |
| Stakeholder dashboard | Streamlit Cloud dashboard with forecast calibration diagnostics, category forecast, private-profile interactive MILP and experiment sample-size planning | Deployed by project owner; reads published results and supports scenario re-optimization, not new-customer live scoring or campaign execution |

## Phase 4B final holdout

The frozen purchase-day and retailer-receipt models were assessed once on the final 15% of ordered DAY indices (DAY 605–711). The workflow verified the source hash and split, passed its six tests and used a private write-once marker to prevent another evaluation.

| Target | Frozen model | Holdout MAE | Holdout RMSE | WAPE |
|---|---|---:|---:|---:|
| Purchase days | BG/NBD, penalizer 0.01 | 5.7337 | 8.5778 | 38.88% |
| Retailer receipts | Historical rate × customer mean | 234.3873 | 358.7355 | 41.42% |

The customer-specific receipt baseline materially outperformed the global-mean alternatives, but aggregate receipts were underpredicted by 7.68%, and receipt MAE increased from 150.25 across rolling folds to 234.39 on holdout. This is reported as a limitation, not hidden. The receipt target is eligible \`SALES_VALUE\`, not contribution profit.

Full details: [Phase 4B final holdout report](docs/PHASE4B_FINAL_HOLDOUT_EVALUATION.md) · [Successful one-time workflow](https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48296003418).

## Phase 8 — customer, product and scenario contribution decisions

Phase 8 connects the frozen forecasts to a customer-level decision engine and classified-merchandise intelligence.

- **2,498** household profiles scored; **2,489** positive-forecast households formed the offer decision population.
- Customer forecast terciles show the high tercile accounts for 71.13% of forecast retailer receipts (not profit).
- Product/category rankings exclude gasoline/fuel and miscellaneous-sale classes; quantities are reported only within SKU where Phase 2E allows it. A new category-level forecast compares a trailing-28-index mean with a repeating seven-index baseline across three validation folds contained inside DAY ≤ 604.
- Five policies are compared under a shared 3% forecast-receipt budget and 20% contact cap: no action, random 5%, forecast-value 5%, RFM 5% and a MILP choosing offer depth.
- Conservative, base and optimistic MILP scenarios choose no offers under the current illustrative assumptions. The base-case sensitivity first produces a positive allocation at 4× the assumed response curve: 497 five-percent offers and 1,324.74 units of scenario contribution at 14,067.46 units of assumed spend.
- The 4× result is a stress-test threshold, not an estimated causal response or observed company profit.
- The dashboard can rerun the MILP with stakeholder-edited scenario assumptions using a separate restricted file containing forecast amounts, segments and RFM scores but no household identifiers; only aggregate results are shown.
- Forecast calibration bins and rolling-validation residual distributions are published as aggregate diagnostics. Residual percentiles are not represented as predictive-interval guarantees.
- A household-randomized promotion experiment design and sample-size calculator are documented. No experiment has yet been run.

The Phase 4B receipt model's 7.68% aggregate underprediction and substantial household-level error carry into the decision layer. All financial and response inputs remain explicitly illustrative. Full results: [Phase 8 report](docs/PHASE8_CUSTOMER_PRODUCT_PROFIT_DECISIONS.md) · [successful Phase 8 workflow](https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48297719302) · [aggregate artifact](https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48297719302/artifacts/16280688622).

## Research dashboard

A Streamlit stakeholder-facing research dashboard is implemented in `app.py` and is ready for direct deployment through Streamlit Community Cloud. It reads the eight published Phase 8 aggregate files from Neon Object Storage using a dedicated read-only credential; a committed aggregate snapshot is the fallback. No FastAPI service is required. Configure the four `AWS_*` Neon Storage values in Streamlit Cloud Secrets as described in [dashboard deployment documentation](docs/PHASE8_DASHBOARD.md). Run locally with:

```bash
pip install -r requirements.txt
streamlit run app.py
```

The dashboard is organised around plain-English stakeholder questions and now includes Forecast, Customer groups, Products and Optimization views. It compares model predictions with later historical outcomes, displays group-level calibration and historical error uncertainty, adds category sales forecasts, and lets stakeholders rerun the MILP with their own economic assumptions. Individual customer rows and optimization assignments are never displayed or downloaded. It does not execute campaigns or estimate causal promotion uplift. See [dashboard documentation](docs/PHASE8_DASHBOARD.md), [promotion experiment design](docs/PROMOTION_EXPERIMENT_DESIGN.md) and [dashboard CI](.github/workflows/phase8-dashboard-check.yml).

## Research tracks

### Track A — dunnhumby: The Complete Journey

Primary source: [dunnhumby — The Complete Journey](https://www.dunnhumby.com/source-files/).

This track supports household purchase behaviour, repeat-purchase modelling, retailer-receipt forecasting, descriptive retail analysis and carefully labelled scenario work. It does **not** provide a complete COGS, fulfilment, payment, service or returns ledger, and its campaign/coupon records do not establish randomized household treatment assignment.

### Track B — Dominick's Finer Foods scanner data

Source: [University of Chicago Booth Kilts Center](https://www.chicagobooth.edu/research/kilts/research-data).

This separate track investigates published randomized pricing experiments. Source acquisition and price-support audits are not themselves experimental replication. Treatment assignment, randomization unit, experiment dates and implementation must be independently verified before treatment effects are estimated or described as causal.

Do not merge the two datasets merely to create a larger table: they have different units, periods, designs and research questions.

## Methodological guardrails

- \`SALES_VALUE\` is retailer receipts, not verified customer-paid spend, gross margin or contribution profit.
- No complete operating-cost ledger is available. Future contribution outputs must label cost inputs as explicit scenarios and show sensitivity.
- Coupon redemption is post-assignment behaviour, not randomized treatment.
- Observational price/quantity associations are not causal elasticity estimates.
- Quantity-weighted prices built from the same transactions as quantity are potentially simultaneous and mechanically coupled.
- Missing transaction rows are not automatically zero demand or proof of product unavailability.
- Sequential day/week indices are not calendar dates unless an authoritative mapping is documented.
- The Phase 4B final holdout has been consumed; never rerun it or use it for further tuning.
- Report baselines, uncertainty, overlap, subgroup stability and sensitivity; do not promise arbitrary accuracy thresholds.

## Reproducibility and storage

GitHub Actions orchestrate acquisition, audit, tests and report generation. Raw source data and derived artifacts are stored in private Backblaze B2 and Neon Object Storage buckets; raw datasets are not committed to this repository. Reproduction of storage-backed workflows requires the repository secrets documented in the relevant workflow and phase documentation.

Never place secret values in code, issues, logs or artifacts. Review each source's terms before redistribution. Public outputs should contain only permitted aggregate diagnostics and derived research results.

## Start here

- [Research specification](docs/RESEARCH_SPEC.md)
- [EDA protocol](docs/EDA_PLAN.md)
- [Phase 4 — monetary customer value](docs/PHASE4_MONETARY_VALUE.md)
- [Phase 4B — rolling-origin validation](docs/PHASE4B_ROLLING_ORIGIN_VALIDATION.md)
- [Phase 4B — final holdout evaluation](docs/PHASE4B_FINAL_HOLDOUT_EVALUATION.md)
- [Phase 5D — price-response feasibility](docs/PHASE5D_PRICE_RESPONSE_FEASIBILITY.md)
- [Phase 5E — transaction-level price identification](docs/PHASE5E_TRANSACTION_PRICE_IDENTIFICATION.md)
- [Phase 6A — Dominick's experiment feasibility](docs/PHASE6A_DOMINICKS_EXPERIMENTAL_FEASIBILITY.md)
- [Phase 6B — Dominick's source audit](docs/PHASE6B_DOMINICKS_SOURCE_AUDIT.md)
- [Phase 6C — mixture feasibility](docs/PHASE6C_DOMINICKS_MIXTURE_FEASIBILITY.md)
- [Phase 6D — price-history change windows](docs/PHASE6D_DOMINICKS_PRICE_HISTORY.md)
- [Phase 6E — public Study 1 evidence audit](docs/PHASE6E_DOMINICKS_STUDY1_EVIDENCE.md)
- [Phase 7 — scenario-based profit allocation](docs/PHASE7_SCENARIO_PROFIT_OPTIMIZER.md)
- [Phase 8 — customer, product and profit decisions](docs/PHASE8_CUSTOMER_PRODUCT_PROFIT_DECISIONS.md)
- [Phase 8 — Streamlit research dashboard](docs/PHASE8_DASHBOARD.md)
- [Promotion experiment design and sample-size planning](docs/PROMOTION_EXPERIMENT_DESIGN.md)
- [Portfolio readiness and completion gates](docs/PORTFOLIO_READINESS.md)