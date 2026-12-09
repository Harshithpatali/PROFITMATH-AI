# Phase 6B — Dominick's source acquisition and price-support audit

## Objective

Acquire a focused set of official Dominick's scanner files and test whether the public data support reconstruction of the Study 1 store-week-category pricing regimes described by Abrams, Gui and Hortaçsu (2018). Phase 6B is a source audit, not a treatment-label or elasticity estimation phase.

## Pilot categories

The workflow acquires four core literature-benchmarked categories and one exploratory extra:

- Analgesics (`ana`)
- Cereals (`cer`)
- Snack Crackers (`sna`)
- Soft Drinks (`sdr`)

The 2018 recovery paper's Table 2 reports within-experiment-period label recovery accuracy of 98% for Analgesics, 93% for Cereals-RTE, 99% for Crackers-snack and 63% for Soft Drinks. Its all-data accuracies for those categories are 44%, 46%, 44% and 60%, respectively. These are the authors' published validation results, not expected accuracy guarantees for this implementation and not metrics produced by PROFITMATH AI. Toothpastes (`tpa`) was also acquired as an exploratory extra in this Phase 6B run; it is not one of those four directly benchmarked categories, and no Oral Care crosswalk is assumed.

For each category the script downloads the official movement archive and corresponding UPC description CSV from the University of Chicago Booth/Kilts Center source page. The source page states that movement files are weekly store–UPC records and that CSV versions include `PRICE_HEX` and `PROFIT_HEX` full-precision fields. The script preserves the original downloads and hashes each file.

## Time window

The reconstruction study analyzes Study 1 activity during January 1992 through December 1993. The manual's week calendar starts at 14 September 1989 for WEEK 1. Phase 6B derives week start as:

`week_start = 1989-09-14 + 7 × (WEEK - 1) days`

It filters the source rows to week starts between 1 January 1992 and 31 December 1993 inclusive. It does not infer experiment weeks from demand outcomes.

## Data preparation and audit rules

Movement field names are normalized to lowercase. The data manual documents:

- `store`, `upc`, `week`: store, product and sequential week identifiers.
- `move`: number of items sold.
- `price`: price of the scanned package/bundle.
- `qu`: number of items in the package/bundle.
- `profit`: gross profit cents per dollar of sales.
- `sale`: deal indicator (`B`, `C`, or `S`); missing does not prove absence of a promotion.
- `ok`: data-quality flag; `OK=1` is valid and `OK=0` is suspect/trash.

Unit price is calculated as `PRICE / QU`. Retailer sales dollars are calculated as `PRICE × MOVE / QU`. Source gross-profit dollars are calculated as `sales_dollars × PROFIT / 100`. The gross-profit field is not fully loaded contribution profit; it does not establish fulfilment, payment, service, returns or other operating costs.

Store activity screening uses all `OK=1` records with finite nonnegative movement and a known store-zone mapping, including `MOVE=0` rows whose price is missing. Price-support diagnostics use the subset with positive bundle quantity and positive finite unit price. This separation prevents zero-movement rows with absent prices from being dropped when calculating store inactivity. A missing store–UPC–week row is not filled or labelled zero.

The audit reports duplicate `STORE × UPC × WEEK` keys rather than deduplicating them. It also reports rows excluded by the OK flag, missing/nonpositive prices, negative/zero/missing movement, unmapped stores, unique stores, UPCs and weeks, and whether full-precision hexadecimal fields are available.

## Store-zone and price-support diagnostics

The committed `data/reference/dominicks_store_zones.csv` reference is transcribed from the Kilts Center data manual's store table. Store rows without a zone remain unmapped and are excluded from the mixture support calculations.

For each category:

