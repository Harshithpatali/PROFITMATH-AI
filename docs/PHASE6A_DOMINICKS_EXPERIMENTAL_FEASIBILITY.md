# Phase 6A — Dominick's experimental pricing feasibility and replication protocol

## Status

- Historical randomized pricing experiments: verified in the published study and Kilts Center source documentation.
- Public movement data structure: documented.
- Store/category treatment-assignment roster: not located in the public data manual or download inventory reviewed for this phase.
- Exact experiment calendar weeks: not established from the public source material reviewed for this phase.
- Dataset files acquired or analyzed by this project: no.
- Academic-use eligibility for a public portfolio repository: requires confirmation from the Kilts Center before acquisition or use.
- Causal model approval: not granted.

This is a source and design audit. It is not an empirical replication and reports no new estimates.

## Why Dominick's is a promising independent study

The Kilts Center documents that the University of Chicago and Dominick's Finer Foods conducted randomized experiments in more than 25 categories during their 1989–1994 partnership. The scanner resource contains weekly store-level sales, prices, profit measures and deal codes for more than 3,500 UPCs, with additional UPC, store, demographic and customer-count files.

This is a separate research dataset. It must not be joined to dunnhumby Complete Journey without a verified product, store and time crosswalk. No such crosswalk has been established.

## Published experimental designs

The primary design source reviewed is Hoch, Drèze and Purk (1994), *EDLP, Hi-Lo, and Margin Arithmetic*, Journal of Marketing, 58(4), 16–27.

### Study 1 — category-by-category randomization

- All 86 Dominick's stores participated.
- Stores were randomly assigned to three pricing conditions separately on a category-by-category basis.
- The first study covered 19 categories and more than 5,000 SKUs.
- Control stores retained their existing everyday prices.
- EDLP stores received lower everyday prices; the decrease varied by category, averaging about 10%.
- Hi-Lo stores received higher everyday prices; the increase averaged about 10%.
- Within-category relative brand price positions were maintained.
- The pricing test ran for at least 16 weeks.
- The published analysis used a 26-week pre-test sales baseline, with a prior-year comparison window for categories with strong seasonality.
- Promotional prices were held at the same dollar price point across the three everyday-price conditions. The paper reports that approximately one-third of unit volume received promotional support.

This is the preferred first candidate for category-level price-response replication because treatment was randomized by store within category, and the design was intended to isolate everyday category-price effects while avoiding a change in each store's total basket price across all test categories.

### Study 2 — store-level randomization

- The second study took place approximately eight months after Study 1.
- It covered 26 categories and more than 7,500 items.
- All 86 stores were randomly assigned to one condition consistently across all participating categories:
  - 29 EDLP stores
  - 29 control stores
  - 28 Hi-Lo stores
- Price changes were rolled out over approximately one month.
- The published analysis used a 16-week period after price changes had been made in all 26 categories.
- The average category price change was about 9%; because the tested categories represented about one-third of store volume, the paper describes an approximately 3% storewide price-level difference.

Study 2 is useful as a secondary replication of a broader store pricing policy. Its treatment is a store-level pricing strategy, not a simple product-level price intervention.

## Published findings to use as external benchmarks

These values are published results from the 1994 paper. They are not estimates produced by PROFITMATH AI and must not be represented as such.

| Study | Condition vs control | Average unit-volume change | Average gross-profit change |
|---|---|---:|---:|
| Study 1 | EDLP | +3% | -18% |
| Study 1 | Hi-Lo | -3% | +15% |
| Study 2 | EDLP | +3% | -18% |
| Study 2 | Hi-Lo | -2% | +17% |

The benchmark is useful for checking direction and approximate magnitude after an independent replication. It is not a target to tune the analysis toward. Category-level differences and uncertainty must be reported.

## Public movement-file fields and measurement rules

The Kilts Center data manual describes weekly movement files with these fields:

- `STORE`: store identifier.
- `UPC`: product identifier.
- `WEEK`: sequential week identifier; use the manual's week/date decode table.
- `MOVE`: number of units sold.
- `PRICE`: retail price.
- `QU`: number of items bundled together.
- `PROFIT`: gross margin percentage. The manual gives 25.3 as 25.3 cents of gross profit per dollar of sales.
- `SALE`: deal code: `B` bonus buy, `C` coupon, `S` simple price reduction.
- `OK`: data-quality flag; the manual identifies valid records with 1 and suspect/trash records with 0.

The manual gives the sales calculation as:

`sales = PRICE * MOVE / QU`

A dataset-defined gross-profit-dollar measure can therefore be constructed as:

`gross_profit_dollars = sales * PROFIT / 100`

This is gross profit according to the source's margin measure. It is not fully loaded contribution profit: fulfilment, payment, service, returns and other operating costs are not established by this field.

The manual warns that the `SALE` field is not consistently populated: a set value indicates a promotion, but a blank value does not prove the absence of a promotion. It must not be treated as a complete promotion-exposure indicator.

The manual also documents that the CSV movement files contain truncated `PRICE` and `PROFIT` values plus `PRICE_HEX` and `PROFIT_HEX` full-precision representations. Preserve the source versions and verify which precision fields are used before estimation.

## Critical identification gap: assignment and timing

The published article documents the randomization procedures and group counts for Study 2. The public movement-file field list, however, does not document an explicit randomized assignment variable, treatment-group roster, or store/category assignment table. The reviewed download inventory lists category UPC and movement files plus general store, demographic and customer-count files; it does not identify a separate experiment-assignment file.

