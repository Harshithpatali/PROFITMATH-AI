# PROFITMATH AI

**Mathematical Intelligence for Customer Profitability & Revenue Optimization**

A research-oriented retail decision-science project combining customer analytics, econometrics, causal inference and constrained profit optimization. The project deliberately separates observed behaviour, causal claims and scenario-based contribution profit.

## Research objective

Develop defensible evidence and decision methods to improve expected customer contribution profit under explicit cost assumptions and operational constraints.

## Dataset

Primary source: [dunnhumby — The Complete Journey](https://www.dunnhumby.com/source-files/).

The Phase 1 acquisition workflow obtained the eight expected CSV tables from the configured Kaggle mirror, performed a structural audit, generated a SHA-256 checksum and uploaded the archive to a **private Backblaze B2 bucket**. Raw files are not committed to this repository. Review the official dataset usage terms before redistribution. Phase 3 derived reports are stored in a private **Neon Object Storage** bucket; Backblaze B2 remains the source/archive store.

## Current project status

- **Phase 1 — Acquisition and structural audit:** completed. Eight expected tables were present.
- **Phase 2 — Deep audit and EDA:** completed; reports stored in private B2.\n- **Phase 2B — Global integrity investigation:** completed; duplicate keys and transaction anomalies quantified without modifying raw data.\n- **Phase 2C — Semantic validation:** completed; repeated promotional keys classified, transaction anomalies contextualized, and financial field definitions documented.\n- **Phase 2D — Source-level semantic investigation:** implemented; investigating conflict concentration and quantity semantics before modelling.\n- **Phase 2E — Analytical data contract:** implemented; creates purpose-specific row eligibility flags and Parquet views without modifying raw data. Customer receipts are kept distinct from CLV/profit, unit demand is restricted to within-product analysis, and promotion exposure remains blocked pending conflict and time-key resolution.
- **Phase 3 — Customer behaviour and BG/NBD baseline:** completed; descriptive household purchase-day patterns, 28-day index-based cohorts and a development-fit/validation-evaluated BG/NBD model. The final chronological holdout remains sealed; outputs describe retailer receipts and repeat purchasing, not lifetime profit.
- **Phase 4 — Monetary customer value:** implemented; household purchase-day monetary observations, Gamma-Gamma assumption screening, zero-frequency handling, expected future retailer-receipt forecasts and validation baselines. The final chronological holdout remains sealed; no contribution-profit scenario is produced without documented cost assumptions.
- **Causal, price-response and profit modelling:** not started; promotion exposure remains blocked and contribution profit requires defensible cost assumptions.

## Research engines (planned)

1. **Customer value:** recency/frequency/monetary diagnostics, probabilistic repeat-purchase models and survival analysis where assumptions are supported.
2. **Demand and price response:** product-store-week panel construction, price/promotion diagnostics and panel econometrics.
3. **Campaign response:** assignment, coupon availability, redemption, display and mailer exposure kept distinct; observational identification diagnostics before any causal interpretation.
4. **Profit optimization:** constrained allocation under transparent contribution-margin and campaign-cost scenarios.

## Storage

Backblaze B2 stores raw/source archives and earlier audit reports. Neon Object Storage stores derived Phase 3 customer-behaviour and Phase 4 monetary-value results.

- Private bucket name is supplied through `BACKBLAZE_B2_BUCKET_NAME`.
- Phase 1 raw archive prefix: `raw/complete-journey/phase1/`.
- Phase 2 EDA report prefix: `reports/complete-journey/phase2-eda/`.
- Use a standard application key restricted to the bucket with read/write access. Do not use the master application key.
- Neon Phase 3 output bucket: `profitmath-ai-backup` (private).
- Neon Phase 3 output prefix: `profitmath/complete-journey/phase3/`.
- Neon Phase 4 output prefix: `profitmath/complete-journey/phase4/`.
- GitHub Actions secrets for Neon S3-compatible storage: `AWS_ENDPOINT_URL_S3`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`.

## GitHub Actions secrets

- `KAGGLE_USERNAME`
- `KAGGLE_KEY`
- `BACKBLAZE_B2_KEY_ID`
- `BACKBLAZE_B2_APPLICATION_KEY`
- `BACKBLAZE_B2_ENDPOINT`
- `BACKBLAZE_B2_REGION`
- `BACKBLAZE_B2_BUCKET_NAME`

Never commit or paste secret values into issues, logs or source files.

## Phase 2: deep audit and EDA

Run [Phase 2 — Deep data audit and exploratory analysis](.github/workflows/phase2-eda.yml) from the Actions tab. It downloads the Phase 1 archive from private B2, verifies its SHA-256 checksum, extracts the data, runs the chunked analysis, and uploads reports to B2 and as a 30-day GitHub Actions artifact.

The EDA outputs include:
- file hashes, sizes, row counts, columns and missingness for dimension tables;
- key uniqueness and duplicate mapping diagnostics;
- transaction numeric ranges, zero/negative counts and sampled quantiles;
- transaction counts by day, week, household, store and product;
- product taxonomy and demographic distributions;
- campaign/coupon/redemption mapping checks;
- chunked profiling of the large product-store-week causal-data panel;
- diagnostic plots and a machine-readable `eda_summary.json`.

The script does not drop, deduplicate or overwrite source records. Chunk-local duplicate checks are explicitly labelled and do not certify global uniqueness.

## Research guardrails

- Transaction `SALES_VALUE` is not automatically net customer-paid revenue or retailer contribution profit.
- The dataset has no complete COGS, fulfilment, payment, service or returns ledger; profit results require clearly labelled scenario assumptions.
- Campaign assignment and coupon receipt are observational, not randomized. Coupon redemption is a post-assignment behaviour, not randomized treatment.
- TypeA coupon targeting uses prior purchase behaviour; household-level coupon allocation is not fully observable.
- Time is represented by sequential day/week indices. Do not invent calendar dates.
- Demographics cover only a subset of households.
- Use chronological train/validation/final holdout splits and prevent future-information leakage.
- Report uncertainty, baselines, overlap and sensitivity. Do not promise arbitrary accuracy thresholds.

## Research specification

See [docs/RESEARCH_SPEC.md](docs/RESEARCH_SPEC.md) and [docs/EDA_PLAN.md](docs/EDA_PLAN.md).


## Phase 4 — monetary customer value

See [docs/PHASE4_MONETARY_VALUE.md](docs/PHASE4_MONETARY_VALUE.md). Run [Phase 4 — Monetary Customer Value and Expected Retailer Receipts](.github/workflows/phase4-monetary-value.yml) from GitHub Actions. It downloads the immutable Phase 2E analytical contract from private B2, builds development-only BG/NBD and conditional Gamma-Gamma candidate forecasts, compares monetary baselines on the next chronological validation window, and uploads derived outputs to private Neon Object Storage. `SALES_VALUE` remains retailer receipts—not verified customer-paid spend or profit. The final chronological holdout is not queried for customer-level data.

## Phase 5D — price-response feasibility

See [Phase 5D — Price-response feasibility and identification diagnostics](docs/PHASE5D_PRICE_RESPONSE_FEASIBILITY.md). The study quantifies within-product-store price support and descriptive price/quantity associations while explicitly assessing simultaneity, endogenous purchase-day selection, omitted availability and promotion controls, and the absence of a credible instrument or randomized price variation. The available quantity-weighted daily price candidates are jointly constructed with same-day quantities. No causal elasticity is estimated and all price, zero-demand and promotion gates remain closed. The final chronological 15% remains sealed.


## Phase 5E — transaction-level price reconstruction and identification evidence

See [Phase 5E — Transaction-level price reconstruction and identification evidence](docs/PHASE5E_TRANSACTION_PRICE_IDENTIFICATION.md). The workflow reconstructs both documented price candidates from raw transaction lines using the Phase 2E classified-merchandise eligibility rule, tests whether product-store-day weighted averages conceal within-day price dispersion, and requires exact product-store pair-count parity with Phase 5D at the same chronological cutoff. It inventories Dominick's, NIQ RMS and FreshRetailNet-50K as separate external research paths. This phase does not select a price formula, infer household loyalty status, join an external dataset, or estimate causal elasticity. Price, zero-demand and promotion gates remain closed. The final chronological 15% remains sealed.

- Phase 5E JSON: private Neon Object Storage prefix `profitmath/complete-journey/phase5e/`.
- Phase 5E product-store transaction price support: private Backblaze B2 prefix `derived/complete-journey/phase5e/`.


## Phase 6A — Dominick's experimental pricing feasibility

See [Phase 6A — Dominick's experimental pricing feasibility and replication protocol](docs/PHASE6A_DOMINICKS_EXPERIMENTAL_FEASIBILITY.md). The published literature documents two randomized EDLP/Hi-Lo field studies: Study 1 randomized stores within category; Study 2 randomized all 86 stores into 29 EDLP, 29 control and 28 Hi-Lo stores. The public movement-file schema does not contain an explicit original treatment-assignment roster. The project proceeds as personal, non-commercial research using the published mixture-recovery method; raw data stay in private storage and are not redistributed. No causal model is approved by this feasibility phase.


## Phase 6B — Dominick's source acquisition and support audit

See [Phase 6B — Dominick's source acquisition and price-support audit](docs/PHASE6B_DOMINICKS_SOURCE_AUDIT.md). The workflow downloads official Dominick's movement and UPC files for four core literature-benchmarked categories—Analgesics, Cereals-RTE, Snack Crackers and Soft Drinks—and an exploratory Toothpastes category. Abrams, Gui and Hortaçsu (2018), Table 2, report within-experiment-period recovery accuracy of 98%, 93%, 99% and 63% for the four core categories, respectively; these are the authors' published results, not PROFITMATH AI metrics. The audit applies the 1992–1993 window, validates `OK` flags and store-zone mappings, and checks store activity and the paper's greater-than-3% price-coordinate screen. Raw source files are stored privately in Backblaze B2; aggregate audit outputs are stored in private Neon Object Storage. Phase 6B does not yet reconstruct treatment labels or estimate elasticity.


## Phase 6C — three-component mixture feasibility

See [Phase 6C — Dominick's mixture feasibility and outcome-related price missingness](docs/PHASE6C_DOMINICKS_MIXTURE_FEASIBILITY.md). The screen builds zone-week-UPC demeaned log-price coordinates for the four core categories used in the 2018 recovery study, ranks coordinates by observed price coverage, and reports complete-case support for top 4–20 coordinate vectors. It also quantifies valid-price availability separately for zero-movement and positive-movement rows. No missing price is imputed, and no treatment-regime labels or causal price effects are estimated. All mixture and causal gates remain closed pending a defensible treatment of outcome-related missing prices and the mixture's conditional-independence/identification assumptions. Compact JSON is stored in Neon; raw sources and CSV diagnostics are stored privately in Backblaze B2.
