# PROFITMATH AI

**Mathematical Intelligence for Customer Profitability & Revenue Optimization**

Research-grade retail decision science combining probabilistic customer valuation, econometrics, causal inference, and constrained profit optimization.

## Research objective

Maximize expected incremental customer contribution profit under transparent cost assumptions and operational constraints. The project distinguishes observed sales, estimated causal effects, and scenario-based contribution profit.

## Dataset

Primary dataset: [dunnhumby — The Complete Journey](https://www.dunnhumby.com/source-files/).

Download the official dataset and review its current usage terms. Raw dataset files are not committed to this repository. The Phase 1 Kaggle workflow (when configured) stores the downloaded archive locally in the runner, validates it, and publishes the approved archive to private Cloudflare R2.

## Research engines

1. **Customer Value:** purchase-frequency models, monetary value, retention and survival analysis.
2. **Demand & Causal Economics:** price elasticity, panel econometrics, campaign effects and heterogeneous treatment effects where identification is defensible.
3. **Profit Optimization:** constrained discount and marketing-budget allocation under contribution-margin scenarios.

## Repository status

Phase 1: dataset acquisition and research design. Model development starts only after data quality, table relationships, variable definitions and chronological evaluation design are reviewed.

## Backblaze B2 object storage

Backblaze B2 is the sole object-storage destination for this project.

- Bucket: set via the `BACKBLAZE_B2_BUCKET_NAME` GitHub secret
- Access: private
- API: S3-compatible
- Object prefix: `raw/complete-journey/phase1/`

Create a private B2 bucket and a standard application key restricted to that bucket with upload/write and read access for upload verification. Use the bucket's S3 endpoint and region. Do not use the master application key.

## GitHub Actions secrets

Configure the following repository secrets before running the acquisition workflow:

| Secret | Purpose |
|---|---|
| `KAGGLE_USERNAME` | Kaggle account username |
| `KAGGLE_KEY` | Kaggle API key |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare account ID |
| `CLOUDFLARE_R2_ACCESS_KEY_ID` | R2 S3-compatible access key ID |
| `CLOUDFLARE_R2_SECRET_ACCESS_KEY` | R2 S3-compatible secret access key |
| `CLOUDFLARE_R2_ENDPOINT` | `https://<account-id>.r2.cloudflarestorage.com` |

Create an R2 API token limited to this bucket with object read/write permissions. Do not use the general Cloudflare account API token for S3 uploads.

## Research guardrails

- Transaction sales value is not automatically net customer-paid revenue or retailer contribution profit.
- Complete Journey does not contain a complete COGS, fulfilment, payment, service or returns ledger; contribution profit requires explicit scenario assumptions.
- Campaign assignment and coupon redemption are observational, not randomized. Redemption is a post-assignment behaviour and must not be treated as randomized treatment.
- Time is represented by sequential day/week indices; do not invent calendar dates.
- Use chronological train/validation/final holdout splits and prevent future-information leakage.
- Report uncertainty and baseline comparisons. Do not promise arbitrary accuracy thresholds.

## Phase 1

See [docs/RESEARCH_SPEC.md](docs/RESEARCH_SPEC.md) and [scripts/audit_dataset.py](scripts/audit_dataset.py).

## Backblaze B2 configuration\n\nThe Phase 1 workflow uploads the acquired archive, checksum and audit JSON only to Backblaze B2. The upload is mandatory: the workflow fails if any B2 secret is missing or an object-size verification fails.\n