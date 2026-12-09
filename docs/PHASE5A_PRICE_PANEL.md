# Phase 5A — Price semantics audit and eligible product panel

## Purpose

Phase 5A audits the two documented per-unit price candidates already produced by Phase 2E and publishes conservative, reproducible panel contracts. It does not estimate price elasticity, campaign effects, uplift, or profit.

## Price semantics

The Complete Journey guide-derived candidates remain distinct:

- Loyalty-card candidate: `(SALES_VALUE - (RETAIL_DISC + COUPON_MATCH_DISC)) / QUANTITY`
- Non-loyalty-card candidate: `(SALES_VALUE - COUPON_MATCH_DISC) / QUANTITY`

Phase 5A does not infer loyalty status from household identity, select either formula, or treat either candidate as a verified transaction price. It reports candidate availability, disagreement, zero and negative values, and nonpositive/missing quantity. A formula-selection decision requires independent evidence that identifies which pricing regime applies to each transaction.

## Panel grains

- `household_product_store_day_panel.parquet`: household × product × store × sequential DAY.
- `product_store_day_panel.parquet`: product × store × sequential DAY.

Both panels are restricted to positive-quantity, classified-merchandise rows. Null household/product/store keys and nonnumeric DAY values are excluded from the panel, but the source Phase 2E Parquet remains unchanged. Quantity is only comparable within the same PRODUCT_ID; there is no cross-product unit aggregation. DAY is a sequential index, not a calendar date.

Price candidates are quantity-weighted within each panel cell and remain separate columns. Cells without usable candidate inputs remain visible with null candidate prices. The output labels price semantics as unresolved.

## Promotion and financial guardrails

No causal-data join is performed. Phase 2D identified conflicting product-store-week exposure assignments, and the transaction DAY to causal WEEK_NO mapping remains unapproved. Promotion-effect modelling stays blocked.

`SALES_VALUE` is retailer receipts, not verified customer-paid spend, margin, or contribution profit. The dataset does not provide a complete cost ledger.

## Outputs

- `phase5a_price_semantics_audit.json`
- `household_product_store_day_panel.parquet`
- `product_store_day_panel.parquet`

The workflow downloads the immutable Phase 2E Parquet from private Backblaze B2, runs tests, validates strict JSON and panel invariants, uploads derived outputs to the private Neon Object Storage prefix `profitmath/complete-journey/phase5a/`, verifies each object with `head_object`, and publishes a 90-day GitHub Actions artifact.

## Exit criteria

Phase 5A passes only when the source schema is present, tests pass, all summary metrics are finite, both price formulas remain unselected, loyalty status is not inferred, promotion exposure remains blocked, and every Neon upload is size-verified.

Elasticity and promotion-effect models are explicitly out of scope until these checks pass and a separate identification/validation design is approved.
