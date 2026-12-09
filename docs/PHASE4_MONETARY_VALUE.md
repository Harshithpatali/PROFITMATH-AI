# Phase 4 — Monetary Customer Value and Expected Retailer Receipts

## Purpose
Estimate expected future retailer receipts with a monetary observation unit aligned to Phase 3. This phase does not estimate customer-paid spend, gross margin, contribution profit or lifetime profit.

## Monetary observation unit
One event is one household purchase-day. Sum positive eligible SALES_VALUE transaction lines across all baskets and products for that household on the same sequential DAY index. This exactly matches Phase 3's purchase-event definition and avoids counting lines or multiple baskets as separate purchase events.

## Chronological protocol
- First 70% of distinct DAY indices: development.
- Next 15%: validation.
- Final 15%: sealed holdout.
- Fit BG/NBD and monetary models on development only.
- Evaluate aggregate retailer receipts in the next chronological window.
- Final-holdout customer rows are not materialized, scored or used for model selection; distinct DAY values alone establish the split boundary.

## Gamma-Gamma assumptions
Gamma-Gamma is considered only for development repeat customers (frequency > 0) with positive average purchase-day receipts. The workflow measures Spearman association between repeat frequency and average purchase-day receipts and calculates a 1,000-resample customer-bootstrap interval. The predeclared screen requires |rho| < 0.10 and a 95% interval spanning zero. This screen is necessary but not sufficient: distributional fit, monetary heterogeneity and temporal stability still require further assessment. If the screen or numerical fit fails, Gamma-Gamma is not used.

## Zero-frequency customers
In the lifetimes convention, frequency is repeat events (purchase_days - 1). A frequency-zero customer has exactly one observed development purchase-day. Such customers remain in BG/NBD and the forecast cohort but are excluded from Gamma-Gamma fitting. If Gamma-Gamma is approved, their expected average purchase-day receipt uses the pooled development repeat-customer mean. Households with no positive purchase-day in development are not scoreable by this history-based model and are outside its estimand.

## Forecasts and baselines
Expected future retailer receipts are forecast purchase-days multiplied by expected receipts per purchase-day. Compare:
1. Historical customer purchase rate × that customer's historical mean purchase-day receipts.
2. Historical customer purchase rate × global development mean purchase-day receipts.
3. BG/NBD expected purchase-days × global development mean purchase-day receipts.
4. BG/NBD expected purchase-days × Gamma-Gamma conditional average receipts, only when Gamma-Gamma passes the screen and fit.

Report MAE, RMSE, mean error and predicted-versus-actual aggregate receipts. Validation is the only model-selection period.

## Financial interpretation and cost boundary
The dataset guide defines SALES_VALUE as retailer receipts, not verified customer-paid amount. It is not contribution profit. This phase has no COGS, fulfilment, payment, service, returns or campaign cost ledger, so it produces no contribution-profit estimate or scenario. A later profit phase must document cost sources or explicit assumptions, units, time basis, coverage and sensitivity ranges before estimating contribution profit.

## Outputs
- phase4_monetary_value_summary.json
- development_monetary_customer_summary.csv
- monetary_validation_predictions.csv

## Limitations and next validation
Only one chronological validation window is used. Rolling-origin evaluation, monetary distribution diagnostics, temporal stability, prediction calibration and uncertainty remain necessary before production-grade claims.
