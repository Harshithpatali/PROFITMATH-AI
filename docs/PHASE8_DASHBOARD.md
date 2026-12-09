# Phase 8 — Streamlit research dashboard

## Purpose

The Streamlit application in `app.py` is the public, aggregate-only interface for the forecasting and decision-support research. It deploys directly through Streamlit Community Cloud and does not require FastAPI or a separate application server.

The dashboard reads **ten published Phase 8 objects** from object storage: nine analytical aggregate outputs (including the category forecast) plus a reproducibility manifest. It also reads two Phase 4B development-only diagnostic files: rolling-origin calibration bins and forecast-error summaries.

The private optimization profiles are stored separately at `profitmath/complete-journey/phase8/private/optimization_inputs.csv.gz`. They contain only `forecast_receipts` and `segment`, no household identifiers, and are excluded from the public GitHub Actions artifact. A dedicated restricted read-only credential must be able to read this object as well as the aggregate/diagnostic files.

If published results or diagnostics are not configured, the app uses the committed aggregate backup where available. New category forecasts and interactive optimization require the updated analysis pipeline to have run successfully and published its outputs.

## Streamlit Cloud Secrets

In Streamlit Community Cloud, open the app's **Settings → Secrets** and add the four top-level object-storage credentials. A copyable placeholder is provided at `.streamlit/secrets.toml.example`.

```toml
AWS_ENDPOINT_URL_S3 = "https://<your-branch-storage-endpoint>"
AWS_ACCESS_KEY_ID = "YOUR_READ_ONLY_STORAGE_KEY_ID"
AWS_SECRET_ACCESS_KEY = "YOUR_READ_ONLY_STORAGE_SECRET"
AWS_REGION = "YOUR_BRANCH_REGION"
```

Use a credential with read-only access to:
- `profitmath/complete-journey/phase8/*`
- `profitmath/complete-journey/phase8/private/optimization_inputs.csv.gz`
- `profitmath/complete-journey/phase4b/phase4b_rolling_origin_calibration.csv`
- `profitmath/complete-journey/phase4b/phase4b_rolling_origin_uncertainty.csv`

Keep the write credential in GitHub Actions only. The Streamlit dashboard does not query PostgreSQL, so `NEON_DATABASE_URL` is not required. It also does not need Backblaze credentials.

Never commit a real `.streamlit/secrets.toml` file. The repository ignores it.

## Dashboard capabilities

- **Overview:** summary of forecast sales, holdout performance and analysis version/commit.
- **Forecast:** household purchase/receipt forecasts, frozen holdout comparison, rolling-origin calibration bins and historic residual uncertainty diagnostics.
- **Customer groups:** aggregate forecast-receipt terciles.
- **Products:** historical merchandise category/product rankings and category-level 107-index sales forecast. This is not an individual UPC or unit-demand forecast.
- **Optimization:** standard scenario comparison, uplift sensitivity and break-even analysis. When the restricted identifier-free forecast file is available, users can change scenario economics and rerun the MILP. Only aggregate totals and offer-depth counts are displayed.
- **Methodology:** plain-language definitions, validation protocol, experiment design and limitations.

## Interactive optimization and privacy

The dashboard re-solves the existing MILP against the previously generated positive-forecast profiles. Before use, it verifies the private object's SHA-256 checksum and row count against the published run manifest. It can change assumed response multiple, gross margin, incremental variable cost, redemption share, discount funding, campaign cost, budget share and contact cap.

The private input contains per-household forecast receipt amounts and forecast segments, but no household ID. It is still sensitive row-level data and is stored separately using restricted object-storage access. The dashboard does not display, download or export selected household rows or offer assignments. It does not execute campaigns or score entirely new incoming households.

## Forecast uncertainty interpretation

Calibration bins compare mean predicted and mean observed values across development-only rolling folds. Bootstrap intervals describe uncertainty around each fold's MAE. Residual percentiles describe historical validation errors; they are not guaranteed future prediction intervals for the 107-index horizon. The consumed final holdout is not reopened.

## Economics and experiment design

All response uplift, margin, variable costs, redemption, discount funding and campaign costs remain illustrative. The interactive controls are scenario-analysis inputs, not measured company economics.

The sample-size calculator requires a measured baseline standard deviation and a business-selected minimum detectable effect (MDE). The associated experiment plan proposes household-level randomization, a no-offer control and 5%, 10% and 15% offer arms, analyzed by intention-to-treat. No randomized campaign has been conducted and no causal treatment effect has been estimated.

See [Promotion Experiment Design](PROMOTION_EXPERIMENT_DESIGN.md) for the proposed protocol and assumptions required before a real pilot.

## Run locally

```bash
python -m venv .venv
python -m pip install -r requirements.txt
streamlit run app.py
```

For local object-storage testing, create an untracked `.streamlit/secrets.toml` using the same four keys.

## Reproducibility

The Phase 8 pipeline emits `phase8_run_manifest.json` with the source hash, code/config hashes, aggregate file hashes, private optimizer object hash/row count, analysis version, run ID and commit SHA. The rolling-origin pipeline emits `phase4b_run_manifest.json` similarly. The dashboard displays the Phase 8 analysis version, timestamp and short commit reference when the latest published package is available.

The new workflows are manually dispatchable. Phase 8 also runs when its model, assumptions, tests or relevant workflow code changes. Rolling-origin validation runs when its code/tests/docs change. Neither workflow reopens the sealed final holdout.

[Dashboard workflow checks](../.github/workflows/phase8-dashboard-check.yml) · [Phase 8 workflow](../.github/workflows/phase8-customer-profit-decisions.yml) · [Rolling-origin workflow](../.github/workflows/phase4b-rolling-origin.yml).
