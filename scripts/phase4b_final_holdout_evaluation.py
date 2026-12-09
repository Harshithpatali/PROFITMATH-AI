#!/usr/bin/env python3
"""One-time final 15% holdout evaluation for frozen Phase 4B forecasts.

Only aggregate outputs are written. Household-level rows and predictions remain
in memory and are never exported.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import hyp2f1


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def make_holdout_split(days: list[int], development_share: float = 0.85) -> dict:
    if len(days) < 100:
        raise ValueError("At least 100 distinct DAY values are required")
    if sorted(days) != days or len(set(days)) != len(days):
        raise ValueError("DAY values must be sorted and unique")
    if not 0.5 < development_share < 1.0:
        raise ValueError("development_share must be between 0.5 and 1.0")
    development_count = math.floor(len(days) * development_share)
    if development_count <= 0 or development_count >= len(days):
        raise ValueError("The development/holdout boundary is empty")
    train_end_day = int(days[development_count - 1])
    holdout_start_day = int(days[development_count])
    holdout_end_day = int(days[-1])
    horizon = holdout_end_day - train_end_day
    if horizon <= 0:
        raise ValueError("Holdout horizon must be positive")
    return {
        "development_share": float(development_share),
        "holdout_share": float(1.0 - development_share),
        "distinct_day_values": int(len(days)),
        "development_day_count": int(development_count),
        "holdout_day_count": int(len(days) - development_count),
        "train_end_day": train_end_day,
        "holdout_start_day": holdout_start_day,
        "holdout_end_day": holdout_end_day,
        "forecast_horizon_day_index_difference": int(horizon),
    }


def build_customer_history(events: pd.DataFrame, train_end_day: int) -> pd.DataFrame:
    train = events.loc[events["day_index"] <= train_end_day]
    customers = train.groupby("household_key", as_index=False).agg(
        first_day=("day_index", "min"),
        last_day=("day_index", "max"),
        purchase_days=("day_index", "nunique"),
        observed_receipts=("receipts", "sum"),
        mean_day_receipts=("receipts", "mean"),
        median_day_receipts=("receipts", "median"),
    )
    customers["frequency"] = customers["purchase_days"] - 1
    customers["recency"] = customers["last_day"] - customers["first_day"]
    customers["T"] = train_end_day - customers["first_day"]
    customers = customers.loc[
        (customers["T"] > 0)
        & (customers["frequency"] >= 0)
        & (customers["recency"] >= 0)
        & (customers["recency"] <= customers["T"])
        & (customers["mean_day_receipts"] > 0)
        & np.isfinite(customers["mean_day_receipts"])
    ].copy()
    customers["frequency"] = customers["frequency"].astype("int64")
    return customers


def bg_nbd_predict(model, frequency, recency, customer_age, horizon: float) -> np.ndarray:
    f = np.asarray(frequency, dtype=float)
    r = np.asarray(recency, dtype=float)
    t = np.asarray(customer_age, dtype=float)
    prediction = model.conditional_expected_number_of_purchases_up_to_time(
        float(horizon), f, r, t
    ).astype(float)
    zero_frequency = f == 0
    if zero_frequency.any():
        shape_r, alpha, a, b = (
            float(model.params_[name]) for name in ("r", "alpha", "a", "b")
        )
        x = f[zero_frequency]
        age = t[zero_frequency]
        z = horizon / (alpha + age + horizon)
        hypergeometric = hyp2f1(shape_r + x, b + x, a + b + x - 1.0, z)
        prediction[zero_frequency] = (
            (a + b + x - 1.0) / (a - 1.0)
            * (1.0 - hypergeometric * ((alpha + age) / (alpha + age + horizon)) ** (shape_r + x))
        )
    if not np.isfinite(prediction).all() or (prediction < -1e-9).any():
        raise ValueError("BG/NBD produced invalid purchase-day predictions")
    return np.maximum(prediction, 0.0)


def historical_rate_prediction(frequency, customer_age, horizon: float) -> np.ndarray:
    f = np.asarray(frequency, dtype=float)
    age = np.asarray(customer_age, dtype=float)
    if f.shape != age.shape or (age <= 0).any():
        raise ValueError("frequency and customer_age must match and age must be positive")
    result = f / age * float(horizon)
    if not np.isfinite(result).all() or (result < 0).any():
        raise ValueError("Historical-rate predictions must be finite and non-negative")
    return result


def forecast_metrics(predicted, actual) -> dict:
    p = np.asarray(predicted, dtype=float)
    y = np.asarray(actual, dtype=float)
    if p.shape != y.shape or p.size == 0:
        raise ValueError("Metric arrays must be non-empty and have matching shapes")
    if not np.isfinite(p).all() or not np.isfinite(y).all():
        raise ValueError("Metric arrays must be finite")
    if (p < -1e-9).any() or (y < -1e-9).any():
        raise ValueError("Forecast and actual values must be non-negative")
    error = p - y
    actual_total = float(np.sum(y))
    predicted_total = float(np.sum(p))
    return {
        "households": int(p.size),
        "mae": float(np.mean(np.abs(error))),
        "rmse": float(np.sqrt(np.mean(error ** 2))),
        "wape": float(np.sum(np.abs(error)) / actual_total) if actual_total > 0 else None,
        "mean_error_pred_minus_actual": float(np.mean(error)),
        "actual_total": actual_total,
        "predicted_total": predicted_total,
        "aggregate_error_pct_of_actual": float((predicted_total - actual_total) / actual_total * 100.0) if actual_total > 0 else None,
    }


def bootstrap_mae_ci(predicted, actual, seed: int, replicates: int = 1000) -> list[float]:
    p = np.asarray(predicted, dtype=float)
    y = np.asarray(actual, dtype=float)
    if p.shape != y.shape or p.size == 0 or replicates < 100:
        raise ValueError("Invalid bootstrap inputs")
    absolute_error = np.abs(p - y)
    rng = np.random.default_rng(seed)
    estimates = np.empty(replicates, dtype=float)
    for index in range(replicates):
        sample = rng.integers(0, len(y), len(y))
        estimates[index] = float(np.mean(absolute_error[sample]))
    return [float(np.quantile(estimates, 0.025)), float(np.quantile(estimates, 0.975))]


def paired_mae_difference_ci(predicted, baseline, actual, seed: int, replicates: int = 1000) -> list[float]:
    p = np.asarray(predicted, dtype=float)
    b = np.asarray(baseline, dtype=float)
    y = np.asarray(actual, dtype=float)
    if p.shape != y.shape or b.shape != y.shape or y.size == 0 or replicates < 100:
        raise ValueError("Invalid paired-bootstrap inputs")
    difference = np.abs(p - y) - np.abs(b - y)
    rng = np.random.default_rng(seed)
    estimates = np.empty(replicates, dtype=float)
    for index in range(replicates):
        sample = rng.integers(0, len(y), len(y))
        estimates[index] = float(np.mean(difference[sample]))
    return [float(np.quantile(estimates, 0.025)), float(np.quantile(estimates, 0.975))]


def _load_config(path: Path) -> dict:
    config = json.loads(path.read_text(encoding="utf-8"))
    if config.get("freeze_id") != "phase4b-final-holdout-v1":
        raise ValueError("Unexpected or missing Phase 4B freeze identifier")
    if config.get("selection", {}).get("purchase_days_model") != "bg_nbd":
        raise ValueError("Purchase-day model is not the frozen BG/NBD selection")
    if config.get("selection", {}).get("bg_nbd_penalizer") != 0.01:
        raise ValueError("BG/NBD penalizer differs from the frozen value")
    if config.get("selection", {}).get("retailer_receipts_model") != "historical_rate_x_customer_mean":
        raise ValueError("Receipt model differs from the frozen selection")
    return config


def run(input_path: Path, output_dir: Path, freeze_config_path: Path, seed: int = 20261210) -> dict:
    import duckdb
    from lifetimes import BetaGeoFitter

    config = _load_config(freeze_config_path)
    if not input_path.is_file() or input_path.stat().st_size == 0:
        raise FileNotFoundError("Missing Phase 2E analytical contract Parquet")
    actual_sha256 = sha256_file(input_path)
    expected_sha256 = config["source"]["sha256"]
    if actual_sha256 != expected_sha256:
        raise ValueError("Phase 2E source SHA-256 does not match the frozen source")

    connection = duckdb.connect()
    connection.execute("SET threads=2")
    connection.execute("SET memory_limit='4GB'")
    connection.execute("SET preserve_insertion_order=false")
    quoted_path = "'" + str(input_path.resolve()).replace("'", "''") + "'"
    connection.execute(f"CREATE VIEW tx AS SELECT * FROM read_parquet({quoted_path})")
    columns = {row[0] for row in connection.execute("DESCRIBE tx").fetchall()}
    required = {"household_key", "DAY", "SALES_VALUE", "customer_receipt_value_eligible"}
    if required - columns:
        raise ValueError("Phase 2E schema missing: " + ", ".join(sorted(required - columns)))

    days = [
        int(row[0]) for row in connection.execute("""
            SELECT DISTINCT try_cast(DAY AS BIGINT)
            FROM tx
            WHERE try_cast(DAY AS BIGINT) IS NOT NULL
            ORDER BY 1
        """).fetchall()
    ]
    split = make_holdout_split(days, float(config["split"]["development_share"]))
    for key in ("distinct_day_values", "train_end_day", "holdout_start_day", "holdout_end_day", "forecast_horizon_day_index_difference"):
        expected = config["split"].get(key)
        if expected is not None and split[key] != expected:
            raise ValueError(f"Frozen split mismatch for {key}: expected {expected}, got {split[key]}")

    final_day = split["holdout_end_day"]
    events = connection.execute(f"""
        SELECT household_key, try_cast(DAY AS BIGINT) AS day_index,
               sum(try_cast(SALES_VALUE AS DOUBLE)) AS receipts
        FROM tx
        WHERE customer_receipt_value_eligible = true
          AND nullif(trim(household_key), '') IS NOT NULL
          AND try_cast(DAY AS BIGINT) <= {final_day}
        GROUP BY household_key, try_cast(DAY AS BIGINT)
        HAVING sum(try_cast(SALES_VALUE AS DOUBLE)) > 0
    """).fetchdf()
    connection.close()
    events["household_key"] = events["household_key"].astype(str)
    events["day_index"] = pd.to_numeric(events["day_index"], errors="raise").astype("int64")
    events["receipts"] = pd.to_numeric(events["receipts"], errors="raise").astype(float)

    development = build_customer_history(events, split["train_end_day"])
    if len(development) < 100:
        raise RuntimeError("Insufficient historical households for the frozen model")
    holdout_events = events.loc[
        (events["day_index"] >= split["holdout_start_day"])
        & (events["day_index"] <= split["holdout_end_day"])
    ]
    holdout = holdout_events.groupby("household_key", as_index=False).agg(
        actual_purchase_days=("day_index", "nunique"),
        actual_receipts=("receipts", "sum"),
    )
    known_households = set(development["household_key"])
    new_holdout_households = int((~holdout["household_key"].isin(known_households)).sum())
    scored = development.merge(holdout, on="household_key", how="left")
    scored["actual_purchase_days"] = scored["actual_purchase_days"].fillna(0).astype(int)
    scored["actual_receipts"] = scored["actual_receipts"].fillna(0.0)

    # Fit the exact frozen model once. No fallback, retuning or model reselection.
    penalizer = float(config["selection"]["bg_nbd_penalizer"])
    model = BetaGeoFitter(penalizer_coef=penalizer)
    model.fit(
        scored["frequency"].to_numpy(dtype=np.int64),
        scored["recency"].to_numpy(dtype=np.float64),
        scored["T"].to_numpy(dtype=np.float64),
        verbose=False,
    )
    parameters = model.params_.to_numpy(dtype=float)
    if not np.isfinite(parameters).all() or (parameters <= 0).any():
        raise RuntimeError("Frozen BG/NBD fit returned invalid parameters")

    horizon = float(split["forecast_horizon_day_index_difference"])
    bg_purchase = bg_nbd_predict(model, scored["frequency"], scored["recency"], scored["T"], horizon)
    historical_purchase = historical_rate_prediction(scored["frequency"], scored["T"], horizon)
    actual_purchase = scored["actual_purchase_days"].to_numpy(dtype=float)
    actual_receipts = scored["actual_receipts"].to_numpy(dtype=float)
    customer_mean = scored["mean_day_receipts"].to_numpy(dtype=float)
    global_mean = float(scored["mean_day_receipts"].mean())

    purchase_predictions = {
        "bg_nbd": bg_purchase,
        "historical_rate": historical_purchase,
        "zero": np.zeros(len(scored), dtype=float),
    }
    receipt_predictions = {
        "historical_rate_x_customer_mean": historical_purchase * customer_mean,
        "historical_rate_x_global_mean": historical_purchase * global_mean,
        "bg_nbd_x_global_mean": bg_purchase * global_mean,
    }

    model_metrics = []
    selected_ci = {}
    for model_name, prediction in purchase_predictions.items():
        values = forecast_metrics(prediction, actual_purchase)
        if model_name == "bg_nbd":
            values["mae_bootstrap_95ci"] = bootstrap_mae_ci(prediction, actual_purchase, seed + 1)
            selected_ci["purchase_days"] = values["mae_bootstrap_95ci"]
        model_metrics.append({"target": "purchase_days", "model": model_name, **values})
    for model_name, prediction in receipt_predictions.items():
        values = forecast_metrics(prediction, actual_receipts)
        if model_name == "historical_rate_x_customer_mean":
            values["mae_bootstrap_95ci"] = bootstrap_mae_ci(prediction, actual_receipts, seed + 2)
            selected_ci["retailer_receipts"] = values["mae_bootstrap_95ci"]
        model_metrics.append({"target": "retailer_receipts", "model": model_name, **values})

    paired_comparisons = [
        {
            "target": "purchase_days",
            "selected_model": "bg_nbd",
            "comparator_model": "historical_rate",
            "mae_difference_selected_minus_comparator": float(np.mean(np.abs(bg_purchase - actual_purchase)) - np.mean(np.abs(historical_purchase - actual_purchase))),
            "paired_bootstrap_95ci": paired_mae_difference_ci(bg_purchase, historical_purchase, actual_purchase, seed + 3),
            "interpretation": "Negative values favour the selected BG/NBD model.",
        },
        {
            "target": "retailer_receipts",
            "selected_model": "historical_rate_x_customer_mean",
            "comparator_model": "historical_rate_x_global_mean",
            "mae_difference_selected_minus_comparator": float(np.mean(np.abs(receipt_predictions["historical_rate_x_customer_mean"] - actual_receipts)) - np.mean(np.abs(receipt_predictions["historical_rate_x_global_mean"] - actual_receipts))),
            "paired_bootstrap_95ci": paired_mae_difference_ci(receipt_predictions["historical_rate_x_customer_mean"], receipt_predictions["historical_rate_x_global_mean"], actual_receipts, seed + 4),
            "interpretation": "Negative values favour the selected customer-specific receipt model.",
        },
        {
            "target": "retailer_receipts",
            "selected_model": "historical_rate_x_customer_mean",
            "comparator_model": "bg_nbd_x_global_mean",
            "mae_difference_selected_minus_comparator": float(np.mean(np.abs(receipt_predictions["historical_rate_x_customer_mean"] - actual_receipts)) - np.mean(np.abs(receipt_predictions["bg_nbd_x_global_mean"] - actual_receipts))),
            "paired_bootstrap_95ci": paired_mae_difference_ci(receipt_predictions["historical_rate_x_customer_mean"], receipt_predictions["bg_nbd_x_global_mean"], actual_receipts, seed + 5),
            "interpretation": "Negative values favour the selected customer-specific receipt model.",
        },
    ]

    frequency = scored["frequency"].to_numpy(dtype=int)
    segment_masks = {
        "one_purchase_day_in_development": frequency == 0,
        "two_purchase_days_in_development": frequency == 1,
        "three_or_more_purchase_days_in_development": frequency >= 2,
    }
    segment_metrics = []
    for segment_name, mask in segment_masks.items():
        if not mask.any():
            continue
        segment_metrics.append({
            "segment": segment_name,
            "households": int(mask.sum()),
            "purchase_days": forecast_metrics(bg_purchase[mask], actual_purchase[mask]),
            "retailer_receipts": forecast_metrics(
                receipt_predictions["historical_rate_x_customer_mean"][mask], actual_receipts[mask]
            ),
        })

    summary = {
        "phase": "4B_FINAL_HOLDOUT",
        "version": "1.0.0",
        "status": "completed_final_holdout_assessment",
        "freeze_id": config["freeze_id"],
        "freeze_date": config["freeze_date"],
        "source": {
            "input_file": input_path.name,
            "sha256": actual_sha256,
            "distinct_day_values": len(days),
            "source_transaction_rows": int(config["source"]["expected_transaction_rows"]),
        },
        "split": split,
        "cohort": {
            "development_households_scored": int(len(scored)),
            "new_holdout_households_without_development_history_not_scored": new_holdout_households,
            "estimand": "Households with eligible positive retailer-receipt history and T > 0 at the 85% cutoff; future zero-purchase outcomes are included as zero.",
        },
        "frozen_selection": config["selection"],
        "fit": {
            "bg_nbd_penalizer": penalizer,
            "bg_nbd_parameters": {key: float(value) for key, value in model.params_.items()},
            "post_holdout_tuning_or_reselection": False,
        },
        "metrics": model_metrics,
        "paired_comparisons": paired_comparisons,
        "development_frequency_segment_metrics": segment_metrics,
        "uncertainty": {
            "method": "Household-level paired nonparametric bootstrap; percentile 95% intervals.",
            "replicates": 1000,
            "seed": int(seed),
            "selected_model_mae_intervals": selected_ci,
        },
        "export_policy": {
            "household_level_predictions_exported": False,
            "household_identifiers_exported": False,
            "outputs_are_aggregate_only": True,
        },
        "interpretation": "This is a one-time out-of-time forecast assessment for purchase days and SALES_VALUE retailer receipts. Receipts are not gross margin, contribution profit, customer lifetime profit or causal promotional uplift.",
        "limitations": [
            "New households with no eligible development purchase-day are counted but excluded from the history-based forecast scoring cohort.",
            "The single final holdout is an out-of-time assessment, not repeated cross-validation; do not use it to retune or select another model.",
            "The historical-rate receipt model is a simple benchmark-derived forecast, not a learned customer lifetime value model.",
            "Purchase-day and receipt errors are measured at household level; aggregate segment metrics do not imply individual-level calibration.",
            "Sequential DAY indices are not calendar dates.",
            "No contribution margin, operating-cost or experimentally identified marketing response is estimated here.",
        ],
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    summary_path = output_dir / "phase4b_final_holdout_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    metrics_frame = pd.DataFrame([
        {key: value for key, value in row.items() if key != "mae_bootstrap_95ci"}
        for row in model_metrics
    ])
    metrics_frame.to_csv(output_dir / "phase4b_final_holdout_metrics.csv", index=False)
    # Never write scored rows, household keys, or customer-level predictions.
    print(json.dumps({
        "phase": summary["phase"],
        "status": summary["status"],
        "development_households_scored": summary["cohort"]["development_households_scored"],
        "new_holdout_households_not_scored": summary["cohort"]["new_holdout_households_without_development_history_not_scored"],
        "metrics": summary["metrics"],
        "paired_comparisons": summary["paired_comparisons"],
        "outputs_aggregate_only": True,
        "source_sha256": actual_sha256,
    }, indent=2, allow_nan=False))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/phase2e/transaction_analytics_contract.parquet")
    parser.add_argument("--output-dir", default="reports/phase4b_final_holdout")
    parser.add_argument("--freeze-config", default="data/reference/phase4b_holdout_freeze.json")
    parser.add_argument("--seed", type=int, default=20261210)
    args = parser.parse_args()
    run(Path(args.input), Path(args.output_dir), Path(args.freeze_config), args.seed)


if __name__ == "__main__":
    main()