1. Aggregate category movement by store-week.
2. Calculate each store's inactive share as the proportion of observed weeks in its zone during which category movement is zero.
3. Flag a store as activity-eligible when its inactive share is no greater than 15%.
4. Exclude zones with three or fewer observed stores from the mixture and price-coordinate screens.
5. For each retained zone-week-UPC, calculate the maximum-to-minimum observed unit-price ratio across stores.
6. Retain a zone-UPC price coordinate if its maximum between-store price spread exceeds 3% in at least one week.
7. Measure the observed-versus-expected store-week × eligible-UPC price-coordinate coverage. This establishes whether the resulting vector matrix is sufficiently complete for a faithful mixture-model implementation.

These calculations follow the sample restrictions and price-coordinate screen described in Abrams, Gui and Hortaçsu (2018). They are a reproducible support audit; the matrix coverage diagnostic quantifies sparsity but Phase 6B does not impute missing prices or fit the nonparametric mixture.

## Assignment reconstruction boundary

The original experiment roster is not supplied as an explicit variable in the movement-file schema. Phase 6B does not pretend otherwise. The next phase will use the published mixture-recovery procedure to estimate a three-component latent regime for store-week observations within each zone and category.

The three components will be ordered using the mean sum of demeaned product log-prices:

- Highest: Hi-Lo
- Middle: Control
- Lowest: EDLP

The demeaned price coordinate is the log unit price minus the zone × week × UPC mean log unit price. Classification confidence and sensitivity to UPC coordinate selection must be reported. The labels are reconstructed latent regimes, not original randomized assignment labels.

The source paper notes that nonparametric identification conditions for three-component mixtures are not fully established. Conditional independence of product price coordinates within a latent regime is a substantive assumption, not a fact guaranteed by the data. The recovered label must therefore be validated against the published experiment windows and documented aggregate price changes wherever possible.

## Data handling

Raw official source files are downloaded only within the GitHub Actions runner and stored in a private Backblaze B2 bucket under:

`raw/dominicks/phase6b/`

Compact aggregate JSON/CSV audit outputs are stored in private Neon Object Storage under:

`profitmath/dominicks/phase6b/`

The GitHub Actions artifact contains only aggregate audit files. Raw movement and UPC files are not committed to GitHub or attached to public workflow artifacts. The source describes the dataset as intended for academic research purposes; this project uses it for personal, non-commercial research and does not redistribute the raw source data.

## Decisions

Phase 6B may pass only if all four core category files and the exploratory Toothpastes files are acquired, schemas are checked, the zone reference joins, data-quality diagnostics complete, and raw/derived storage verifications succeed.

Phase 6B does not:

- recover store-week-category treatment labels;
- estimate price elasticity;
- infer an original assignment roster;
- infer missing transaction rows as zero demand;
- estimate customer contribution profit;
- join Dominick's to dunnhumby Complete Journey.

## Sources

- Kilts Center, Dominick's Scanner overview: https://kiltsdata.chicagobooth.edu/docs/datasets/dominicks-scanner/
- Kilts Center, Dominick's data files: https://kiltsdata.chicagobooth.edu/docs/datasets/dominicks-scanner/data-files/
- University of Chicago Booth, Dominick's download page: https://www.chicagobooth.edu/research/kilts/research-data/dominicks
- Kilts Center, Dominick's manual and codebook: https://www.chicagobooth.edu/research/kilts/research-data/-/media/enterprise/centers/kilts/datasets/dominicks-dataset/dominicks-manual-and-codebook_kiltscenter
- Abrams, E., Gui, G., & Hortaçsu, A. (2018). *Finding Exogenous Variation in Data*. https://arxiv.org/abs/1704.07787
- Benaglia, T., Chauveau, D., & Hunter, D. R. (2009). An EM-like algorithm for semi- and nonparametric estimation in multivariate mixtures. *Journal of Computational and Graphical Statistics*, 18(2), 505–526.
- Hoch, S. J., Drèze, X., & Purk, M. E. (1994). EDLP, Hi-Lo, and Margin Arithmetic. *Journal of Marketing*, 58(4), 16–27. https://doi.org/10.1177/002224299405800402
