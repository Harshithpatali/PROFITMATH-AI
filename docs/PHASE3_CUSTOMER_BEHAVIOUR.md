# Phase 3 — Customer Behaviour and BG/NBD Baseline

## Scope
Phase 3 covers descriptive household purchasing behaviour, 28-day index-based cohorts, repeat-purchase patterns and a BG/NBD baseline. It does not estimate monetary CLV, lifetime profit, price elasticity or promotion effects.

## Input
Reads the Phase 2E derived transaction Parquet from private Backblaze B2. The Phase 2E contract defines positive SALES_VALUE retailer receipt eligibility. Input SHA-256 is recorded in the summary. Phase 3 result files are written to the private Neon Object Storage bucket `profitmath-ai-backup` under `profitmath/complete-journey/phase3/`, with object sizes verified after upload.

## Purchase event
One event is one household with positive eligible SALES_VALUE on a given DAY. Multiple baskets and item lines on the same day count once. Basket counts and receipt-line counts are retained as descriptive measures.

## Chronological protocol
- Development: first 70% of distinct DAY indices.
- Validation: next 15%.
- Final holdout: final 15%.
- BG/NBD features and fitting use development events only.
- Validation outcomes are used for evaluation and model selection.
- Final-holdout customer rows are not materialized, scored, queried for metrics or used for model selection. Ordered DAY values alone establish split boundaries.
- Proportions are approximate because cutoffs use whole observed DAY values.

## BG/NBD
Fit on repeat purchase-day frequency, recency and customer age (T) from development. Score expected repeat purchase days over validation. In lifetimes 0.11.3, the valid boundary case frequency=0 can produce NaN because its implementation takes the logarithm of a signed hypergeometric term. For these one-purchase development customers, scoring evaluates BG/NBD equation (10) directly with the signed hypergeometric value (without the unsafe log transform). The 16 boundary customers are retained, not dropped. All predictions and metric inputs are required to be finite; the workflow fails otherwise. Compare MAE/RMSE/bias against historical-rate and zero baselines. A customer-level bootstrap interval reports the MAE difference versus historical rate. Prefer BG/NBD only when validation MAE is lower.

## Interpretation
BG/NBD models repeat-purchase activity, not monetary CLV or profit. SALES_VALUE is retailer receipts, not verified customer-paid spend. No full COGS or operating costs are available. One temporal validation window is an initial check; rolling-origin validation, calibration diagnostics and parameter sensitivity remain necessary. The final holdout remains sealed.

## Outputs
- phase3_customer_behaviour_summary.json
- development_customer_summary.csv
- cohort_28day_development.csv
- bg_nbd_validation_predictions.csv
