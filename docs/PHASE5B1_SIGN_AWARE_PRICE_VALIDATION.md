# Phase 5B.1.1 — Sign-aware raw price validation

## Purpose

Reconcile the signed raw transaction discount fields with the three worked examples in the 2014 Complete Journey User Guide. Quantify whether the two guide-derived price candidates differ exactly on rows with nonzero `RETAIL_DISC`, and inspect price histories within product-store pairs.

This audit reads the immutable raw transaction and product files. It does not alter source data, infer household loyalty membership, select a price formula for modelling, join promotion exposure, label absent transaction days as zero demand, or fit a model.

## Worked-example reconciliation

The guide states:

- Loyalty-card price = `(SALES_VALUE - (RETAIL_DISC + COUPON_MATCH_DISC)) / QUANTITY`
- Non-loyalty-card price = `(SALES_VALUE - COUPON_MATCH_DISC) / QUANTITY`

The worked examples describe discount magnitudes as positive amounts, while the transaction file stores discount fields with negative signs. The formulas must be applied to the signed source fields as written; a negative discount is therefore added back when subtracted.

| Guide example | Quantity | SALES_VALUE | RETAIL_DISC | COUPON_MATCH_DISC | Regular shelf-price candidate | Discounted/other candidate |
|---|---:|---:|---:|---:|---:|---:|
| Line 1: no recorded retail or coupon discount | 1 | 1.39 | 0.00 | 0.00 | 1.39 | 1.39 |
| Line 2: loyalty-card discount | 2 | 2.00 | -1.34 | 0.00 | 1.67 | 1.00 |
| Line 3: manufacturer coupon/match example | 2 | 2.89 | 0.00 | -0.45 | 1.67 | 1.67 |

For line 3, the guide separately describes a manufacturer coupon amount of $0.55, customer payment of $2.34, and retailer receipt of $2.89. `COUPON_DISC` is not `COUPON_MATCH_DISC`; it must not be substituted into the documented price formulas. The $0.45 match amount is the amount used by the guide's shelf-price calculation.

The automated worked-example checks are explicit synthetic reconciliation checks based on the guide's published arithmetic. They do not claim that the example lines were found verbatim in the raw transaction file.

## Algebraic identity

For valid rows with positive quantity and both candidates available:

`regular_shelf_price_candidate - loyalty_discounted_price_candidate = -RETAIL_DISC / QUANTITY`

Therefore, up to the declared floating-point tolerance, the two candidates disagree if and only if `RETAIL_DISC != 0`. This identity is mathematical, not empirical evidence that every positive-sign or negative-sign row is semantically valid. The audit reports the observed sign distribution and mismatch count separately.

- Negative `RETAIL_DISC`: subtracting the negative source value adds its magnitude back; the first candidate is higher than the second.
- Zero `RETAIL_DISC`: both candidates coincide. This means no retail/loyalty discount amount is recorded on that transaction line; it does not establish that the household is not a loyalty-card member.
- Positive `RETAIL_DISC`: retained as a distinct sign category. It reverses the candidate ordering and requires source-level review; it is not silently converted with `ABS()`.

## Product-store history audit

The output `product_store_price_history.csv` reports, within each classified-merchandise product-store pair:

- transaction count and distinct sequential DAY indices observed;
- positive, negative and zero `RETAIL_DISC` counts;
- candidate disagreement count;
- distinct positive candidate prices and min/max for both candidates;
- mean candidate gap.

The audit also exports every row that fails the numerical iff check at the 1e-9 candidate-gap tolerance to `retail_disc_identity_mismatch_rows.csv`; these rows must be inspected before interpreting a nonzero mismatch count. These are transaction-history diagnostics, not a complete daily assortment or inventory panel. Repeated observations are purchase events; absence of a transaction is not evidence of zero demand or in-stock availability. Price variation is descriptive and does not establish exogenous price variation or identify causal elasticity.

## Decision gates

| Workstream | Decision after this audit |
|---|---|
| Guide arithmetic and signed-field reconciliation | Automated worked-example checks must pass |
| Candidate disagreement identity | Report exact mismatch count on eligible rows |
| Row-level discount event | Nonzero `RETAIL_DISC` indicates a recorded retail/loyalty discount amount, with sign preserved |
| Household loyalty membership | Not inferred |
| Price formula for elasticity | Not selected by this audit |
| Elasticity estimation | Not approved; support, endogeneity and selection diagnostics remain necessary |
| Verified zero-demand modelling | Not approved; independent assortment/inventory evidence is still absent |
| Promotion join | Not approved; causal panel conflicts and DAY-to-WEEK mapping remain unresolved |

## Outputs

- `phase5b1_sign_aware_price_validation.json`
- `retail_disc_sign_reconciliation.csv`
- `product_store_price_history.csv`

The workflow downloads the SHA-256-verified raw archive from private Backblaze B2, extracts only the two required CSVs, runs unit tests and the full-data audit, uploads derived outputs to private Neon Object Storage under `profitmath/complete-journey/phase5b1/`, verifies object sizes, and retains a GitHub Actions artifact.

## Source

dunnhumby, *The Complete Journey User Guide* (2014), p. 4. The source defines SALES_VALUE as retailer receipts rather than actual customer-paid price and supplies the two price formulas and three worked-example explanations: https://raw.githubusercontent.com/Lanbig/CSC465-visualization-project/master/Dataset/dunnhumby%20-%20The%20Complete%20Journey%20User%20Guide.pdf#page=4

This audit does not alter raw data, infer household status, select a modelling formula, open the zero-demand gate, join promotions, or fit models.
