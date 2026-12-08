# Phase 2C — Semantic validation

## Purpose

Phase 2C follows the global integrity checks in Phase 2B. It is a read-only investigation that adds source context and classifies repeated keys before any modelling or automated cleaning is allowed.

## Inputs

- Immutable raw archive from `raw/complete-journey/phase1/` in private Backblaze B2.
- Phase 2B reports from `reports/complete-journey/phase2b/`.
- SHA256 verification is repeated before raw extraction.
- The Phase 2B report files are downloaded from B2; GitHub artifacts are review copies only.

## Workstreams

### 1. Causal panel duplicate semantics

The candidate key is `PRODUCT_ID, STORE_ID, WEEK_NO`. The script joins the Phase 2B repeated-key list back to the full causal panel and classifies each group as:

- `repeated_identical_exposure`: all rows for the key have the same `display, mailer` pair.
- `conflicting_exposure_assignments`: at least two different `display, mailer` pairs exist for the same key.

Both the group-level classification and every underlying repeated record are exported. Display and mailer are categorical placement codes, not ordinal numeric measures. No MAX/MIN/first-row resolution is applied.

### 2. Transaction anomaly context

The Phase 2B anomaly extract is joined to product taxonomy and basket-level aggregates. Outputs retain household, basket, day, store, product, discount and flag context. A top-500 product summary helps prioritize manual review. Quantity >= 10 remains a review threshold only; zero quantity and zero sales are not automatically invalid.

### 3. Coupon mapping

The available coupon table has only `COUPON_UPC, PRODUCT_ID, CAMPAIGN`. Repeated identical tuples are reported as observed-tuple redundancy. UPC-product pairs spanning campaigns are kept distinct because campaign is part of the observed tuple. The raw source is never changed.

### 4. Financial semantics

The original *The Complete Journey User Guide* (dunnhumby, 2014, transaction_data section, p. 4) defines `SALES_VALUE` as the amount received by the retailer, accounting for coupon-match and loyalty-card discounts; it is not the customer's out-of-pocket payment. It gives:

- Loyalty-card price per unit: `(SALES_VALUE - (RETAIL_DISC + COUPON_MATCH_DISC)) / QUANTITY`
- Non-loyalty-card price per unit: `(SALES_VALUE - COUPON_MATCH_DISC) / QUANTITY`

Source: [The Complete Journey User Guide, page 4](https://raw.githubusercontent.com/Lanbig/CSC465-visualization-project/master/Dataset/dunnhumby%20-%20The%20Complete%20Journey%20User%20Guide.pdf#page=4).

Do not automatically add `COUPON_DISC` to retailer receipts: the guide describes it as a manufacturer coupon amount, distinct from the coupon-match amount used in the retailer-price formulas. `SALES_VALUE` is an observed retailer receipt measure, not contribution profit. COGS and full operating costs are unavailable, so profit remains scenario-based.

## Outputs

- `phase2c_semantic_summary.json`
- `phase2c_decision_log.csv`
- `causal_duplicate_key_classification.csv`
- `causal_duplicate_records.csv`
- `transaction_anomalies_with_context.csv`
- `transaction_anomaly_product_context_top500.csv`

The workflow uploads only top-level CSV/JSON report files to B2 prefix `reports/complete-journey/phase2c/`. DuckDB spill files are excluded from both B2 and the GitHub artifact.

## Run

Use GitHub Actions → **Phase 2C — Semantic validation** → Run workflow. This workflow is manual-dispatch only. No results should be described as completed until the run succeeds and its reports have been inspected.

## Decision policy

- Preserve all source rows.
- Do not automatically delete or deduplicate transaction, coupon, or causal-panel rows.
- Do not collapse conflicting display/mailer assignments.
- Exclude zero-quantity rows only from formulas that require division by quantity; retain them in raw receipt-level diagnostics.
- Do not label sales receipts as customer spend or contribution profit.
- Modelling starts only after duplicate classes and data-quality decisions have been reviewed.
