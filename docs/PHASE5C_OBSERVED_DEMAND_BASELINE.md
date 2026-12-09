# Phase 5C — Observed-purchase demand baseline and price-support study

## Purpose

Phase 5C establishes restricted baselines for quantities observed on purchase days and describes within-product-store price-candidate support. It does not estimate unconditional calendar-day demand, price elasticity, promotion effects, zero-demand forecasts, CLV or contribution profit.

## Eligible population and grain

Input is the Phase 2E transaction analytics contract. Include only positive-quantity rows with Phase 2E classified-merchandise unit-demand eligibility. Aggregate to one PRODUCT_ID × STORE_ID × DAY row. Quantity is compared only within a product.

A row exists only when a positive-quantity purchase was observed. No missing day is filled with zero. The target is quantity on an observed purchase-day, not unconditional daily demand or stockout-adjusted demand.

## Baselines and rolling-origin validation

Compare last observed purchase-day quantity, trailing mean over the previous seven observed purchase-days, and trailing median over the previous seven observed purchase-days. Features use prior observations only.

Two rolling origins are placed at 70% and 77.5% of the distinct sequential DAY-index ranks. Each validation window spans 7.5% of global day ranks; the second ends at the 85% boundary. A series requires at least seven prior observed purchase-days before scoring. Compare models on the same scored rows using MAE, RMSE, WAPE and mean error.

The final chronological 15% remains sealed. Its transaction rows are not materialized or scored. DAY is a sequential index, not a calendar date.

## Price support

Both Phase 2E price candidates remain separate. Product-store support output reports observed purchase-day counts and candidate price variation. Variation is descriptive; it does not establish exogeneity or resolve loyalty-price semantics. No elasticity model is fitted.

## Explicitly blocked

- Price formula selection and price elasticity estimation.
- Zero-demand forecasting or treating missing transaction days as zero.
- Promotion causal modelling or joining the unresolved causal panel.
- Customer-paid spend, CLV, margin or contribution-profit claims.

## Outputs

- phase5c_observed_demand_summary.json — compact summary, validation metrics, support counts and gates.
- baseline_validation_metrics.csv — fold/model metrics.
- product_store_price_support.csv — product-store diagnostics; route to Backblaze B2 if larger than 1 MB.

## Reproducibility

The workflow downloads the Phase 2E contract from private Backblaze B2, runs tests and the full-data DuckDB study, routes compact outputs to Neon and larger outputs to Backblaze B2, and retains a GitHub Actions review artifact.
