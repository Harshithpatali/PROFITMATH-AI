# Phase 5E — Transaction-level price reconstruction and identification evidence

## Purpose

Phase 5E investigates whether the quantity-weighted PRODUCT_ID × STORE_ID × DAY price candidates used in Phase 5D conceal materially different transaction-line price support. It also inventories independent datasets that may provide price assignment, promotion, availability or supply information. This is an evidence and identification phase, not an elasticity estimation phase.

## Input and chronology

The workflow reacquires transaction_data.csv and product.csv from the same Kaggle dataset slug configured in Phase 1 (frtgnn/dunnhumby-the-complete-journey), then records SHA-256 digests for both exact CSV inputs. This avoids relying on the current Backblaze application key for raw-object reads, which returns 403 Forbidden. It also downloads the Phase 5D JSON from private Neon Object Storage. Before building transaction-level aggregates, the script checks that raw Complete Journey and Phase 5D have identical distinct sequential DAY counts and the same 85% analysis cutoff.

The script first derives the ordered set of distinct DAY indices. It uses only those indices to define the cutoff. Transaction lines after the 85% cutoff are excluded from the analytical table; final-holdout rows are not aggregated or scored. DAY is a sequential index, not a calendar date.

The analysis applies the exact Phase 2E product taxonomy classification and retains positive-quantity rows only for classified_merchandise. Fuel, miscellaneous-sales, unknown-taxonomy and unmatched-product rows are excluded, matching the Phase 5A/5D unit-demand panel definition. The Phase 5E product-store pair count must reconcile exactly to Phase 5D before the run can pass. It then keeps classified transaction lines with product and store identifiers. It does not infer assortment, availability or zero demand from missing transactions.

## Transaction-level price reconstruction

Both guide-derived candidates are calculated at the original transaction-line grain using signed source fields exactly as stored, but only where SALES_VALUE is positive and the required discount fields are present, consistent with the Phase 2E formula-candidate eligibility:

