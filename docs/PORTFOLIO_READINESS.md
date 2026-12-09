# Portfolio readiness and completion gates

This document distinguishes completed repository capabilities from research objectives. A phase is not complete merely because its data downloaded, its script ran, or its report was uploaded.

## Current readiness

| Capability | Evidence required for completion | Current state |
|---|---|---|
| Source integrity | Source identity, acquisition date, byte size, SHA-256, schema and license/use review | Implemented for current acquisition workflows; maintain manifests |
| Analytical contract | Documented row eligibility, key/grain checks and leakage-safe time boundaries | Implemented |
| Customer behaviour | Multiple chronological backtests, baseline comparison, stability and uncertainty | Phase 4B adds four rolling-origin purchase-day validation folds through 85% of ordered DAY indices; final 15% remains sealed |
| Monetary forecasting | Assumption diagnostics, temporal stability, baseline comparison and uncertainty | Phase 4B evaluates retailer receipts over four expanding windows; historical rate × customer mean is the cross-fold winner; final holdout remains sealed |
| Observational price response | Defensible variation, availability/promotion controls and identification strategy | Current Complete Journey price panel does not identify causal elasticity |
| Dominick's replication | Verified randomization unit, treatment roster/reconstruction, experiment calendar, balance and correct inference | Not approved; Phase 6A–6D source and descriptive timing diagnostics complete, but assignment and exact experiment dates remain unverified |
| Profit optimization | Valid incremental response or explicitly scenario-based response, costs, constraints, uncertainty and benchmark policies | Phase 7 scenario-based MILP built with benchmark policies and explicit assumptions; not causal ROI or actual profit |
| Stakeholder delivery | Clear dashboard, reproducible report, data dictionary and limitations | Not implemented |

## Required work

### 1. Stabilize source workflows

- Keep raw files immutable and verify hashes after acquisition and storage.
- Make SQL identifiers portable and avoid reserved words as unquoted aliases.
- Test both synthetic edge cases and official-source schemas.
- Record failed and successful workflow runs; do not describe a workflow as stable based on one pass.
- Keep raw source data private unless redistribution terms explicitly permit it.

### 2. Strengthen customer-model evaluation

Phase 4B has completed four expanding-window folds through 85% of the ordered DAY indices. Purchase-day BG/NBD achieved mean fold MAE 3.7566 versus 3.8803 for the historical-rate baseline. For retailer receipts, historical purchase rate × customer mean had mean fold MAE 150.2459 and was the best candidate available in all four folds. The BG/NBD × Gamma-Gamma candidate passed its fold-specific screen in only two folds and was not eligible for cross-fold selection.

The final 15% remains sealed. After the model and decision rule are frozen, run one final assessment on that untouched interval. Continue checking calibration, segment stability and bootstrap uncertainty. Explicitly identify that SALES_VALUE represents retailer receipts, not profit.

### 3. Gate the Dominick's experiment replication

Phase 6E documents the public Study 1 design: randomization at the store–category-pair level across the 86-store field experiment, Control/Hi-Lo/EDLP conditions, a 26-week pre-test baseline and tests lasting at least 16 weeks. Abrams et al. report 378 Cereals-RTE store-week observations and 352 correctly recovered labels (93%), but this is aggregate validation, not the original assignment roster. The exact cereal-RTE start/end weeks and full assignment panel remain unverified.

Phase 6D scans 26-week pre/16-week post relative-price windows as descriptive candidates, enforcing 80% observed-week coverage in both windows. Candidate weeks are not treated as experiment dates. The store-week index is composition-sensitive and the SALE-blank subset is not a verified no-promotion sample.

Before estimation, archive authoritative documentation and establish:

- the precise experiment and category;
- randomization unit and allocation mechanism;
- treatment/control definitions;
- treatment and baseline calendar weeks;
- store/category inclusion and exclusion rules;
- the method used to recover or verify assignment;
- whether price movement is an assignment proxy, treatment receipt, or realized outcome.

Then assess pre-treatment balance and attrition/missing-price patterns. Estimate intention-to-treat effects when assignment can be verified. Use inference at the randomization unit (for example, store-level randomization requires store-level or design-consistent inference). Report confidence intervals, randomization inference where feasible, and sensitivity to reconstruction choices. Do not infer assignment from outcomes alone and then call the result randomized.

### 4. Scenario-based profit allocation

Phase 7 supplies a transparent MILP scenario allocator with no-action, uniform-offer, high-value heuristic and optimized policies. In the completed run, the optimizer selected no offers under conservative, base and optimistic assumptions because the fixed-offer benchmarks were negative in all three cases. All response-uplift and cost values are illustrative assumptions; the output is not causal uplift or verified actual profit. Replace the assumptions with retailer-approved finance inputs and experimentally supported response estimates before operational use.

### 5. Calibrate and validate scenario economics

The simulator exists, but its assumption file is illustrative. Replace gross-margin, fulfilment/payment/service/returns, discount-funding, redemption, campaign-cost and response-uplift inputs with documented retailer evidence. Add sensitivity analysis, policy regret and decision stability before using the optimizer operationally.

Compare at least:
- no action;
- uniform offer;
- a simple value/risk heuristic;
- optimized allocation.

Respect budget, eligibility, contact-frequency and operational constraints. Report expected incremental contribution, spend, uncertainty and decision regret. If customer response is not causally identified, label outputs as scenarios, not causal ROI.

### 6. Release a stakeholder interface only after validation

The interface should show data provenance, model version, validation window, baseline comparisons, uncertainty, scenario assumptions and limitations. Provide downloadable aggregate results and a reproducible run identifier. Do not expose private raw data or secrets.

## Portfolio claims that are currently safe

- Built a reproducible retail data acquisition and quality-audit workflow with checksums and private object storage.
- Developed household purchase-day analytics and evaluated BG/NBD against historical-rate baselines over four expanding rolling-origin windows, with the final 15% sealed.
- Implemented four-fold retailer-receipt forecast evaluation; selected historical-rate × customer-mean as the cross-fold development baseline while distinguishing receipts from contribution profit.
- Built observational price-support and endogeneity diagnostics and withheld causal elasticity claims where identification was not established.
- Acquired and audited Dominick's source files, tested observed-price support, and screened candidate relative-price change windows; original treatment assignment, exact experiment dates and causal effects remain unverified.

## Claims to avoid until the relevant gates pass

- "Production-ready CLV" or "customer lifetime profit".
- "Causal price elasticity" from the current Complete Journey observational panel.
- "Randomized treatment effect" from inferred or unverified Dominick's labels.
- "Actual ROI" or "profit uplift" based only on assumed costs or observational associations.
- "Production-ready profit optimization" or actual profit uplift until the response model is experimentally supported, the operating-cost ledger is retailer-verified, and the decision policy passes an out-of-time assessment.
