# Phase 8 — Stakeholder research dashboard

## Purpose

The Streamlit application in \`app.py\` provides a portfolio-facing research interface for the completed Phase 4B and Phase 8 aggregate analyses. It is not a live scoring service, customer campaign execution tool, profit ledger or production decision cockpit.

## Run locally

From the repository root:

\`\`\`bash
python -m venv .venv
# Activate the virtual environment for your operating system.
python -m pip install -r requirements.txt
streamlit run app.py
\`\`\`

The default view reads \`data/reference/phase8_dashboard_snapshot.json\`. This file contains only aggregate metrics, segment totals and ranked product/category summaries. It does not contain household identifiers, individual customer scores or customer offer assignments.

## Refreshing data

The sidebar accepts a ZIP downloaded from the Phase 8 GitHub Actions artifact. The uploaded artifact must contain exactly the eight documented aggregate Phase 8 output files. The dashboard reads only aggregate output files and does not connect to private Neon Object Storage or fetch raw data.

[Phase 8 workflow](https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48297719302) · [Phase 8 aggregate artifact](https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48297719302/artifacts/16280688622).

The application continues to use the frozen Phase 4B holdout results embedded in the aggregate snapshot. It does not rerun or reopen the final holdout.

## Dashboard sections

- **Overview:** frozen holdout forecast metrics, cohort counts and receipt-forecast limitation.
- **Customer intelligence:** aggregate forecast-receipt terciles. It never reveals customer-level scores.
- **Product intelligence:** classified-merchandise category and SKU receipt rankings. Gasoline/fuel and miscellaneous-sale classes are excluded from merchandise rankings; SKU quantities are not compared across products.
- **Decision engine:** no-action, random, forecast-value, RFM and MILP policies, plus uplift sensitivity and break-even multipliers.
- **Methodology:** source provenance, development cutoff, forecast horizon and interpretation restrictions.

## Interpretation notice

- \`SALES_VALUE\` is retailer receipts, not customer spend, margin or profit.
- The selected receipt model materially underpredicted final-holdout receipts and has substantial household-level error.
- Promotion response, redemption, gross margin, variable costs, discount funding and campaign cost are illustrative assumptions.
- A positive figure in the sensitivity chart is scenario contribution under the selected assumptions, not observed or causal company profit.
- The standard conservative/base/optimistic scenarios select no offers; an empty optimized set is not represented as perfect decision stability.

## Validation

The dashboard workflow compiles \`app.py\`, validates the aggregate snapshot for required fields and absence of household-level identifiers, then launches the app with Streamlit's \`AppTest\` harness.

[Dashboard CI workflow](../.github/workflows/phase8-dashboard-check.yml) · [successful dashboard smoke test, run 48299151250](https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48299151250).

The current test environment pins PyArrow 17.0.0 with NumPy 1.26.4, matching the project modelling workflow's NumPy constraint.