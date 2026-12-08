# Phase 2D — Source-level semantic investigation

## Purpose
Phase 2D investigates the unresolved repeated product-store-week promotional records and extreme transaction quantity patterns. It is read-only: source CSVs are never altered, deduplicated, corrected, or filtered in place.

## Inputs
- Immutable Phase 1 archive from private Backblaze B2, reverified by SHA-256.
- Phase 2C conflict records, conflict classification, and transaction anomaly context from B2.

## Workstream A — promotional panel
The candidate grain is `PRODUCT_ID, STORE_ID, WEEK_NO`. The Complete Journey guide describes product placements by store and week, while the public completejourney reference describes product/store/week promotional data. Phase 2C found 15,245 repeated keys with conflicting display states. Phase 2D:
- Reconstructs all repeated keys.
- Separates display-only, mailer-only, and joint conflicts.
- Joins product taxonomy.
- Checks whether a matching product/store/week has transaction activity.
- Reports display-code frequencies and conflict concentration by taxonomy.

Transaction overlap is diagnostic only. It does not identify the correct placement state. Display and mailer codes remain nominal categories. No MAX/MIN, first-row, majority, or other arbitrary resolution is applied.

## Workstream B — transaction quantity semantics
Phase 2D profiles quantity and sales by product taxonomy, with separate gasoline-like product diagnostics and product-level anomaly summaries. It reports percentiles and sales-per-quantity ratios descriptively. These do not establish unit conversions. Gasoline and miscellaneous-sales products must not enter ordinary unit-demand or price models until measurement semantics are verified.

Zero-quantity rows remain in the source and are ineligible only for formulas dividing by quantity. Zero-sales rows remain visible for semantic review. Quantity >= 10 is not a global exclusion rule.

## Outputs
- `phase2d_investigation_summary.json`
- `phase2d_decision_log.csv`
- `causal_conflict_key_context.csv`
- `causal_conflict_display_code_distribution.csv`
- `causal_conflict_product_distribution.csv`
- `transaction_quantity_profile_by_taxonomy.csv`
- `transaction_gasoline_product_diagnostics.csv`
- `transaction_anomaly_product_diagnostics.csv`

B2 prefix: `reports/complete-journey/phase2d/`. GitHub artifact retention: 90 days. DuckDB temporary spill files are not uploaded.

## Run and acceptance
Run GitHub Actions workflow **Phase 2D — Source-level semantic investigation**. A successful run proves the investigation executed; it does not prove that the source conflicts have been resolved.

Acceptance rules:
- Preserve raw data and report all unresolved conflicts.
- Do not infer the correct display state from transaction presence.
- Do not convert gasoline quantity units without authoritative source evidence.
- Do not label sales receipts as customer spend or contribution profit.
- Do not begin promotion-effectiveness modelling on the unresolved panel.
