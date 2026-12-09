# Phase 4B — Expanding-window customer and monetary forecast validation

## Objective

Extend the single Phase 3/4 chronological validation into four rolling-origin evaluations for repeat purchase days and retailer receipts. The goal is to test whether the candidate models and baselines are temporally stable before any final holdout is opened.

## Split design

The workflow uses four expanding-window folds over the ordered distinct DAY indices:

| Fold | Training share | Validation share |
|---|---:|---:|
| 1 | First 45% | Next 10% |
| 2 | First 55% | Next 10% |
| 3 | First 65% | Next 10% |
| 4 | First 75% | Next 10% |

The last validation window ends at 85% of distinct DAY values. The final 15% is sealed: only the ordered distinct DAY values are read to set boundaries; no customer identifiers, transactions, labels, predictions or metrics from that final interval are materialized.

Each fold re-aggregates one household purchase-day event, fits on that fold's expanding training history and evaluates the next non-overlapping interval. Customers first seen in validation are counted but remain outside the history-based scoreable cohort.

## Targets and baselines

1. **Purchase days:** compare BG/NBD expected purchase-days with the historical purchase-day rate and a zero baseline.
2. **Retailer receipts:** compare historical purchase rate × customer mean day receipts, historical purchase rate × global mean, BG/NBD × global mean, and BG/NBD × Gamma-Gamma when the same frequency/monetary independence gate passes.

A household purchase-day is positive eligible SALES_VALUE summed across all item lines and baskets on a given DAY. This is not gross margin, contribution profit or customer lifetime profit.

Gamma-Gamma is assessed separately within each fold. It is fitted only when the predeclared screen abs(Spearman rho) < 0.10 and a 95% customer-bootstrap interval containing zero passes. Passing this necessary screen does not prove all Gamma-Gamma assumptions.

## Evaluation and selection

For each fold and model, report MAE, RMSE, signed mean error, actual and predicted totals. Paired customer-bootstrap intervals report MAE differences against the historical-rate × customer-mean baseline. Rank retailer-receipt candidates by mean fold MAE only when the model is available in all four folds.

The best candidate from these rolling windows is a development selection only. The final 15% remains sealed for a single later assessment after model and policy freeze.

## Results from the completed run

The four-fold workflow completed successfully on the 2,595,732-row Phase 2E analytical contract. The final 15% remained sealed.

| Target | Model | Folds | Mean fold MAE | Mean fold RMSE |
|---|---|---:|---:|---:|
| Purchase days | BG/NBD | 4 | 3.7566 | 5.6747 |
| Purchase days | Historical rate | 4 | 3.8803 | 5.8441 |
| Retailer receipts | Historical rate × customer mean | 4 | 150.2459 | 232.9109 |
| Retailer receipts | BG/NBD × global mean | 4 | 213.2862 | 332.3165 |
| Retailer receipts | Historical rate × global mean | 4 | 218.5837 | 336.9753 |
| Retailer receipts | BG/NBD × Gamma-Gamma | 2 | 143.1876 | 226.7764 |

BG/NBD had lower mean fold MAE than the historical-rate baseline for purchase days. For retailer receipts, historical-rate × customer-mean was the best candidate available in all four folds. Gamma-Gamma passed its fold-specific screen in only two folds, so its lower two-fold mean is not comparable and it was excluded from overall selection.

These results select a development candidate only. They do not open the final holdout or establish lifetime profit.

## Outputs

- phase4b_rolling_origin_summary.json
- phase4b_rolling_origin_fold_metrics.csv
- phase4b_rolling_origin_mae_differences.csv

No household-level prediction file is produced. Aggregated results are uploaded to private Neon Object Storage and retained as a GitHub Actions artifact.

## Limitations

- SALES_VALUE is retailer receipts, not customer-paid spend, gross profit or contribution profit.
- Households without a positive eligible development purchase-day cannot be scored by this history-based design.
- Sequential DAY indices are not calendar dates.
- Rolling-origin evaluation is necessary but does not replace a final sealed holdout evaluation.
