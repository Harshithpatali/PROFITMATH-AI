# Phase 8 — Streamlit research dashboard

## Purpose

The Streamlit application in app.py is the public, aggregate-only research interface for Phase 4B and Phase 8. It is designed to deploy directly from this repository to Streamlit Community Cloud. It does not require FastAPI, a separate backend service or a frontend build step.

The default data source is **Neon Object Storage**. The app reads the eight published Phase 8 aggregate objects from the same bucket and prefix used by the Phase 8 GitHub Actions workflow:

- Bucket: profitmath-ai-backup
- Prefix: profitmath/complete-journey/phase8/

It reads only these named aggregate files: phase8_summary.json, customer segment summary, product/category intelligence, top products, scenario-policy comparison, decision stability, uplift sensitivity and break-even uplift. The Phase 4B holdout summary is read from the committed aggregate snapshot. No household-level PostgreSQL tables, household identifiers, individual predictions or offer assignments are read.

If Neon credentials are not configured or storage is temporarily unavailable, the app falls back to the committed aggregate snapshot at data/reference/phase8_dashboard_snapshot.json.

## Streamlit Cloud Secrets

In Streamlit Community Cloud, open the app's **Settings → Secrets** and add the four top-level Neon Object Storage variables below. A copyable placeholder file is provided at .streamlit/secrets.toml.example.

```toml
AWS_ENDPOINT_URL_S3 = "https://<your-branch-storage-endpoint>"
AWS_ACCESS_KEY_ID = "nak_live_REPLACE_ME"
AWS_SECRET_ACCESS_KEY = "nsk_live_REPLACE_ME"
AWS_REGION = "us-east-2"
```

Use the exact S3 endpoint and region shown by Neon Console → Connect → Storage. The endpoint and credentials must belong to the **same Neon branch** that contains the profitmath-ai-backup bucket and Phase 8 objects.

### Credential scope

Create a separate Neon Object Storage credential for Streamlit with **storage:read only**. Do not reuse the GitHub Actions upload credential if it has storage:write. Keep the write credential in GitHub repository secrets for the workflow; place the read-only credential in Streamlit Cloud secrets. The four names are AWS-compatible names for Neon Object Storage credentials; they are not Amazon AWS account credentials.

The dashboard does not currently query Neon PostgreSQL, so NEON_DATABASE_URL is not required by this release. The BACKBLAZE_B2_* variables are also not required by this Streamlit dashboard; they remain available to the separate workflows that use Backblaze storage.

Never commit the real .streamlit/secrets.toml file. The repository ignores it.

## Deploy to Streamlit Community Cloud

1. Push the repository to GitHub (the app entry point is app.py).
2. In Streamlit Community Cloud, choose **New app**, select Harshithpatali/PROFITMATH-AI, branch main, and main file path app.py.
3. Open **Advanced settings → Secrets** and paste the four Neon values from the placeholder example, replacing every value with the correct values from Neon.
4. Deploy. The sidebar should show **Connected · aggregate results loaded** when the Neon object reads succeed.
5. Use **Refresh published results** after a new Phase 8 workflow publishes a newer set of aggregate objects. The app caches reads for up to ten minutes.

If the connection fails, the app displays the committed snapshot rather than failing to start. Check the endpoint, region, same-branch credential, storage:read scope, bucket name and object prefix.

## Run locally

```bash
python -m venv .venv
# Activate the virtual environment for your operating system.
python -m pip install -r requirements.txt
streamlit run app.py
```

For local Neon testing, create an untracked .streamlit/secrets.toml using the same four keys. Do not place real credentials in .streamlit/secrets.toml.example.

## Dashboard sections

- **Overview:** frozen holdout metrics, cohort size and forecast limitations.
- **Customer intelligence:** aggregate forecast-receipt terciles; no customer-level information.
- **Product intelligence:** classified-merchandise category and product receipt rankings.
- **Decision engine:** policy comparisons, constraints, uplift sensitivity and break-even multipliers.
- **Methodology:** data lineage, temporal protocol, interpretation boundaries and governance.

## Interpretation notice

- SALES_VALUE is retailer receipts, not customer spend, margin or profit.
- The selected receipt model materially underpredicted final-holdout receipts and has substantial household-level error.
- Promotion response, redemption, gross margin, variable costs, discount funding and campaign cost are illustrative assumptions.
- A positive sensitivity figure is scenario contribution under the selected assumptions, not observed or causal company profit.
- The standard conservative/base/optimistic scenarios select no offers; an empty optimized set is not represented as perfect decision stability.

## Validation

The dashboard workflow compiles app.py, validates the aggregate snapshot for required fields and absence of household-level identifiers, then launches the app with Streamlit's AppTest harness.

[Dashboard CI workflow](../.github/workflows/phase8-dashboard-check.yml) · [previous successful dashboard smoke test](https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48299151250).


## Plain-language stakeholder experience

The dashboard is organised around business questions rather than statistical terminology:

- **At a glance:** the main findings and plain-English forecast accuracy explanations.
- **Customer groups:** explains that the highest forecast-sales group accounts for a share of predicted retailer receipts, not customer count or profit. The groups are forecast-receipt terciles among positive-forecast households.
- **Products:** ranks recorded merchandise sales and explains the distinction between sales and product profit.
- **Promotions:** compares illustrative promotion strategies, explains why the optimiser may recommend no action, and labels uplift multipliers as assumptions rather than measured customer response.
- **How it works:** expandable explanations define the statistical and optimisation steps without requiring stakeholders to know the technical terms.

The interface does not change the model, training data, selected thresholds or evaluation results. It changes only how the existing evidence is presented.