The article also describes test windows relative to implementation (at least 16 weeks for Study 1; 16 weeks after all categories had been rolled out for Study 2), but the material reviewed here does not establish exact calendar week numbers for each category/store intervention.

Consequently:

1. Do not label stores or store-category cells as randomized EDLP, control or Hi-Lo solely from observed post-period prices and then call the resulting comparison intention-to-treat.
2. Do not select experiment weeks by maximizing the observed quantity response.
3. Do not infer original assignment from the outcome variable `MOVE`.
4. First locate an authoritative assignment roster and intervention schedule, or obtain confirmation from the Kilts Center / study authors.
5. If assignment must be reconstructed from price histories, treat it as an exposure-reconstruction exercise. Document the algorithm, classify it without using sales outcomes, compare inferred group counts and price shifts with the published protocol, test sensitivity to ambiguous stores/categories, and do not call it verified original assignment without corroboration.
6. If an authoritative assignment map or defensible reconstruction cannot be established, stop the causal replication. At most, reproduce the published paper's aggregate findings as literature benchmarks or report descriptive scanner-data analyses.

This distinction is essential: a randomized experiment was conducted, but that fact alone does not prove the downloadable files preserve the original randomized assignment labels.

## Proposed analysis plan after assignment and timing are verified

### Primary: Study 1 category-level treatment effects

1. Start with one category whose UPC coverage, treatment mapping and pre/post periods can be independently verified.
2. Construct store × UPC × week outcomes, retaining the original UPC grain and preserving the source price and margin precision.
3. Use `OK=1` records according to the data manual. Keep missing movement records distinct from observed zero sales; do not automatically fill missing rows with zero.
4. Use `MOVE` for unit movement, `PRICE` for the recorded retail-price measure, and source-defined gross-profit dollars for the gross-profit outcome.
5. Estimate EDLP-versus-control and Hi-Lo-versus-control intention-to-treat contrasts using the documented assignment unit and timing. Use pre-period outcomes for precision and report category-specific estimates.
6. Use randomization inference that respects the within-category assignment design. Account for repeated categories within stores when calculating uncertainty.
7. Report the treatment's price first stage, unit-volume response, gross-profit response, confidence intervals, pre-period balance, missingness, treatment implementation and sensitivity to the experiment window.
8. Treat an instrumental-variable elasticity estimate as secondary. Use randomized assignment as the instrument for realized price only after the first stage is verified and the exclusion restriction is defended. Describe it as a local response to this experiment's category-price change, not a universal SKU or customer elasticity.

### Secondary: Study 2 store-level policy replication

After Study 1, and only if its assignment roster and rollout dates are verified, reproduce Study 2 using the 29/29/28 store allocation. The randomization unit is the store, so uncertainty must be calculated at the store level or by a randomization procedure that preserves the documented assignment counts. Report category outcomes and store-level outcomes separately; do not treat UPC-week rows as independent treatment assignments.

### Falsification and robustness

- Check pre-treatment balance and pre-trends using only pre-assignment outcomes.
- Verify that the price first stage matches the assigned conditions and reported approximate price changes.
- Check whether control prices remain stable relative to the treatment arms.
- Test whether treatment implementation is consistent across brands/UPCs within a category.
- Audit missing weeks, assortment entry/exit and `OK` flags.
- Treat promotional activity carefully because `SALE` is known to be incomplete and promotional price points were part of the experiment design.
- Correct for multiple category-level testing and distinguish pre-specified primary outcomes from exploratory heterogeneity.
- Compare directional and approximate aggregate results with the published benchmarks without forcing estimates to match them.

## Licensing and data-handling gate

The University of Chicago Booth Kilts Center states that the Dominick's data are for academic research purposes only and asks users to acknowledge the Kilts Center in working papers/publications.

Because PROFITMATH AI is also intended as a public professional portfolio, the project must not assume that portfolio publication is covered by the academic-research restriction. Obtain written clarification from the Kilts Center before acquiring the files for this use, publishing derived results or displaying them in a public repository.

Until that permission and the experiment-assignment evidence are resolved:

- Do not download or mirror the raw dataset through unofficial sources.
- Do not commit raw files, derived row-level data, or restricted artifacts to GitHub, B2 or Neon.
- Do not build a workflow that automatically acquires the dataset.
- Keep the experiment model gate closed.

## Decision

Dominick's is a credible published randomized-pricing research setting and a stronger candidate than Complete Journey for a separate price experiment replication. The next milestone is not model fitting. It is to obtain written use clarification and locate authoritative treatment assignment and week-level intervention metadata.

Current gates:

- `dominicks_data_use_cleared=false`
- `experiment_assignment_verified=false`
- `experiment_timing_verified=false`
- `causal_price_effect_estimation_approved=false`
- `instrumental_variable_elasticity_approved=false`
- `direct_merge_to_complete_journey_approved=false`

## Sources

- Kilts Center for Marketing, University of Chicago Booth, Dominick's overview and download page: https://www.chicagobooth.edu/research/kilts/research-data/dominicks
- Kilts Center, Dominick's data manual and codebook: https://www.chicagobooth.edu/research/kilts/research-data/-/media/enterprise/centers/kilts/datasets/dominicks-dataset/dominicks-manual-and-codebook_kiltscenter
- Kilts Center, Dominick's Scanner overview: https://kiltsdata.chicagobooth.edu/docs/datasets/dominicks-scanner/
- Hoch, S. J., Drèze, X., & Purk, M. E. (1994). EDLP, Hi-Lo, and Margin Arithmetic. Journal of Marketing, 58(4), 16–27. https://doi.org/10.1177/002224299405800402
