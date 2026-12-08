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

## R2 artifact storage

- Bucket: `profitmath-ai-data`
- Region hint: APAC
- Storage class: Standard
- Access: private

Suggested object layout:

```text
raw/complete-journey/
processed/phase1/
manifests/
reports/
models/
```

Do not make raw data public or commit API credentials.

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

## Optional Backblaze B2 backup

The Phase 1 workflow can also back up the same acquisition artifacts to Backblaze B2 using its S3-Compatible API. This is optional: R2 remains the primary destination, and the B2 step is skipped when its secrets are absent.

Create a **private** B2 bucket in the Backblaze console, then create a standard application key restricted to that bucket with file upload/write access. For S3-compatible SDK integrations, Backblaze documents enabling `listAllBucketNames` for bucket-restricted keys where required by the SDK. Never use the master application key.

Add these repository Actions secrets:

| Secret | Value |
|---|---|
| `BACKBLAZE_B2_KEY_ID` | Standard application key ID |
| `BACKBLAZE_B2_APPLICATION_KEY` | Standard application key secret (shown once) |
| `BACKBLAZE_B2_ENDPOINT` | Bucket region endpoint, e.g. `https://s3.us-west-004.backblazeb2.com` |
| `BACKBLAZE_B2_REGION` | Region code from the bucket endpoint, e.g. `us-west-004` |
| `BACKBLAZE_B2_BUCKET_NAME` | Exact private bucket name |

The workflow uploads the archive, checksum and audit JSON to `raw/complete-journey/phase1/` and verifies object sizes with HEAD requests. B2 is a second copy, not a substitute for verifying dataset licensing and the primary R2 upload.
