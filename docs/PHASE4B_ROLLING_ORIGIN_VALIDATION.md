# Phase 4B — Expanding-window customer and monetary forecast validation

## Objective

Evaluate repeat purchase-day and retailer-receipt forecasts through four expanding-window backtests, then assess frozen model choices once on a final chronological holdout.

## Split design

The rolling workflow uses four expanding-window folds over ordered distinct DAY indices:

| Fold | Training share | Validation share |
|---|---:|---:|
| 1 | First 45% | Next 10% |
| 2 | First 55% | Next 10% |
| 3 | First 65% | Next 10% |
| 4 | First 75% | Next 10% |

The last rolling validation window ends at 85% of distinct DAY values. During model development, no customer-level outcomes from the final 15% were materialized.

Each fold re-aggregates one household purchase-day event, fits on that fold's expanding training history and evaluates the next non-overlapping interval. Customers first seen in validation are counted but remain outside the history-based scoreable cohort.

## Targets and baselines

1. **Purchase days:** BG/NBD expected purchase-days compared with historical purchase-day rate and zero.
2. **Retailer receipts:** historical purchase rate × customer mean day receipts, historical purchase rate × global mean, BG/NBD × global mean, and BG/NBD × Gamma-Gamma when the fold-specific frequency/monetary screen passes.

A household purchase-day is positive eligible SALES_VALUE summed across item lines and baskets on a given DAY. This is not gross margin, contribution profit or customer lifetime profit.

Gamma-Gamma is assessed separately within each fold. Passing the predeclared independence screen is necessary, not sufficient, for using the model.

## Rolling-origin results

The four-fold workflow completed successfully on the 2,595,732-row Phase 2E analytical contract.

| Target | Model | Folds | Mean fold MAE | Mean fold RMSE |
|---|---|---:|---:|---:|
| Purchase days | BG/NBD | 4 | 3.7566 | 5.6747 |
| Purchase days | Historical rate | 4 | 3.8803 | 5.8441 |
| Retailer receipts | Historical rate × customer mean | 4 | 150.2459 | 232.9109 |
| Retailer receipts | BG/NBD × global mean | 4 | 213.2862 | 332.3165 |
| Retailer receipts | Historical rate × global mean | 4 | 218.5837 | 336.9753 |
| Retailer receipts | BG/NBD × Gamma-Gamma | 2 | 143.1876 | 226.7764 |

BG/NBD had lower mean fold MAE than historical-rate for purchase days. Historical-rate × customer-mean was the best receipt candidate available in all four folds. Gamma-Gamma passed its fold-specific screen in only two folds and was excluded from cross-fold selection.

## Final holdout: completed once

The selected models and their configuration were frozen and evaluated once on the remaining 15% of DAY indices (604 development days; holdout DAY indices 605–711, 107 units).

| Target | Frozen model | Holdout MAE | Holdout RMSE | Holdout WAPE |
|---|---|---:|---:|---:|
| Purchase days | BG/NBD, penalizer 0.01 | 5.7337 | 8.5778 | 38.88% |
| Retailer receipts | Historical rate × customer mean | 234.3873 | 358.7355 | 41.42% |

On the 2,498-household scoreable cohort:
- BG/NBD purchase-day MAE was 0.1493 lower than historical rate; paired household-bootstrap 95% interval for the difference was [-0.2212, -0.0867].
- The selected receipt model's MAE was 103.8616 lower than historical rate × global mean and 96.8067 lower than BG/NBD × global mean; both paired intervals excluded zero.
- The selected receipt model underpredicted aggregate retailer receipts by 7.68%.
- Holdout receipt MAE was higher than rolling-development mean MAE (234.39 versus 150.25); this deterioration must remain visible in portfolio interpretation.

See [the full final holdout report](PHASE4B_FINAL_HOLDOUT_EVALUATION.md) and [the one-time workflow](../.github/workflows/phase4b-final-holdout.yml). The workflow's private write-once marker prevents another scoring run. Do not rerun or retune using this interval.

## Limitations

- SALES_VALUE is retailer receipts, not customer-paid spend, gross profit or contribution profit.
- Households without eligible development purchase history cannot be scored by this history-based design.
- Sequential DAY indices are not calendar dates.
- Four rolling folds and one final holdout are evidence for forecast performance, not lifetime value or profit.
- The final holdout has been consumed; any future model development must use newly acquired data or a separately governed future period, not re-open this holdout.

## Calibration and forecast uncertainty diagnostics

The rolling-origin workflow now also writes two aggregate-only diagnostic files using the same four development folds. The final 15% holdout is not used.

- `phase4b_rolling_origin_calibration.csv`: within each fold and model, sorts household forecasts into ten equal-count forecast bins and reports mean predicted versus mean observed outcomes.
- `phase4b_rolling_origin_uncertainty.csv`: reports fold MAE, a household-bootstrap 95% interval for MAE, signed residual percentiles (5th and 95th) and absolute-error tail percentiles.

These provide useful calibration and historical error-distribution diagnostics. They do **not** establish calibrated individual predictive intervals for the separate 107-index final horizon. The residual percentiles are not labelled as 90% or 95% predictive intervals. Calibration bins are aggregate summaries and are not individual customer exports.

The extra diagnostics are generated from the expanding-window validation forecasts before the final sealed holdout. The holdout remains consumed and must not be reopened.


## Output inventory and reproducibility manifest

The current rolling-origin run publishes five analytical outputs (summary, fold metrics, paired MAE differences, calibration bins and forecast-error uncertainty) plus `phase4b_run_manifest.json`. The manifest records the source Parquet hash, workflow run/commit, analysis version, code/test hashes and output hashes.

The new diagnostics are generated only from the four development folds. The write-once final holdout remains untouched.


## New calibration and error-distribution run results (2026-12-09)

The latest rolling-origin run completed all four expanding-window folds and published 260 calibration-bin rows and 26 fold/model uncertainty summaries. For the selected retailer-receipt baseline (historical purchase rate × customer mean daily receipts), the fold MAE and household-bootstrap 95% interval were:

| Fold | MAE | Bootstrap 95% interval |
|---|---:|---:|
| 1 | 149.14 | 142.26–155.80 |
| 2 | 143.74 | 136.97–150.88 |
| 3 | 155.78 | 148.83–163.33 |
| 4 | 152.32 | 146.30–159.17 |

The pooled calibration-bin summaries show that low and middle forecast bins tended to underpredict average receipts, while the highest bins were closer to or slightly above observed means. This is a group-level diagnostic, not proof of individual household calibration.

These intervals quantify uncertainty in fold MAE, not uncertainty around a particular household's next-107-index forecast. The final holdout remains sealed.
