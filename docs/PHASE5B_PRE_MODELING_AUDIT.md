# Phase 5B — Price response pre-modelling audit

## Scope

This phase tests whether the Phase 2E transaction contract supports price-response and demand modelling. It does not infer loyalty status, label unobserved days as verified zero demand, join unresolved promotion exposure, or fit elasticity models.

## 5B.1 — Price semantics

The audit inspects the transaction schema for loyalty, card-status, membership-status and pricing-status fields. A field name alone does not establish semantics. The two guide-derived price candidates remain separate; neither is selected from household identity or regression fit.

## 5B.2 — Price variation and support

The workflow measures candidate availability, candidate disagreement, nonpositive prices, distinct price counts, within-pair standard deviations and price ranges. Diagnostics are at product-store level.

## 5B.3 — Zero-demand calendar candidates

For each product-store pair, the workflow generates a sequential DAY calendar between its first and last eligible positive-quantity transaction. A missing transaction is labelled no transaction observed, not verified zero demand. The data does not establish active assortment or in-stock status. The zero-demand label gate therefore remains closed.

## 5B.4 — Temporal validation

The audit records a chronological 70/15/15 design over distinct observed DAY indices and expanding-window 28-index rolling-origin candidates. DAY is a sequential index, not a calendar date. Final holdout customer-level rows are not materialized.

## 5B.5 — Modelling gate

Elasticity estimation remains blocked until price regime is independently identified and within-product-store price variation is adequate. True zero-demand modelling remains blocked until active assortment and in-stock status are established. Promotion features remain blocked pending conflict and DAY-to-WEEK resolution.

## Outputs

- phase5b_pre_modeling_audit.json
- product_store_price_support.parquet
- product_store_active_interval_calendar.parquet
