# Research specification

## Primary estimand

The decision target is expected incremental contribution profit over a defined future horizon, not raw sales or coupon redemption.

For household/customer i and action a:

`Incremental contribution_i(a) = E[Revenue_i(a) - variable_cost_i(a) - campaign_cost_i(a)] - E[Revenue_i(0) - variable_cost_i(0)]`

The public dataset does not provide all costs or randomized assignment. Report observed sales, estimated behaviour under explicit assumptions, and scenario-based contribution profit as three distinct quantities.

## Workstreams

### A. Customer value
- Recency, frequency, monetary and interpurchase-time diagnostics.
- BG/NBD or Pareto/NBD against repeat-rate baselines where assumptions fit.
- Gamma-Gamma only after checking monetary-value assumptions and frequency/monetary independence.
- Survival analysis with censoring handled explicitly.
- Rolling-origin evaluation, calibration and uncertainty.

### B. Demand and price response
- Product-store-week panel at a defensible grain.
- Document unit price and promotion variables.
- Product and time fixed-effects models; cluster uncertainty appropriately.
- Diagnose price endogeneity, selection into promotion, sparse histories and quantity anomalies.
- Estimate cross-price effects only for economically related product pairs with adequate support.

### C. Promotion/campaign response
- Separate campaign assignment, coupon availability, redemption, in-store display and mailer exposure.
- Construct only pre-treatment covariates.
- Assess overlap, balance, selection and unmeasured confounding.
- Propensity weighting and doubly robust estimators are observational methods, not automatic causal proof.
- TypeA coupon targeting is selected using prior purchase behaviour; household-level coupon allocation is not fully observable.
- If identification is weak, label results associational and do not call them causal uplift.

### D. Profit optimization
- Estimate response curves only where data support is adequate.
- Keep scenario inputs (COGS, fulfilment, payment, service and campaign cost) separate from observed dataset fields.
- Optimize actions under budget, discount, eligibility and margin constraints.
- Compare with no-action, uniform-discount and simple heuristic baselines.
- Use bootstrap or Monte Carlo scenarios to quantify uncertainty and decision regret.

## Validation protocol

- Split by time, not random transaction rows.
- Maintain training, validation and a final untouched chronological holdout.
- Tune on training/validation only.
- Freeze features, model, cost assumptions and decision rule before final holdout.
- Report calibration, uncertainty, stability, subgroup performance and baseline comparisons.

## Known limitations

- The household sample is not necessarily representative of all retail customers.
- Demographics are available for only a subset of households.
- Time is represented by sequential indices, not calendar dates.
- There is no complete cost ledger.
- Campaign assignment and coupon receipt are not randomized.
- Coupon redemption is selected post-assignment behaviour.
- The dataset represents a historical single-retailer context.
