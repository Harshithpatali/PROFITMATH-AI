# Phase 6C — Dominick's mixture feasibility and outcome-related price missingness

## Purpose

Phase 6C assesses whether the official Dominick's Study 1 scanner data can support the three-component nonparametric mixture reconstruction described by Abrams, Gui and Hortaçsu (2018). It is a feasibility screen only. It does not fit a mixture, reconstruct treatment labels, estimate price elasticity or claim to recover the original randomization roster.

## Method reference

Abrams, Gui and Hortaçsu (2018) represent a store-week observation by a vector of UPC-level demeaned log prices. For UPC j, store i, week t, and store zone z, the coordinate is:

log(unit price for store i, UPC j, week t) minus the mean log unit price for UPC j across stores in zone z and week t.

Their application uses a three-component mixture associated with EDLP, Control and Hi-Lo regimes. Components are ordered by the mean sum of their demeaned log-price coordinates: lowest EDLP, middle Control, highest Hi-Lo.

The paper uses the nonparametric mixture approach of Benaglia, Chauveau and Hunter (2009). It assumes conditional independence of the price coordinates given the latent component. This is a substantive modelling assumption; unconditional coordinate correlations are not a test of it.

For three components, the cited coordinate-count screening inequality is 2^r - 1 >= 3r + 1. The first integer satisfying the inequality is r=4. This is only a necessary screen and does not establish sufficient identification for the three-component, independent-but-not-identically-distributed setting. The 2018 paper explicitly discusses this limitation.

## Inputs and population

The workflow reacquires the four core categories used in the 2018 recovery study:
- Analgesics (ana)
- Cereal-RTE (cer)
- Snack Crackers (sna)
- Soft Drinks (sdr)

Toothpastes (tpa) was also acquired in Phase 6B as an exploratory extra; it is not silently treated as equivalent to the paper's Oral Care category.

The source window is 1 January 1992 through 31 December 1993, corresponding to sequential WEEK values 121–224. Phase 6B's rules are reused:
- map stores to the manual's store-zone reference;
- retain OK=1 records;
- use positive finite unit prices for price coordinates;
- calculate activity eligibility using valid movement records, including MOVE=0 rows;
- require a zone to have more than three stores;
- retain zone×UPC coordinates with greater than 3% between-store price spread in at least one week;
- fail on duplicate STORE×UPC×WEEK keys rather than silently deduplicating.

No absent store-UPC-week rows are filled. No missing price is imputed. No missing transaction is labelled zero demand.

## Coordinate-support screen

Within each zone, candidate UPC coordinates are ranked by observed price coverage, with the number of zone-weeks satisfying the greater-than-3% between-store spread screen used as a tie-break. The ranking does not use unit sales or experiment labels.

For the highest-coverage 4, 6, 8, 10, 12, 16 and 20 coordinates, report:
- number and share of store-week rows with a fully observed vector;
- number of stores and weeks represented;
- unconditional pairwise absolute correlation summaries for complete-case top-4 and top-8 vectors;
- number of observed coordinates per eligible store-week.

The 200 complete store-week top-4 vector threshold is an internal feasibility triage rule only. It is not a statistical power calculation, a theorem, or evidence that a mixture is identified.

All price coordinates are demeaned within zone×week×UPC before they enter the support matrix. No complete-case row is constructed by filling or interpolating missing prices.

## Price missingness and selection risk

Phase 6B found that, after the OK=1 filter, the number of nonpositive/missing unit-price rows exactly equalled the number of zero-movement rows in each of the five audited categories; there were no negative or missing movement rows in those summaries. Phase 6C recomputes the cross-tab from the acquired raw movement files and reports:
- zero-movement rows with and without a valid unit price;
- positive-movement rows with and without a valid unit price;
- the corresponding missing-price shares.

If price is unavailable exactly when an UPC records no movement, a complete-case price vector selects store-week-UPC observations on realized sales. This is outcome-related missingness, not an ordinary random omission. A mixture estimated only on the resulting complete-case store-week rows may represent a selected set of store-weeks and may distort the latent-regime distribution. The current phase quantifies this issue but does not claim to correct it.

Potential future routes include locating a source that records posted prices even when no sales occur, or developing and justifying a missing-coordinate likelihood that does not equate absent price observations with zeros. Neither is implemented or approved here.

## What Phase 6C does not establish

- A necessary coordinate count is not sufficient identification.
- Unconditional correlation diagnostics do not establish or refute conditional independence given the latent regime.
- Complete-case sample size does not resolve selection on observed purchases.
- Component labels would be inferred regimes, not original randomized assignment labels.
- The original assignment roster and exact experiment calendar weeks remain unverified.
- No causal price effect, elasticity, zero-demand forecast or contribution profit is estimated.

## Decision gates

All remain closed:
- mixture estimation;
- treatment-regime reconstruction;
- causal price-effect estimation;
- original assignment roster verification;
- exact experiment-week verification.

Phase 6C will be considered successful when the coordinate support and price-missingness diagnostics are reproducible and stored. That is a successful feasibility result even if it concludes that the current observed-price matrix is unsuitable for direct mixture estimation.

## Outputs and storage

- phase6c_mixture_feasibility.json — category-level feasibility, support, missingness and gates.
- phase6c_zone_upc_coordinate_coverage.csv — coverage for each candidate coordinate.
- phase6c_store_week_observed_coordinate_support.csv — observed coordinate counts per store-week.

Compact JSON is uploaded to private Neon Object Storage under profitmath/dominicks/phase6c/. CSV diagnostics and raw files are stored privately in Backblaze B2 under derived/dominicks/phase6c/ and raw/dominicks/phase6c/. GitHub artifacts contain aggregate diagnostics only.

## Sources

- Abrams, E., Gui, G., & Hortaçsu, A. (2018). Finding Exogenous Variation in Data. https://arxiv.org/abs/1704.07787
- Benaglia, T., Chauveau, D., & Hunter, D. R. (2009). An EM-like algorithm for semi- and nonparametric estimation in multivariate mixtures. Journal of Computational and Graphical Statistics, 18(2), 505–526. https://doi.org/10.1198/jcgs.2009.07175
- Kilts Center, Dominick's Scanner overview and data files: https://www.chicagobooth.edu/research/kilts/research-data/dominicks
- Phase 6B source audit: docs/PHASE6B_DOMINICKS_SOURCE_AUDIT.md
