# Phase 2B — Integrity investigation outputs and app contract

## Purpose

Phase 2B is a read-only follow-up to Phase 2. It creates durable, machine-readable diagnostics for the PROFITMATH AI EDA application. It does not alter raw source tables or automatically clean records.

## Run

GitHub Actions workflow: `.github/workflows/phase2b-integrity.yml`

Manual dispatch on `main`. The workflow downloads the immutable Phase 1 archive from private Backblaze B2, verifies SHA-256, runs the investigation, uploads outputs to B2, and publishes a GitHub Actions artifact.

## Durable storage

Backblaze B2 bucket prefix:

`reports/complete-journey/phase2b/`

GitHub artifact:

`profitmath-phase2b-integrity` (90-day retention)

The B2 copy is the durable source for the app. The GitHub artifact is a convenient review/download copy, not the permanent application data store.

## Output contract

| File | Purpose | App usage |
|---|---|---|
| `phase2b_integrity_summary.json` | Machine-readable counts, global grain checks, financial aggregate diagnostics, caveats and thresholds | KPI cards, data-quality status, methodology and warnings |
| `data_quality_decision_log.csv` | Issue, current status and next check | EDA issue tracker / decision log |
| `transaction_anomaly_records.csv` | Original transaction columns plus explicit zero/extreme/negative flags | Filterable anomaly explorer; show basket, household, product, discounts |
| `transaction_candidate_grain_duplicates.csv` | Global duplicate groups for candidate transaction key | Key integrity diagnostics |
| `coupon_duplicate_mapping_groups.csv` | Duplicate groups for observed coupon tuple | Coupon mapping diagnostics |
| `coupon_upc_product_multi_campaign.csv` | UPC-product pairs mapped to multiple campaigns | Coupon mapping relationship view |
| `causal_panel_duplicate_product_store_week.csv` | Global repeated product-store-week key groups | Panel integrity diagnostics |
| `financial_field_reconciliation.csv` | Sums and signed-field counts for sales and discounts | Financial reconciliation cards/table |
| `financial_discount_sign_combinations.csv` | Row counts and sales totals by discount sign pattern | Financial EDA charts |

## App loading contract

The app should load these reports from the private B2 prefix using server-side credentials (never expose B2 application keys in browser/client code). Cache the downloaded report objects by an explicit report version or run ID. Keep the JSON and CSV files as the canonical app data source; do not reconstruct summary numbers from screenshots or hardcode metrics into the UI.

Recommended app sections:
1. Dataset integrity overview from `phase2b_integrity_summary.json`.
2. Transaction anomaly explorer from `transaction_anomaly_records.csv`.
3. Candidate-key integrity from the transaction and causal-panel duplicate CSVs.
4. Coupon mapping diagnostics from the two coupon CSVs.
5. Financial reconciliation from the two financial CSVs.
6. Decision log from `data_quality_decision_log.csv`.

## Interpretation safeguards

- A flag is a review queue, not a recommendation to delete a row.
- The extreme-quantity threshold defaults to 10 because Phase 2's deterministic sample p99 was 10. It is an investigation threshold only.
- Candidate key duplication is not automatically proof of invalid data. Confirm source semantics before enforcing uniqueness.
- The observed coupon tuple is `COUPON_UPC + PRODUCT_ID + CAMPAIGN`; its semantic role must be confirmed.
- Financial field sums and arithmetic combinations are descriptive diagnostics. No net-sales or contribution-profit formula is approved by this phase.
- No COGS, fulfilment, payment, service or complete returns cost ledger is present in the supplied dataset.
- Raw data remains unchanged. All cleaning/eligibility rules must be separately specified, versioned and tested.
