# Phase 5B.1 — Source evidence investigation

## Decision summary

The published Complete Journey documentation provides a transaction-level indicator that a loyalty-card discount was applied: `RETAIL_DISC`. The guide explicitly describes the example transaction's retail discount as having been applied due to a loyalty card. This is useful evidence about a discount event, but it is not a customer membership/status field.

The source does not provide a standalone transaction-level loyalty-status flag. A zero `RETAIL_DISC` value means no retail/loyalty discount is recorded on that transaction; it does not prove that the household was not a loyalty-card member. Do not create a persistent household loyalty-status label from this field.

The source also does not establish store-product assortment dates or in-stock availability. A product master describes products sold in the study; transaction rows establish observed purchases; and `causal_data` establishes weekly mailer/display features. None of these identifies every product-store-day on which an item was ranged and available for purchase.

## Evidence inventory

| Source | Documented content | What it can establish | What it cannot establish |
|---|---|---|---|
| `transaction_data` | `household_key`, `BASKET_ID`, `DAY`, `PRODUCT_ID`, `QUANTITY`, `SALES_VALUE`, `STORE_ID`, `RETAIL_DISC`, `TRANS_TIME`, `WEEK_NO`, `COUPON_DISC`, `COUPON_MATCH_DISC` | Purchase events and transaction-level discount amounts; the guide identifies `RETAIL_DISC` in its worked example as a loyalty-card discount | Explicit loyalty membership/status, non-purchase availability, inventory or stockout |
| `product` | Product descriptors including department, brand, commodity, sub-commodity and size | Product identity and taxonomy | Store-specific ranging, assortment start/end dates, availability or inventory |
| `causal_data` | Product × store × week promotional state, mailer and display | Whether a product was featured in a weekly mailer or in-store display (other than regular placement) | Regular assortment, stock availability, inventory, stockouts or all non-promoted days |
| `campaign_table` / `campaign_desc` | Household campaign receipt and campaign dates | Campaign assignment/receipt at the documented grain | Loyalty-card membership or transaction price regime |
| `coupon` / `coupon_redempt` | Coupon-product-campaign mappings and observed redemption events | Coupon eligibility mappings and redemptions | Loyalty-card membership; a redemption is not a loyalty-status field |
| `hh_demographic` | Demographic descriptors for a subset of households | Limited household demographic data | Loyalty status or store-product availability |

## Price-regime interpretation

The guide documents two price calculations:

- Loyalty-card formula candidate: `(SALES_VALUE - (RETAIL_DISC + COUPON_MATCH_DISC)) / QUANTITY`
- Non-loyalty-card formula candidate: `(SALES_VALUE - COUPON_MATCH_DISC) / QUANTITY`

The worked example says a nonzero retail discount was applied due to a loyalty card and distinguishes the regular shelf price excluding that discount from the shelf price including it. Therefore:

1. `RETAIL_DISC` is a defensible row-level signal that a loyalty-card discount was recorded when its value is nonzero.
2. It is not an explicit loyalty membership flag and cannot classify a household as a member/non-member.
3. A zero value means no such discount is recorded on that line; it does not prove non-membership.
4. Do not infer a household-level status or impute status across that household's other transactions.
5. Before using either candidate in an elasticity model, perform a sign-aware worked-example reconciliation on raw transaction lines and verify that the formula implementation reproduces the guide's example. Preserve both candidates until this check is completed.
6. Keep observed paid/receipt price, regular shelf price, retailer receipts and contribution profit as separate concepts. `SALES_VALUE` is retailer receipts, not automatically customer-paid spend or contribution profit.

## Assortment and availability decision

No inspected Complete Journey table documents store-product assortment effective dates, daily inventory, in-stock status or stockout events. The transaction file is purchase-event data, not a complete availability panel. The product master is not a store assortment table. The causal panel describes promotional feature state only.

Consequently, the Phase 5B active-interval calendar is only a calendar of candidate product-store observation intervals. Its absent transaction days must remain `no_transaction_observed`; they cannot be relabelled as verified zero demand. The zero-demand forecasting gate remains closed unless an independent assortment/inventory source is obtained.

## Promotion decision

The guide defines `causal_data` as whether a product was featured in a weekly mailer or in-store display other than regular product placement. This supports a promotion-feature indicator after the repeated product-store-week conflicts and DAY-to-WEEK mapping are resolved. It does not support an availability/assortment inference. Campaign and coupon receipt are separate customer-level records; TypeA coupon selection is based on prior purchase behaviour and the specific household-level 16-coupon allocation is outside the database.

The promotion join gate remains closed pending the existing Phase 2C/2D conflict and time-key investigation.

## Modelling gates after 5B.1

| Workstream | Decision | Reason |
|---|---|---|
| Row-level loyalty-discount event flag | Supported with qualification | Nonzero `RETAIL_DISC` is documented as a loyalty-card discount event |
| Household loyalty membership status | Not supported | No independent membership/status field |
| Price candidate selection | Not yet approved | Must complete sign-aware worked-example reconciliation and semantic validation |
| Product-store active assortment | Not supported | No store assortment history |
| Verified in-stock zero demand | Not supported | No inventory/availability/stockout observations |
| Promotion exposure | Still blocked | Conflicting causal keys and DAY-to-WEEK mapping unresolved |
| Elasticity estimation | Not approved | Price semantics, price support, and endogeneity/selection diagnostics still required |
| Zero-demand forecasting | Not approved | Active assortment and in-stock status unavailable |

## Required next evidence

1. Reconcile representative raw transaction lines against the official guide's three worked examples, including negative discount sign handling.
2. Quantify the share of rows with positive, negative, and zero `RETAIL_DISC`, and cross-tabulate candidate disagreement against nonzero retail discount.
3. Inspect whether price variation remains within product-store over time after applying the verified price interpretation.
4. Search for a permitted independent store assortment/inventory source. If none exists, restrict demand analysis to observed positive purchase events and do not claim zero-demand forecasts.
5. Resolve causal panel conflicts and DAY-to-WEEK mapping separately before any promotion join.

## Sources

- dunnhumby, *The Complete Journey User Guide* (2014), pp. 4–6 and 10: https://raw.githubusercontent.com/Lanbig/CSC465-visualization-project/master/Dataset/dunnhumby%20-%20The%20Complete%20Journey%20User%20Guide.pdf
- Public schema reference for the Complete Journey tables: https://github.com/bltap-plmarket/dunnhumby-complete-journey/blob/main/docs/SCHEMA.md

This investigation does not alter raw data, select a price formula, join promotion exposure, label zero demand, or fit models.
