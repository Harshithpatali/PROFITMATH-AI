#!/usr/bin/env python3
"""Expanding-window evaluation of repeat-purchase and retailer-receipt forecasts."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy.special import hyp2f1
from scipy.stats import spearmanr
from lifetimes import BetaGeoFitter, GammaGammaFitter

TRAIN_SHARES = (0.45, 0.55, 0.65, 0.75)
VALIDATION_WIDTH = 0.10
HOLDOUT_START_SHARE = 0.85


def q(path: Path) -> str:
    return "'" + str(path.resolve()).replace("'", "''") + "'"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def make_splits(days: list[int]) -> list[dict]:
    if len(days) < 100:
        raise ValueError("At least 100 distinct DAY values are required")
    if sorted(days) != days or len(set(days)) != len(days):
        raise ValueError("DAY values must be sorted and unique")
    splits = []
    last_validation_index = math.floor(len(days) * HOLDOUT_START_SHARE) - 1
    for number, train_share in enumerate(TRAIN_SHARES, start=1):
        train_index = math.floor(len(days) * train_share) - 1
        validation_index = math.floor(len(days) * (train_share + VALIDATION_WIDTH)) - 1
        if validation_index <= train_index:
            raise ValueError(f"Fold {number} has an empty validation window")
        if validation_index > last_validation_index:
            raise ValueError("Rolling validation crosses the sealed final holdout")
        splits.append({
            "fold": number,
            "training_share": train_share,
            "validation_end_share": train_share + VALIDATION_WIDTH,
            "train_end_index": train_index,
            "validation_end_index": validation_index,
            "train_end_day": int(days[train_index]),
            "validation_end_day": int(days[validation_index]),
            "validation_horizon_days": int(days[validation_index] - days[train_index]),
        })
    if splits[-1]["validation_end_index"] >= last_validation_index + 1:
        raise ValueError("Final rolling window overlaps the final holdout")
    return splits


def metric(predicted, actual) -> dict:
    p = np.asarray(predicted, dtype=float)
    y = np.asarray(actual, dtype=float)
    if p.shape != y.shape or p.size == 0:
        raise ValueError("Metric arrays must be non-empty and have matching shapes")
    if not np.isfinite(p).all() or not np.isfinite(y).all():
        raise ValueError("Metric arrays must be finite")
    error = p - y
    return {
        "mae": float(np.mean(np.abs(error))),
        "rmse": float(np.sqrt(np.mean(error ** 2))),
        "mean_error_pred_minus_actual": float(np.mean(error)),
        "actual_total": float(np.sum(y)),
        "predicted_total": float(np.sum(p)),
    }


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


def fit_bg_nbd(frame: pd.DataFrame):
    failures = []
    for penalty in (0.01, 0.1, 1.0):
        model = BetaGeoFitter(penalizer_coef=penalty)
        try:
            model.fit(
                frame["frequency"].to_numpy(dtype=np.int64),
                frame["recency"].to_numpy(dtype=np.float64),
                frame["T"].to_numpy(dtype=np.float64),
                verbose=False,
            )
            parameters = model.params_.to_numpy(dtype=float)
            if np.isfinite(parameters).all() and (parameters > 0).all():
                return model, failures
            failures.append(f"{penalty}: invalid parameters")
        except Exception as error:
            failures.append(f"{penalty}: {type(error).__name__}: {error}")
    raise RuntimeError("BG/NBD failed for every penalizer: " + " | ".join(failures))


def gamma_gamma_screen(frame: pd.DataFrame, seed: int, bootstrap_replicates: int = 500) -> dict:
    repeat = frame.loc[frame["frequency"] > 0]
    result = {
        "repeat_customer_rows": int(len(repeat)),
        "spearman_rho": None,
        "spearman_p_value": None,
        "bootstrap_95ci": None,
        "screen_passed": False,
        "fitted": False,
        "parameters": None,
        "reason": "insufficient_repeat_customers",
    }
    if len(repeat) < 30:
        return result
    frequency = repeat["frequency"].to_numpy(dtype=float)
    monetary = repeat["mean_day_receipts"].to_numpy(dtype=float)
    observed = spearmanr(frequency, monetary)
    rho = float(observed.statistic)
    p_value = float(observed.pvalue)
    rng = np.random.default_rng(seed)
    bootstrap = []
    for _ in range(bootstrap_replicates):
        indexes = rng.integers(0, len(repeat), len(repeat))
        value = spearmanr(frequency[indexes], monetary[indexes]).statistic
        if np.isfinite(value):
            bootstrap.append(float(value))
    if len(bootstrap) < int(bootstrap_replicates * 0.90) or not np.isfinite(rho):
        result.update({
            "spearman_rho": rho if np.isfinite(rho) else None,
            "spearman_p_value": p_value if np.isfinite(p_value) else None,
            "reason": "unstable_bootstrap_screen",
        })
        return result
    interval = [
        float(np.quantile(bootstrap, 0.025)),
        float(np.quantile(bootstrap, 0.975)),
    ]
    passed = bool(abs(rho) < 0.10 and interval[0] <= 0 <= interval[1])
    result.update({
        "spearman_rho": rho,
        "spearman_p_value": p_value,
        "bootstrap_95ci": interval,
        "screen_passed": passed,
        "reason": "independence_screen_passed" if passed else "frequency_monetary_independence_screen_not_passed",
    })
    if passed:
        try:
            model = GammaGammaFitter(penalizer_coef=0.01)
            model.fit(frequency, monetary, verbose=False)
            parameters = model.params_.to_numpy(dtype=float)
            if np.isfinite(parameters).all() and (parameters > 0).all():
                result["fitted"] = True
                result["parameters"] = {key: float(value) for key, value in model.params_.items()}
                result["reason"] = "gamma_gamma_fit_passed"
                result["_model"] = model
            else:
                result["reason"] = "gamma_gamma_fit_invalid_parameters"
        except Exception as error:
            result["reason"] = "gamma_gamma_fit_failed: " + type(error).__name__ + ": " + str(error)
    return result



def forecast_calibration_bins(
    predicted, actual, fold: int, target: str, model: str, bins: int = 10
) -> list[dict]:
    """Return aggregate out-of-fold calibration bins; never retain customer IDs."""
    p = np.asarray(predicted, dtype=float)
    y = np.asarray(actual, dtype=float)
    if p.shape != y.shape or p.size == 0:
        raise ValueError("Calibration arrays must be non-empty and aligned")
    if not np.isfinite(p).all() or not np.isfinite(y).all():
        raise ValueError("Calibration arrays must be finite")
    frame = pd.DataFrame({"predicted": p, "actual": y})
    bin_count = min(int(bins), len(frame))
    frame["forecast_bin"] = pd.qcut(
        frame["predicted"].rank(method="first"), q=bin_count, labels=False
    ) + 1
    output = []
    for label, group in frame.groupby("forecast_bin", observed=True):
        mean_predicted = float(group["predicted"].mean())
        mean_actual = float(group["actual"].mean())
        output.append({
            "fold": int(fold),
            "target": target,
            "model": model,
            "forecast_bin": int(label),
            "households": int(len(group)),
            "mean_predicted": mean_predicted,
            "mean_actual": mean_actual,
            "mean_error_actual_minus_predicted": mean_actual - mean_predicted,
            "actual_to_predicted_ratio": (
                mean_actual / mean_predicted if mean_predicted > 0 else None
            ),
        })
    return output


def forecast_error_distribution(
    predicted, actual, fold: int, target: str, model: str,
    seed: int, replicates: int = 500,
) -> dict:
    """Summarise rolling-origin forecast errors and bootstrap MAE uncertainty."""
    p = np.asarray(predicted, dtype=float)
    y = np.asarray(actual, dtype=float)
    if p.shape != y.shape or p.size == 0:
        raise ValueError("Forecast arrays must be non-empty and aligned")
    if not np.isfinite(p).all() or not np.isfinite(y).all():
        raise ValueError("Forecast arrays must be finite")
    residual = y - p
    absolute = np.abs(residual)
    rng = np.random.default_rng(seed)
    boot = np.empty(replicates, dtype=float)
    for index in range(replicates):
        sample = rng.integers(0, len(absolute), len(absolute))
        boot[index] = float(np.mean(absolute[sample]))
    return {
        "fold": int(fold),
        "target": target,
        "model": model,
        "households": int(len(p)),
        "mae": float(absolute.mean()),
        "mae_bootstrap_95ci_low": float(np.quantile(boot, 0.025)),
        "mae_bootstrap_95ci_high": float(np.quantile(boot, 0.975)),
        "mean_signed_error_actual_minus_predicted": float(residual.mean()),
        "median_signed_error_actual_minus_predicted": float(np.median(residual)),
        "residual_p05": float(np.quantile(residual, 0.05)),
        "residual_p95": float(np.quantile(residual, 0.95)),
        "absolute_error_p90": float(np.quantile(absolute, 0.90)),
        "absolute_error_p95": float(np.quantile(absolute, 0.95)),
    }


def paired_mae_difference_ci(predicted, baseline, actual, seed: int, replicates: int = 500) -> list[float]:
    p = np.asarray(predicted, dtype=float)
    b = np.asarray(baseline, dtype=float)
    y = np.asarray(actual, dtype=float)
    rng = np.random.default_rng(seed)
    differences = []
    for _ in range(replicates):
        indexes = rng.integers(0, len(y), len(y))
        differences.append(float(np.mean(np.abs(p[indexes] - y[indexes]) - np.abs(b[indexes] - y[indexes]))))
    return [float(np.quantile(differences, 0.025)), float(np.quantile(differences, 0.975))]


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


def json_records(frame: pd.DataFrame) -> list[dict]:
    output = []
    for row in frame.to_dict(orient="records"):
        clean = {}
        for key, value in row.items():
            if hasattr(value, "item"):
                value = value.item()
            if isinstance(value, float) and not math.isfinite(value):
                value = None
            clean[key] = value
        output.append(clean)
    return output


def run(input_path: Path, output_dir: Path, seed: int = 20261209) -> dict:
    if not input_path.is_file() or input_path.stat().st_size == 0:
        raise FileNotFoundError("Missing Phase 2E analytical contract Parquet")
    output_dir.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect()
    connection.execute("SET threads=2")
    connection.execute("SET memory_limit='4GB'")
    connection.execute("SET preserve_insertion_order=false")
    connection.execute(f"CREATE VIEW tx AS SELECT * FROM read_parquet({q(input_path)})")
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
    splits = make_splits(days)
    last_scored_day = splits[-1]["validation_end_day"]
    events = connection.execute(f"""
        SELECT household_key, try_cast(DAY AS BIGINT) AS day_index,
               sum(try_cast(SALES_VALUE AS DOUBLE)) AS receipts
        FROM tx
        WHERE customer_receipt_value_eligible = true
          AND nullif(trim(household_key), '') IS NOT NULL
          AND try_cast(DAY AS BIGINT) <= {last_scored_day}
        GROUP BY household_key, try_cast(DAY AS BIGINT)
        HAVING sum(try_cast(SALES_VALUE AS DOUBLE)) > 0
    """).fetchdf()
    events["household_key"] = events["household_key"].astype(str)
    events["day_index"] = pd.to_numeric(events["day_index"], errors="raise").astype("int64")
    events["receipts"] = pd.to_numeric(events["receipts"], errors="raise").astype(float)

    fold_rows = []
    mae_difference_rows = []
    calibration_rows = []
    error_distribution_rows = []
    fold_summaries = []
    for split in splits:
        fold = split["fold"]
        train_end = split["train_end_day"]
        validation_end = split["validation_end_day"]
        horizon = split["validation_horizon_days"]
        development = build_customer_history(events, train_end)
        if len(development) < 100:
            raise RuntimeError(f"Fold {fold}: too few development households ({len(development)})")

        validation_events = events.loc[
            (events["day_index"] > train_end) & (events["day_index"] <= validation_end)
        ]
        validation = validation_events.groupby("household_key", as_index=False).agg(
            actual_purchase_days=("day_index", "nunique"),
            actual_receipts=("receipts", "sum"),
        )
        known_households = set(development["household_key"])
        new_validation_households = int((~validation["household_key"].isin(known_households)).sum())
        scored = development.merge(validation, on="household_key", how="left")
        scored["actual_purchase_days"] = scored["actual_purchase_days"].fillna(0).astype(int)
        scored["actual_receipts"] = scored["actual_receipts"].fillna(0.0)
        if len(scored) < 100:
            raise RuntimeError(f"Fold {fold}: too few scored households")

        model, _fit_failures = fit_bg_nbd(scored)
        bg_events = bg_nbd_predict(
            model, scored["frequency"], scored["recency"], scored["T"], float(horizon)
        )
        historical_events = np.where(
            scored["T"].to_numpy(dtype=float) > 0,
            scored["frequency"].to_numpy(dtype=float) / scored["T"].to_numpy(dtype=float) * horizon,
            0.0,
        )
        actual_events = scored["actual_purchase_days"].to_numpy(dtype=float)
        purchase_predictions = {
            "bg_nbd": bg_events,
            "historical_rate": historical_events,
            "zero": np.zeros(len(scored), dtype=float),
        }

        global_mean = float(scored["mean_day_receipts"].mean())
        repeat_mean = float(scored.loc[scored["frequency"] > 0, "mean_day_receipts"].mean())
        gamma = gamma_gamma_screen(scored, seed + fold)
        gamma_model = gamma.pop("_model", None)
        receipt_predictions = {
            "historical_rate_x_customer_mean": historical_events * scored["mean_day_receipts"].to_numpy(dtype=float),
            "historical_rate_x_global_mean": historical_events * global_mean,
            "bg_nbd_x_global_mean": bg_events * global_mean,
        }
        if gamma_model is not None:
            average = np.asarray(
                gamma_model.conditional_expected_average_profit(
                    scored["frequency"].to_numpy(dtype=float),
                    scored["mean_day_receipts"].to_numpy(dtype=float),
                ),
                dtype=float,
            )
            average[scored["frequency"].to_numpy(dtype=int) == 0] = repeat_mean
            if not np.isfinite(average).all() or (average <= 0).any():
                gamma["fitted"] = False
                gamma["reason"] = "gamma_gamma_prediction_invalid"
                gamma["parameters"] = None
            else:
                receipt_predictions["bg_nbd_x_gamma_gamma"] = bg_events * average

        actual_receipts = scored["actual_receipts"].to_numpy(dtype=float)
        for model_name, predicted in purchase_predictions.items():
            values = metric(predicted, actual_events)
            fold_rows.append({
                "fold": fold, "target": "purchase_days", "model": model_name,
                "households": int(len(scored)), **values,
                "mae_difference_vs_historical_rate_x_customer_mean": None,
                "mae_difference_bootstrap_95ci_low": None,
                "mae_difference_bootstrap_95ci_high": None,
            })
        for model_name, predicted in receipt_predictions.items():
            values = metric(predicted, actual_receipts)
            interval = paired_mae_difference_ci(
                predicted, receipt_predictions["historical_rate_x_customer_mean"],
                actual_receipts, seed=seed + 1000 * fold + len(receipt_predictions),
            )
            baseline_mae = metric(
                receipt_predictions["historical_rate_x_customer_mean"], actual_receipts
            )["mae"]
            fold_rows.append({
                "fold": fold, "target": "retailer_receipts", "model": model_name,
                "households": int(len(scored)), **values,
                "mae_difference_vs_historical_rate_x_customer_mean": values["mae"] - baseline_mae,
                "mae_difference_bootstrap_95ci_low": interval[0],
                "mae_difference_bootstrap_95ci_high": interval[1],
            })
            mae_difference_rows.append({
                "fold": fold, "model": model_name,
                "baseline_model": "historical_rate_x_customer_mean",
                "mae_difference_pred_minus_baseline": values["mae"] - baseline_mae,
                "bootstrap_95ci_low": interval[0], "bootstrap_95ci_high": interval[1],
            })

        for target, predictions, actual_values in (
            ("purchase_days", purchase_predictions, actual_events),
            ("retailer_receipts", receipt_predictions, actual_receipts),
        ):
            for model_name, predicted_values in predictions.items():
                calibration_rows.extend(forecast_calibration_bins(
                    predicted_values, actual_values, fold, target, model_name, bins=10
                ))
                error_distribution_rows.append(forecast_error_distribution(
                    predicted_values, actual_values, fold, target, model_name,
                    seed=seed + 50000 + 1000 * fold + len(error_distribution_rows),
                ))

        fold_summaries.append({
            **split,
            "training_households": int(len(scored)),
            "validation_households_with_prior_history": int(len(scored)),
            "new_validation_households_not_scoreable_from_history": new_validation_households,
            "validation_purchase_day_events": int(validation["actual_purchase_days"].sum()) if len(validation) else 0,
            "validation_retailer_receipts_for_scored_households": float(actual_receipts.sum()),
            "bg_nbd_penalizer": float(model.penalizer_coef),
            "bg_nbd_parameters": {key: float(value) for key, value in model.params_.items()},
            "gamma_gamma": gamma,
        })
    connection.close()

    metrics_frame = pd.DataFrame(fold_rows)
    deltas_frame = pd.DataFrame(mae_difference_rows)
    metrics_frame.to_csv(output_dir / "phase4b_rolling_origin_fold_metrics.csv", index=False)
    deltas_frame.to_csv(output_dir / "phase4b_rolling_origin_mae_differences.csv", index=False)
    calibration_frame = pd.DataFrame(calibration_rows)
    error_distribution_frame = pd.DataFrame(error_distribution_rows)
    calibration_frame.to_csv(output_dir / "phase4b_rolling_origin_calibration.csv", index=False)
    error_distribution_frame.to_csv(output_dir / "phase4b_rolling_origin_uncertainty.csv", index=False)

    receipt_metrics = metrics_frame.loc[metrics_frame["target"] == "retailer_receipts"]
    model_summary = (
        receipt_metrics.groupby("model", as_index=False)
        .agg(
            folds=("fold", "nunique"),
            mean_fold_mae=("mae", "mean"),
            median_fold_mae=("mae", "median"),
            mean_fold_rmse=("rmse", "mean"),
            mean_fold_bias=("mean_error_pred_minus_actual", "mean"),
        )
    )
    eligible_models = model_summary.loc[model_summary["folds"] == len(splits)].copy()
    eligible_models = eligible_models.sort_values("mean_fold_mae")
    best_model = str(eligible_models.iloc[0]["model"]) if len(eligible_models) else None
    summary = {
        "phase": "4B", "version": "1.1.0",
        "status": "expanding_window_rolling_origin_validation",
        "source": {
            "input_file": input_path.name, "source_sha256": sha256_file(input_path),
            "distinct_day_values": len(days),
            "customer_events_materialized_only_through_day": last_scored_day,
            "final_holdout_customer_rows_materialized": False,
        },
        "design": {
            "scheme": "expanding training window with four sequential, non-overlapping 10%-of-distinct-DAY validation windows",
            "training_shares": list(TRAIN_SHARES),
            "validation_window_share": VALIDATION_WIDTH,
            "last_validation_end_share": HOLDOUT_START_SHARE,
            "sealed_final_holdout_share": 1.0 - HOLDOUT_START_SHARE,
            "folds": fold_summaries,
        },
        "purchase_day_forecast_metrics": json_records(metrics_frame.loc[
            metrics_frame["target"] == "purchase_days"
        ]),
        "retailer_receipt_model_summary": json_records(model_summary),
        "forecast_calibration": {
            "method": "Ten equal-count bins within each rolling-origin fold, based only on out-of-fold predictions.",
            "outputs": "phase4b_rolling_origin_calibration.csv",
            "interpretation": "Compare mean predicted and observed values within each bin. These diagnostics do not establish individual-level calibration or future predictive coverage.",
        },
        "forecast_uncertainty": {
            "method": "Fold-level household bootstrap intervals for MAE plus empirical signed and absolute residual quantiles.",
            "outputs": "phase4b_rolling_origin_uncertainty.csv",
            "interpretation": "Residual quantiles describe historical rolling-validation errors. They are not guaranteed 95% predictive intervals for the final 107-unit horizon.",
        },
        "best_receipt_candidate_across_all_folds": best_model,
        "selection_rule": "Mean fold MAE over all four rolling validation windows; models absent from any fold are not eligible for ranking. This selects a development candidate only; the final 15% remains sealed.",
        "interpretation": "Monetary target is SALES_VALUE retailer receipts, not gross margin, contribution profit or customer lifetime profit.",
        "limitations": [
            "Households with no eligible development purchase-day are outside the history-based estimand; new validation households are counted but not forecast.",
            "Gamma-Gamma is fitted only when the predeclared frequency/monetary independence screen passes in that fold. The screen is necessary, not sufficient.",
            "Sequential DAY indices are not calendar dates.",
            "Rolling validation does not substitute for the final sealed holdout assessment.",
            "All results are retailer receipts, not profit.",
        ],
        "outputs": [
            "phase4b_rolling_origin_summary.json",
            "phase4b_rolling_origin_fold_metrics.csv",
            "phase4b_rolling_origin_mae_differences.csv",
            "phase4b_rolling_origin_calibration.csv",
            "phase4b_rolling_origin_uncertainty.csv",
        ],
    }
    (output_dir / "phase4b_rolling_origin_summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8"
    )
    print(json.dumps({
        "phase": summary["phase"], "folds": len(splits),
        "calibration_rows": len(calibration_frame),
        "uncertainty_rows": len(error_distribution_frame),
        "best_receipt_candidate_across_all_folds": best_model,
        "retailer_receipt_model_summary": summary["retailer_receipt_model_summary"],
        "final_holdout_customer_rows_materialized": False,
        "input_sha256": summary["source"]["source_sha256"],
    }, indent=2, allow_nan=False))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/phase2e/transaction_analytics_contract.parquet")
    parser.add_argument("--output-dir", default="reports/phase4b")
    parser.add_argument("--seed", type=int, default=20261209)
    args = parser.parse_args()
    run(Path(args.input), Path(args.output_dir), args.seed)


if __name__ == "__main__":
    main()
