# PROFITMATH AI

**Retail customer economics, experimental pricing research, and constrained profit decision science.**

PROFITMATH AI is a research-led data science project built around a practical question: **how can a retailer improve expected customer contribution profit without confusing prediction, association, causal effects, and simulated economics?**

The repository combines customer purchase modelling, data-quality engineering, price-support diagnostics, and a separate experimental-pricing research track using Dominick's scanner data. It is deliberately conservative: unsupported causal and profit claims remain blocked.

## What is implemented

| Workstream | Current evidence | Status |
|---|---|---|
| Complete Journey acquisition and integrity | Source archive, checksums, schema and data-quality audits | Implemented |
| Analytical data contract | Purpose-specific eligibility flags and Parquet views | Implemented |
| Customer behaviour | Household purchase-day cohorts and BG/NBD validation against simple baselines | Implemented; one validation window |
| Monetary customer value | Gamma-Gamma assumption screening and expected retailer-receipt forecasts | Implemented; rolling-origin validation outstanding |
| Observational price research | Transaction-level price candidates, support and endogeneity diagnostics | Feasibility only; no causal elasticity |
| Dominick's experimental pricing | Official source acquisition, mixture-feasibility diagnostics and descriptive price-history change-window scan | Source/price-history diagnostics implemented; original assignment and exact experiment dates unverified |
| Incremental contribution-profit optimization | Scenario-based MILP allocation with no-action, uniform and high-value heuristic benchmarks | Implemented as an assumption-driven simulator; response uplift and costs are not empirically identified |
| Stakeholder dashboard | No completed dashboard in this repository | Planned |

## Research tracks

### Track A — dunnhumby: The Complete Journey

Primary source: [dunnhumby — The Complete Journey](https://www.dunnhumby.com/source-files/).

This track supports household purchase behaviour, repeat-purchase modelling, monetary forecasting, descriptive retail analysis and carefully labelled scenario work. It does **not** provide a complete COGS, fulfilment, payment, service or returns ledger, and its campaign/coupon records do not establish randomized household treatment assignment.

### Track B — Dominick's Finer Foods scanner data

Source: [University of Chicago Booth Kilts Center](https://www.chicagobooth.edu/research/kilts/research-data).

This separate track investigates published randomized pricing experiments. Source acquisition and price-support audits are not themselves experimental replication. Treatment assignment, randomization unit, experiment dates and implementation must be independently verified before treatment effects are estimated or described as causal.

Do not merge the two datasets merely to create a larger table: they have different units, periods, designs and research questions.

## Architecture

```text
Source acquisition + SHA-256 manifests
                 |
        Immutable raw archives
                 |
       Schema / integrity / semantic audits
                 |
        Analytical data contracts
                 |
      +----------+-----------+
      |                      |
Customer behaviour     Price / experiment
and monetary models    identification research
      |                      |
      +----------+-----------+
                 |
      Validated evidence + uncertainty
                 |
     Scenario-based contribution economics
                 |
       Constrained decision optimization
                 |
          Stakeholder reporting
```

The final three stages are not yet complete. The architecture is a target workflow, not a claim that every box is implemented.

## Methodological guardrails

- `SALES_VALUE` is treated as retailer receipts, not verified customer-paid spend, gross margin or contribution profit.
- No complete operating-cost ledger is available. Any future profit output must label its cost inputs as explicit scenarios and show sensitivity.
- Coupon redemption is post-assignment behaviour, not randomized treatment.
- Observational price/quantity associations are not causal elasticity estimates.
- Quantity-weighted prices built from the same transactions as quantity are potentially simultaneous and mechanically coupled.
- Missing transaction rows are not automatically zero demand or proof of product unavailability.
- Sequential day/week indices are not calendar dates unless an authoritative source mapping is documented.
- Chronological development, validation and sealed holdout periods must remain separate.
- Report baselines, uncertainty, overlap, subgroup stability and sensitivity; do not promise arbitrary accuracy thresholds.

## Reproducibility and storage

GitHub Actions orchestrate acquisition, audit, tests and report generation. Raw source data and derived artifacts are stored in private Backblaze B2 and Neon Object Storage buckets; raw datasets are not committed to this repository. Reproduction of storage-backed workflows requires the repository secrets documented in the relevant workflow and phase documentation.

Never place secret values in code, issues, logs or artifacts. Review each source's terms before redistribution. Public outputs should contain only permitted aggregate diagnostics and derived research results.

## Start here

- [Research specification](docs/RESEARCH_SPEC.md)
- [EDA protocol](docs/EDA_PLAN.md)
- [Phase 4 — monetary customer value](docs/PHASE4_MONETARY_VALUE.md)
- [Phase 4B — rolling-origin validation](docs/PHASE4B_ROLLING_ORIGIN_VALIDATION.md)
- [Phase 5D — price-response feasibility](docs/PHASE5D_PRICE_RESPONSE_FEASIBILITY.md)
- [Phase 5E — transaction-level price identification](docs/PHASE5E_TRANSACTION_PRICE_IDENTIFICATION.md)
- [Phase 6A — Dominick's experiment feasibility](docs/PHASE6A_DOMINICKS_EXPERIMENTAL_FEASIBILITY.md)
- [Phase 6B — Dominick's source audit](docs/PHASE6B_DOMINICKS_SOURCE_AUDIT.md)
- [Phase 6C — mixture feasibility](docs/PHASE6C_DOMINICKS_MIXTURE_FEASIBILITY.md)
- [Phase 6D — price-history change windows](docs/PHASE6D_DOMINICKS_PRICE_HISTORY.md)
- [Phase 6E — public Study 1 evidence audit](docs/PHASE6E_DOMINICKS_STUDY1_EVIDENCE.md)
- [Phase 7 — scenario-based profit allocation](docs/PHASE7_SCENARIO_PROFIT_OPTIMIZER.md)
- [Portfolio readiness and completion gates](docs/PORTFOLIO_READINESS.md)

## Next completion gates

1. Verify the Dominick's experimental assignment mechanism and exact test-period calendar from authoritative documentation; Phase 6D candidate windows are descriptive leads only.
2. Add rolling-origin customer and monetary forecast evaluation.
3. Estimate and report an experimental effect only if assignment reconstruction and the inference design pass review.
4. Build a constrained profit simulator with explicit cost scenarios and compare it with no-action and simple heuristic baselines.
5. Publish reproducible aggregate results and a stakeholder-facing dashboard only after the analytical outputs are validated.

**Current positioning:** an active retail decision-science research project with implemented data engineering, customer modelling and identification diagnostics—not yet a completed profit optimization product.