- Regular-price candidate: \`(SALES_VALUE - (RETAIL_DISC + COUPON_MATCH_DISC)) / QUANTITY\`
- Discounted-price candidate: \`(SALES_VALUE - COUPON_MATCH_DISC) / QUANTITY\`

No ABS() transformation is applied. Positive, zero and negative RETAIL_DISC values remain separate. A numerical identity check compares the candidate gap with \`-RETAIL_DISC / QUANTITY\`; it is an algebraic validation, not a semantic price-formula selection.

For each PRODUCT_ID × STORE_ID × DAY, the script counts distinct positive transaction-line candidate prices (rounded to four decimal places for counting), price ranges and within-day dispersion. It then summarizes observed purchase-day support and the frequency of multiple candidate prices within a day for each product-store pair.

This can establish whether the Phase 5D daily weighted average conceals line-level price dispersion. It cannot establish that each distinct transaction-line price is a posted shelf-price change: differences may reflect loyalty discounts, manufacturer coupon matches, offers, customer mix, package/quantity semantics or other transaction-level composition. Candidate prices are not actual customer-paid spend and SALES_VALUE remains retailer receipts.

The output CSV contains one row per product-store pair and summarizes observed support, within-day multi-price frequency, price-level counts and price ranges. No daily missing rows are filled and no absent transaction is labelled zero demand.

## Independent data-source inventory

### Dominick’s Finer Foods scanner — strongest price-identification research candidate

The University of Chicago Booth Kilts Center documents weekly store-level UPC sales, prices, profit measures and promotion activity. The historical partnership conducted randomized experiments in more than 25 categories during 1989–1994. The dataset covers a former Chicago-area chain and is made available at no cost to academic researchers, with use limited to academic research. Before calling any treatment comparison randomized, the exact category-specific assignment files, treatment timing, randomization unit and experiment implementation must be verified in the manual and downloaded data. The existence of experiments in the source history does not alone prove that every category's downloadable movement file contains a treatment assignment field. The documented inventory does not establish item-level stockout or in-stock records. This is a separate replication study, not a direct merge to Complete Journey; no product/store crosswalk has been verified.

Source: https://kiltsdata.chicagobooth.edu/docs/datasets/dominicks-scanner/

### NIQ Retail Measurement Services scanner — richer observational price/promotion panel

The Kilts Center describes weekly store-level UPC units, dollar sales and prices, plus feature/display activity and price reductions or coupons. The current source page lists 2006 onward, annual updates with a two-year lag (through 2024 on the page reviewed for this phase), and access for University of Chicago subscribers. The published description does not establish random price assignment, a valid excluded instrument, or item-level in-stock/stockout observations. This may support a separate, richer observational panel if access is authorized, but scanner price variation is not by itself an identification strategy.

Source: https://kiltsdata.chicagobooth.edu/docs/datasets/niq-rms-scanner/

### FreshRetailNet-50K — open availability/stockout benchmark

The dataset card documents 50,000 store-product 90-day time series, 865 perishable SKUs across 898 stores in 18 cities, hourly sales and stock-status annotations, discounts and weather/activity covariates. The card lists CC BY 4.0. This is a promising independent source for availability-aware demand and stockout-censoring research. It does not provide a verified transaction-level posted-price history, randomized price assignment or cost/supply instrument in the published field list. It is a separate benchmark, not a direct Complete Journey merge.

Source: https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-50K

## Identification strategy assessment

The current Complete Journey price candidates are derived from the transaction records themselves. Recovering their micro-level dispersion improves measurement of observed transaction-line price variation, but does not remove simultaneity or endogenous transaction composition. Complete Journey still lacks an approved price-assignment source, verified product-store availability/stockout measures, a resolved promotion join, and an identified cost/supply or competitor-price instrument. There is no verified external product/store/time crosswalk to any candidate source listed above.

The preferred external routes are:

1. Use Dominick’s as a distinct experimental/price-promotion replication only after confirming a specific category's randomized assignment and treatment metadata and confirming academic-use eligibility.
2. Use FreshRetailNet-50K as a separate stockout-aware demand benchmark, not an elasticity identification source.
3. Use NIQ RMS as a richer observational panel only if subscriber access is available; design and justify identification separately.

Before any causal price-response model is approved, the chosen source/design must establish the price treatment or excluded shock, its assignment unit and timing, treatment/control or instrument definitions, overlap/relevance, a credible exclusion restriction, promotion timing, availability/stockout handling, product/store-time support, licensing and a validation/falsification plan. Post-treatment controls such as realized coupon redemption must not be treated as pre-treatment confounders.

## Decision and gates

Transaction-line reconstruction is approved for descriptive price-support analysis only. The inventory identifies plausible separate research datasets, but no direct external merge or Complete Journey causal identification design is approved by this phase. No price formula is selected, no household loyalty status is inferred, no causal elasticity is estimated, no zero-demand model is approved, and no contribution profit is estimated.

- price_elasticity_estimation_approved=false
- zero_demand_forecasting_approved=false
- promotion_join_approved=false
- direct_external_merge_approved=false

## Outputs and storage

- phase5e_transaction_price_identification.json — machine-readable transaction price support, external-source inventory, identification criteria and decision.
- phase5e_product_store_transaction_price_support.csv — product-store-level transaction-line support summary.

The transaction and product CSVs are acquired only inside the ephemeral GitHub Actions runner and are not committed or uploaded. Their SHA-256 digests are recorded in the summary. The compact JSON is uploaded to private Neon Object Storage under profitmath/complete-journey/phase5e/. The product-store CSV is uploaded to private Backblaze B2 under derived/complete-journey/phase5e/. Both uploads are verified by object size; the GitHub Actions artifact retains both files.

## Sources reviewed

- Kilts Center, Dominick’s Scanner overview and data files: https://kiltsdata.chicagobooth.edu/docs/datasets/dominicks-scanner/ and https://kiltsdata.chicagobooth.edu/docs/datasets/dominicks-scanner/data-files/
- University of Chicago Booth, Dominick’s dataset overview: https://www.chicagobooth.edu/research/kilts/research-data/dominicks
- Kilts Center, NIQ RMS Scanner: https://kiltsdata.chicagobooth.edu/docs/datasets/niq-rms-scanner/
- Dingdong Inc., FreshRetailNet-50K dataset card and license: https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-50K
- Wang et al. (2025), FreshRetailNet-50K paper: https://arxiv.org/abs/2505.16319

The source inventory records documented source capabilities, not evidence that access has been granted or that files have been acquired. No external dataset was downloaded or joined in Phase 5E.