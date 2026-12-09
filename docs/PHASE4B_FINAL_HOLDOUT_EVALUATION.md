# Phase 4B — Final Sealed Holdout Evaluation

## Purpose and execution

This phase performed the pre-registered, out-of-time assessment of the frozen Phase 4B forecast selections. It was not another model-selection exercise. The final 15% of ordered \`DAY\` values was evaluated exactly once on 2026-12-09.

- Workflow: [run 48296003418](https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48296003418)
- Aggregate artifact: [Phase 4B final holdout outputs](https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48296003418/artifacts/16280037020)
- Freeze commit: \`4faa968ddf40931c0e32cdcd56bd7456302fcb38\`
- The private Neon Object Storage write-once marker was created before holdout outcome rows were queried. Further attempts must stop at the marker and must not rescore the interval.

## Frozen development decisions

The freeze file is \`data/reference/phase4b_holdout_freeze.json\`. It pins the Phase 2E contract artifact, its SHA-256, the chronological boundary and selected model definitions.

| Forecast target | Frozen selection | Four-fold development mean MAE | Comparator(s) |
|---|---|---:|---|
| Household purchase days | BG/NBD, penalizer 0.01 | 3.7535 | Historical purchase rate: 3.8803 |
| Household retailer receipts | Historical rate × customer mean daily receipts | 150.2459 | Historical rate × global mean; BG/NBD × global mean |

Gamma-Gamma was screened in only two folds and was not eligible for cross-fold selection. No model threshold is used because both targets are regression forecasts.

## One-time temporal split and cohort

The frozen Phase 2E source contains 2,595,732 transaction rows and 711 distinct ordered \`DAY\` values. The split is by count of distinct day indices:

- Development history: first 604 day values, through \`DAY = 604\` (85%).
- Final holdout: remaining 107 day values, \`DAY = 605\` through \`DAY = 711\` (15%).
- Forecast horizon: 107 sequential DAY-index units.
- Scoreable development cohort: 2,498 households with eligible positive retailer-receipt history and \`T > 0\`.
- Two households first appearing in the holdout had no development history and were counted but not scored.

Actual outcomes were aggregated over the holdout interval. Future zero-purchase outcomes for known development households were retained as zero. Household identifiers and customer-level predictions were never exported.

## Final holdout results

### Purchase-day forecasts

| Model | MAE | RMSE | WAPE | Predicted total | Actual total |
|---|---:|---:|---:|---:|---:|
| **BG/NBD (frozen selection)** | **5.7337** | **8.5778** | **38.88%** | 36,260.95 | 36,836 |
| Historical rate | 5.8829 | 8.8140 | 39.89% | 36,984.76 | 36,836 |
| Zero forecast | 14.7462 | 20.2902 | 100.00% | 0.00 | 36,836 |

BG/NBD's selected-model household-bootstrap 95% MAE interval was [5.4747, 5.9706]. Its paired MAE difference versus historical rate was -0.1493 purchase days, with a paired bootstrap 95% interval of [-0.2212, -0.0867]. The interval is below zero, supporting a modest out-of-time improvement over the historical-rate comparator on this cohort.

### Retailer-receipt forecasts

| Model | MAE | RMSE | WAPE | Predicted total | Actual total |
|---|---:|---:|---:|---:|---:|
| **Historical rate × customer mean (frozen selection)** | **234.3873** | **358.7355** | **41.42%** | 1,305,040.93 | 1,413,644.39 |
| Historical rate × global mean | 338.2489 | 520.2306 | 59.77% | 1,319,161.08 | 1,413,644.39 |
| BG/NBD × global mean | 331.1940 | 514.2905 | 58.52% | 1,293,344.58 | 1,413,644.39 |

The selected receipt model's household-bootstrap 95% MAE interval was [223.8811, 245.0183]. Its paired MAE difference versus historical rate × global mean was -103.8616, with a 95% interval of [-115.4390, -92.2793]. Versus BG/NBD × global mean, the difference was -96.8067, with a 95% interval of [-109.0275, -85.1054].

The selected forecast underpredicted aggregate retailer receipts by 7.68%. Its holdout MAE (234.39) was materially higher than its four-fold development mean MAE (150.25). This degradation is an important limitation, not something to hide. The simple customer-specific historical monetary baseline nevertheless remained clearly better than the two declared global-mean receipt alternatives on this holdout.

### Cohort stability

The dominant development-frequency segment contained 2,478 of 2,498 households (three or more purchase days in development). In this segment, BG/NBD purchase-day MAE was 5.7646 and selected receipt MAE was 235.6464. The two smaller frequency segments contained only 9 and 11 households; their metrics are too unstable for substantive conclusions.

## Interpretation

The final out-of-time assessment supports retaining the frozen models as portfolio forecasting baselines:

- BG/NBD modestly improved purchase-day MAE over historical rate (about 2.5% relative MAE improvement on the holdout).
- Customer-specific historical average receipts materially outperformed the global-mean receipt alternatives.
- The receipt model still has substantial household-level error and underpredicts aggregate receipts by 7.68%.
- These are 107 DAY-index forecasts, not a verified lifetime horizon.

\`SALES_VALUE\` is retailer receipts. It is not COGS-adjusted gross margin, contribution profit, customer lifetime profit or incremental campaign revenue. This evaluation does not validate Phase 7's scenario assumptions and does not establish causal promotion uplift.

## One-time execution guard

The workflow uses a private Neon Object Storage marker at:

\`profitmath/complete-journey/phase4b-final-holdout/HOLDOUT_CONSUMED.json\`

The marker was written and verified immediately before the holdout evaluator read outcome rows. The workflow refuses to proceed when the marker already exists. The holdout is now consumed; do not rerun this evaluation or use its results for model tuning.

## Status

**Completed once.** Frozen model choices have been assessed on the final chronological 15%. Retain the models as development evidence, while carrying forward the holdout error and cohort limitations into Phase 8 and portfolio claims.