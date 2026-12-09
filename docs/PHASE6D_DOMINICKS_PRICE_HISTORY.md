# Phase 6D — Dominick's cereal price-history change-window diagnostics

## Objective

Phase 6D scans the Phase 6A cereal STORE × WEEK relative-price output for persistent candidate changes. It is a descriptive diagnostic intended to identify weeks worth inspecting against external research records. It does not recover the randomized assignment roster, identify the original experiment start date, classify stores, or estimate treatment effects.

## Inputs

The workflow reads only the derived Phase 6A outputs from private Backblaze B2:

- \`phase6a_cereal_store_week_price_index.csv\`
- \`phase6a_cereal_week_decode.csv\`

It joins the committed store-zone reference for descriptive grouping. No raw source file is downloaded or placed in the GitHub artifact.

## Scan design

For every candidate start week from 27 through 384:

1. Summarize each store's median relative-price index over the 26 preceding calendar weeks.
2. Summarize the same index over the next 16 calendar weeks, beginning at the candidate week.
3. Require at least 21 observed weeks in the 26-week pre-window and 13 observed weeks in the 16-week post-window.
4. Calculate the descriptive percentage change between the two medians.
5. Aggregate candidate changes across stores by candidate start week.

The 26/16-week lengths are motivated by the published design summary recorded in Phase 6A: a 26-week baseline and tests lasting at least 16 weeks. They are scan-window settings only; no candidate week is asserted to be the experimental window. The minimum 80% observation thresholds are transparent data-coverage filters, not evidence of random assignment or statistical power.

Two series are screened:

- All valid price rows.
- The SALE-blank subset, shown only as a sensitivity screen. A blank SALE field does not establish that no promotion occurred.

Weeks without an observed index remain missing. The script does not fill them with zero, interpolate, carry values forward, or infer product availability.

## Ranking

The candidate-week summary reports the number of stores meeting the coverage thresholds, the median store-level change, median absolute change, 10th/90th percentiles, and the share of stores with positive/negative shifts. A week is eligible for the JSON top-ten triage list when at least 10 stores satisfy the coverage rules; candidates are then ranked by median absolute store-level change.

All windows overlap, and selecting the largest changes induces multiple-comparison and selection risk. No p-values, confidence intervals, standard errors, treatment labels, or causal claims are produced.

## Important limitations

- Phase 6A's store-week index uses the UPCs observed in each store-week. A changing UPC mix may move the index even without a within-UPC pricing-regime change.
- Relative prices are normalized against the cross-store median for the same UPC and week. They are descriptive comparisons, not direct measures of assigned price policy.
- SALE-blank is not a verified no-promotion sample.
- Candidate change weeks are not original experiment dates, and no assignment roster is reconstructed.
- The scan does not use sales or profit outcomes to create or rank candidate dates.
- Source gross profit is not full contribution profit; no contribution-profit optimization occurs in this phase.

## Outputs

- \`phase6d_dominicks_price_history_change_windows.json\` — scan settings, coverage counts, top descriptive candidate windows and closed methodological gates.
- \`phase6d_store_series_coverage.csv\` — observed price-index coverage and internal missing-week gaps by store and series.
- \`phase6d_store_candidate_change_windows.csv\` — eligible store-level pre/post windows.
- \`phase6d_candidate_week_summary.csv\` — cross-store summary for every candidate week.

The compact JSON is stored in private Neon Object Storage. Derived CSVs and JSON are stored in private Backblaze B2. GitHub Actions retains aggregate outputs only.

## Completion decision

Phase 6D is complete when the derived input files are retrieved and verified, all unit tests pass, the 399-week calendar and store-week keys validate, the scan finishes, and the derived outputs are verified in private storage.

A successful Phase 6D run completes a descriptive timing-diagnostics milestone only. Experimental replication remains blocked until the randomization roster and exact experimental calendar are independently verified.
