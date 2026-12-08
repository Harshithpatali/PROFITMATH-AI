# Phase 2E — Analytical data contract

## Purpose
Phase 2E publishes a versioned, purpose-specific analytical contract. It creates derived views and eligibility flags; it does not alter, delete, or silently filter the immutable Phase 1 source.

Contract version: `1.0.0`.

## Inputs and reproducibility
- Phase 1 raw archive from private Backblaze B2, SHA-256 reverified before extraction.
- Phase 2D taxonomy and causal-conflict diagnostics from B2.
- Source CSV hashes are written into `phase2e_analytical_contract.json`.
- The workflow uploads outputs to `analytics/complete-journey/phase2e/` and publishes a 90-day GitHub review artifact.

## Purpose-specific rules

### Household receipts candidate
`household_receipts_candidate.parquet` aggregates positive `SALES_VALUE` by household, with positive receipt row/basket counts and first/last sequential DAY indices. This is **observed retailer receipts**, not customer-paid spend, CLV, margin or contribution profit. It is an input candidate for later customer-value modelling only.

### Unit demand
`transaction_analytics_contract.parquet` retains every transaction row and adds product taxonomy and flags. Unit-demand eligibility requires:
- positive numeric quantity;
- known product taxonomy;
- product class `classified_merchandise`.

Eligibility is only for within-`PRODUCT_ID` analysis. Quantity units are not harmonized across products; do not aggregate quantities across different products as if they were comparable. Explicit gasoline/fuel, miscellaneous-sales and unknown-taxonomy classes are blocked from unit-demand analysis pending semantic verification. Rows remain in the Parquet output.

### Price formula candidates
Both documented Complete Journey guide formulas are provided separately:
- Loyalty-card candidate: `(SALES_VALUE - (RETAIL_DISC + COUPON_MATCH_DISC)) / QUANTITY`
- Non-loyalty-card candidate: `(SALES_VALUE - COUPON_MATCH_DISC) / QUANTITY`

They are candidate calculations only. Phase 2E does not infer loyalty status or choose one formula for modelling. Formula outputs are null when quantity is not positive or required fields are missing. Do not interpret the candidates as contribution margin or profit.

### Zero quantity and zero sales
Rows are retained. Zero quantity blocks division-based per-unit calculations. Zero sales is not automatically invalid and remains visible in row-level analytics. Positive-receipt summaries count only positive `SALES_VALUE`.

### Promotions
All promotion-exposure modelling remains blocked. Conflicting product-store-week assignments remain quarantined, and the transaction `DAY` to causal-panel `WEEK_NO` mapping has not been approved. The Phase 2E workflow does not join causal exposure to transactions.

### Profit
The dataset lacks complete COGS and operating costs. Contribution profit remains scenario-based only; `SALES_VALUE` is not relabelled as profit.

## Outputs
- `phase2e_analytical_contract.json`
- `phase2e_decision_log.csv`
- `transaction_analytics_contract.parquet`
- `household_receipts_candidate.parquet`
- `product_eligibility_contract.csv`
- `product_class_counts.csv`
- `transaction_eligibility_counts.csv`
- `promotion_conflict_quarantine.csv`

## Explicit non-goals
- No CLV model fitting, price elasticity estimation, campaign-effect estimation, forecasting, or optimization.
- No row deletion or source correction.
- No arbitrary promotion conflict resolution.
- No assumed gasoline unit conversion.
- No cross-product unit aggregation.
