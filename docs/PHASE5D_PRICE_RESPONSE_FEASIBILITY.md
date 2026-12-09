# Phase 5D — Price-response feasibility and identification diagnostics

## Purpose

Determine whether the approved Complete Journey product-store purchase-day panel contains enough interpretable, plausibly exogenous price variation to support a price-response model. This phase is a feasibility study. It does not estimate or report an elasticity.

## Input, population and chronology

The workflow exports the existing Neon PostgreSQL table `profitmath.product_store_day_panel`. The panel contains positive-quantity classified-merchandise purchase days at PRODUCT_ID × STORE_ID × sequential DAY grain. The script derives the 85% chronological boundary from distinct DAY indices and materializes rows only through that boundary. The final 15% customer/product/store-day rows are not materialized or scored.

DAY is a sequential index, not a calendar date. No absent day is converted into a zero-demand observation.

## Price support diagnostics

The two guide-derived price candidates remain separate. The report quantifies:

- product-store pair support, observed purchase-day counts and distinct price levels;
- candidate disagreement and rows on which both candidates coincide;
- raw log-price/log-quantity association;
- within-product-store demeaned association;
- product-store and day two-way demeaned association;
- pair-level variation and pair-level association distributions;
- a next-observed-price/current-quantity placebo-style diagnostic.

These are descriptive diagnostics, not causal estimates. The next-observed-price diagnostic is not a valid instrument or a formal exogeneity test.

## Endogeneity and identification findings

The daily candidate prices in this source are quantity-weighted averages across the same transactions used to aggregate quantity. Price and quantity are therefore contemporaneous and jointly constructed; this creates simultaneity and potential mechanical coupling. Household counts are also contemporaneous, not pre-treatment controls.

Product-store fixed effects can remove time-invariant pair heterogeneity. Day fixed effects can absorb common day shocks. Neither solves product-store-specific time-varying demand shocks, simultaneous price setting, endogenous purchase-day selection, stockouts, or unobserved assortment.

The available approved panel has no identified excluded instrument, randomized price assignment, verified cost/supply shock, competitor price, inventory/availability or stockout field. Promotion controls remain unavailable because the causal panel join is blocked. No instrument is invented and no regression coefficient is labelled elasticity.

## Decision

**No defensible causal price-response model is identified from the current approved panel.** Continue with descriptive price-support research only. A future model would require a source with transaction/household-level realized prices and credible price assignment variation, plus assortment/availability and promotion controls or a defensible quasi-experimental instrument/design.

## Explicit gates

- `price_elasticity_estimation_approved=false`
- `zero_demand_forecasting_approved=false`
- `promotion_join_approved=false`
- No price formula selected.
- No household loyalty status inferred.
- No contribution profit estimated.

## Outputs

- `phase5d_price_response_feasibility.json` — machine-readable support, association and identification report.
- `phase5d_pair_price_support.csv` — product-store support table.

Compact JSON is uploaded to private Neon Object Storage under `profitmath/complete-journey/phase5d/`. The pair-level CSV is routed to Backblaze B2. Both are size-verified; a GitHub Actions artifact is retained.

## Reproducibility

Run the Phase 5D GitHub Actions workflow on `main`. The workflow exports the approved Neon table, runs unit tests and the full DuckDB diagnostics, validates the sealed holdout and closed gates, then uploads and verifies outputs.
