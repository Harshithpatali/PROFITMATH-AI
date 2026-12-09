# Phase 6A — Dominick's ready-to-eat cereal acquisition and price-history audit

## Why cereal

The Kilts Center manual defines the Dominick's `cer` category as ready-to-eat breakfast cereals; hot cereals are in the separate `oat` category. The manual reports 490 UPCs, 6,417,055 movement observations, and weeks 1–399. Study 1 in Hoch, Drèze and Purk (1994) includes Cereal-RTE among its 19 tested categories.

## Official files and access

This workflow downloads the official Kilts Center files:
- Movement: `wcer.zip` (CSV movement archive).
- UPC descriptors: `upccer.csv`.

Kilts describes these materials as available at no cost to academic researchers without subscription or registration, while limiting use to academic research. This is a personal research/learning project: use the official files for analysis, acknowledge the Kilts Center in any write-up, and do not redistribute the raw files publicly. The workflow stores raw files only in the project's private Backblaze B2 bucket, not in GitHub or public artifacts.

## File and calendar contract

The movement file is at STORE × UPC × WEEK grain and is expected to contain `STORE`, `UPC`, `WEEK`, `MOVE`, `PRICE`, `QU`, `PROFIT`, `SALE`, and `OK`.

The manual says sales dollars equal `PRICE * MOVE / QU`. `PROFIT` is gross margin as a percentage of sales, so dataset gross-profit dollars can be calculated as sales × PROFIT / 100. `OK=1` marks valid data and `OK=0` marks suspect data. SALE codes B/C/S mark recorded promotions, but a blank SALE does not prove no promotion occurred.

The manual's week decode maps week 1 to 1989-09-14–1989-09-20 and week 399 to 1997-05-01–1997-05-07. The workflow writes a 399-row calendar map from this documented sequence.

## Descriptive price-history screen

For each UPC × WEEK, calculate the cross-store median observed price using OK=1 rows. Divide each store's observed price by that UPC-week median, then take the median of those ratios within STORE × WEEK.

This is a descriptive screen, not a treatment assignment. Missing movement rows are not filled and are not interpreted as zero demand or product availability. The SALE-blank subset is shown separately but is not a verified non-promotion population.

## Experiment assignment and timing status

The paper documents randomized store assignment to pricing conditions separately within each category. It states that the Study 1 tests ran at least 16 weeks and uses the 26 weeks immediately before test initiation as baseline. The public movement-file field list does not contain an original randomized-treatment variable or assignment roster. The manual provides the general WEEK-to-calendar-date mapping, but not the category-specific experimental start/end week numbers.

Phase 6A therefore obtains the official files and screens price histories. It does not claim the original assignment roster or experiment window have been recovered. Any subsequent price-history reconstruction must be labelled inferred exposure until independently corroborated. Do not use sales outcomes to classify treatment.

## Outputs

- `phase6a_dominicks_cereal_source_audit.json` — source hashes, row/store/UPC/week coverage, quality counts, SALE coverage and experiment-evidence status.
- `phase6a_cereal_store_week_price_index.csv` — STORE × WEEK relative-price index.
- `phase6a_cereal_weekly_price_dispersion.csv` — weekly cross-store dispersion summary.
- `phase6a_cereal_week_decode.csv` — weekly date mapping.

Compact JSON is saved in private Neon Object Storage. Raw source files and CSV price-history outputs are saved in private Backblaze B2. No raw file is committed to GitHub or attached as a public artifact.

## References

- Kilts Center, Dominick's files: https://www.chicagobooth.edu/research/kilts/research-data/dominicks
- Kilts Center, Dominick's file organization: https://kiltsdata.chicagobooth.edu/docs/datasets/dominicks-scanner/data-files/
- Kilts Center, Dominick's manual: https://www.chicagobooth.edu/research/kilts/research-data/-/media/enterprise/centers/kilts/datasets/dominicks-dataset/dominicks-manual-and-codebook_kiltscenter
- Hoch, S. J., Drèze, X., & Purk, M. E. (1994). EDLP, Hi-Lo, and Margin Arithmetic. Journal of Marketing, 58(4), 16–27. https://doi.org/10.1177/002224299405800402
