# Phase 2 — Data audit and EDA protocol

## Purpose

Describe and challenge the acquired tables before feature engineering, predictive modelling, causal estimation or optimization. This phase is descriptive and diagnostic only.

## Table inventory

| Table | Primary role | Key questions |
|---|---|---|
| transaction_data | Household-basket-product-store-day observations | Validity of quantity, sales, discounts, basket grain, time indices |
| product | Product attributes and taxonomy | Product key uniqueness, taxonomy missingness and coverage |
| hh_demographic | Household descriptors | Household key uniqueness and population coverage |
| campaign_desc | Campaign windows | Campaign ID uniqueness, day-window validity and overlap |
| campaign_table | Household-campaign mapping | Duplicate assignments and valid campaign references |
| coupon | Coupon-product-campaign mapping | Duplicate mappings and valid product/campaign references |
| coupon_redempt | Household-day-coupon-campaign events | Valid coupon/campaign references and event duplication |
| causal_data | Product-store-week display/mailer panel | Panel grain, exposure coding, product coverage and time coverage |

## Audit layers

1. **File integrity:** required files, byte sizes, SHA-256 hashes, expected columns, row counts and parse failures.
2. **Schema and missingness:** data types, null counts, unexpected categories, malformed numeric values.
3. **Key integrity:** candidate primary-key uniqueness, exact duplicates, composite-key duplicates and cross-table reference coverage.
4. **Business rules:** nonnegative/zero/extreme quantity, sales and discount diagnostics; valid campaign day windows; plausible coupon and exposure values.
5. **Time integrity:** DAY/WEEK_NO ranges, monotonic coverage and consistency of day-to-week mapping. These are sequential indices, not calendar dates.
6. **Population and selection:** household coverage in demographics and campaign tables; transaction participation differences; sparse coupon redemption.
7. **Panel integrity:** product-store-week coverage, missing combinations, duplicate panel keys, display/mailer support and balance.
8. **Exploratory distributions:** transaction volume by day/week, concentration by household/store/product, product taxonomy and available demographic categories.

## Required interpretation

- A missing demographic row means demographic information is unavailable; it does not mean the household is invalid.
- A household absent from campaign_table is not automatically an orphan or bad transaction.
- Coupon-table duplicate rows must be inspected at the natural mapping grain before any deduplication decision.
- Extreme or zero quantities are flagged for investigation, never silently removed.
- Negative discount fields may represent accounting conventions; interpret signs using source documentation and empirical patterns.
- Sales value and discount fields are not a complete profit ledger.
- Coupon redemption is an observed post-assignment event and must not be used as if it were randomized treatment.
- TypeA coupon targeting is selected using prior purchase behaviour. Treatment assignment and exposure need separate definitions.
- The EDA script's chunk-local duplicate checks can miss duplicates spanning chunk boundaries. A global uniqueness claim requires a global sort, database constraint or equivalent exact check.

## Outputs

The workflow writes:
- `eda_summary.json`: machine-readable audit and caveats;
- CSV count tables for transaction day/week/household/store/product;
- CSV distributions for panel display/mailer/week;
- top product taxonomy and demographic distributions;
- PNG diagnostic charts.

## Gate before modelling

Do not begin modelling until the team has reviewed:
- key uniqueness and referential coverage;
- extreme/zero/negative transaction values;
- campaign/coupon relationship definitions;
- panel grain and exposure coding;
- demographic selection and representativeness;
- day/week mapping and chronological split feasibility;
- data provenance, usage rights and reproducibility.

Record unresolved issues in a data-quality decision log. Preserve raw data and make any future cleaning rules explicit, tested and reversible.
