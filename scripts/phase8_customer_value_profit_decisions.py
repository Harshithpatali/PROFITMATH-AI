#!/usr/bin/env python3
"""Phase 8: customer, product and scenario contribution decision intelligence.

Uses only the frozen Phase 4B development window (DAY <= 604). Public reports
are aggregate-only. A separate identifier-free forecast vector is written for
restricted object storage so the dashboard can rerun aggregate MILP scenarios.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix
from scipy.special import hyp2f1

FREEZE_ID = "phase4b-final-holdout-v1"


def sqlq(path: Path) -> str:
    return "'" + str(path.resolve()).replace("'", "''") + "'"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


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


def make_value_segments(profiles: pd.DataFrame) -> pd.DataFrame:
    frame = profiles.copy()
    frame["forecast_value_segment"] = "no_positive_repeat_forecast"
    eligible = frame["forecast_receipts"] > 0
    if int(eligible.sum()) >= 3:
        ranked = frame.loc[eligible, "forecast_receipts"].rank(method="first")
        labels = pd.qcut(ranked, q=3, labels=["low", "medium", "high"])
        frame.loc[eligible, "forecast_value_segment"] = labels.astype(str).to_numpy()
    elif int(eligible.sum()) > 0:
        order = frame.loc[eligible].sort_values("forecast_receipts").index
        labels = ["low", "medium", "high"][-len(order):]
        frame.loc[order, "forecast_value_segment"] = labels
    # Higher score means more recent, frequent and forecast valuable.
    recency_rank = (1.0 - frame["days_since_last_purchase"].rank(pct=True)).fillna(0.0)
    frequency_rank = frame["purchase_days"].rank(pct=True).fillna(0.0)
    value_rank = frame["forecast_receipts"].rank(pct=True).fillna(0.0)
    frame["rfm_priority_score"] = (
        0.45 * recency_rank + 0.30 * frequency_rank + 0.25 * value_rank
    )
    return frame



def forecast_category_sales(
    daily: pd.DataFrame, day_values: list[int], horizon: int
) -> tuple[pd.DataFrame, dict]:
    """Select and apply a category-level daily receipt baseline using development-only folds."""
    required = {"day_index", "department", "commodity", "retailer_receipts"}
    if required - set(daily.columns):
        raise ValueError("Category daily data missing: " + ", ".join(sorted(required - set(daily.columns))))
    if len(day_values) < 100 or horizon <= 0:
        raise ValueError("Insufficient development DAY values or invalid forecast horizon")

    keys = (
        daily[["department", "commodity"]]
        .drop_duplicates()
        .sort_values(["department", "commodity"])
        .itertuples(index=False, name=None)
    )
    category_keys = list(keys)
    positions = {int(day): index for index, day in enumerate(day_values)}
    series_by_key: dict[tuple[str, str], np.ndarray] = {
        key: np.zeros(len(day_values), dtype=float) for key in category_keys
    }
    for row in daily.itertuples(index=False):
        key = (str(row.department), str(row.commodity))
        position = positions.get(int(row.day_index))
        if position is not None:
            value = float(row.retailer_receipts)
            if not math.isfinite(value) or value < 0:
                raise ValueError("Category receipts must be finite and nonnegative")
            series_by_key[key][position] += value

    def make_prediction(history: np.ndarray, steps: int, method: str) -> np.ndarray:
        if history.size == 0 or steps <= 0:
            raise ValueError("A category forecast needs history and a positive horizon")
        if method == "trailing_28_mean":
            return np.full(steps, float(np.mean(history[-28:])), dtype=float)
        if method == "seasonal_naive_7":
            pattern = history[-min(7, len(history)):]
            return np.resize(pattern, steps).astype(float)
        raise ValueError("Unknown category forecast method: " + method)

    methods = ("trailing_28_mean", "seasonal_naive_7")
    n_days = len(day_values)
    folds = []
    for train_share in (0.55, 0.65, 0.75):
        train_end = max(28, min(n_days - 2, int(math.floor(n_days * train_share)) - 1))
        validation_end = min(n_days - 1, int(math.floor(n_days * (train_share + 0.10))) - 1)
        if validation_end <= train_end:
            continue
        folds.append((train_end, validation_end))
    if len(folds) < 2:
        raise RuntimeError("Not enough development-only category forecast validation folds")

    method_errors = {method: {"absolute_error": 0.0, "actual_total": 0.0} for method in methods}
    category_errors: dict[tuple[str, str], dict[str, dict[str, float]]] = {
        key: {
            method: {"absolute_error": 0.0, "actual_total": 0.0}
            for method in methods
        }
        for key in category_keys
    }
    fold_rows = []
    for fold_number, (train_end, validation_end) in enumerate(folds, start=1):
        horizon_steps = validation_end - train_end
        fold_totals = {method: {"absolute_error": 0.0, "actual_total": 0.0} for method in methods}
        for key, values in series_by_key.items():
            history = values[:train_end + 1]
            actual = values[train_end + 1:validation_end + 1]
            for method in methods:
                predicted = make_prediction(history, len(actual), method)
                absolute_error = float(np.abs(predicted - actual).sum())
                actual_total = float(actual.sum())
                fold_totals[method]["absolute_error"] += absolute_error
                fold_totals[method]["actual_total"] += actual_total
                method_errors[method]["absolute_error"] += absolute_error
                method_errors[method]["actual_total"] += actual_total
                category_errors[key][method]["absolute_error"] += absolute_error
                category_errors[key][method]["actual_total"] += actual_total
        for method in methods:
            absolute_error = fold_totals[method]["absolute_error"]
            actual_total = fold_totals[method]["actual_total"]
            fold_rows.append({
                "fold": fold_number,
                "training_end_DAY": int(day_values[train_end]),
                "validation_end_DAY": int(day_values[validation_end]),
                "forecast_units": int(horizon_steps),
                "method": method,
                "absolute_error": absolute_error,
                "actual_total": actual_total,
                "wape_pct": absolute_error / actual_total * 100 if actual_total > 0 else None,
            })

    overall = []
    for method in methods:
        values = method_errors[method]
        overall.append({
            "method": method,
            "absolute_error": values["absolute_error"],
            "actual_total": values["actual_total"],
            "pooled_wape_pct": (
                values["absolute_error"] / values["actual_total"] * 100
                if values["actual_total"] > 0 else None
            ),
        })
    valid = [row for row in overall if row["pooled_wape_pct"] is not None]
    if not valid:
        raise RuntimeError("Category forecast validation has no positive observed receipts")
    selected_method = min(valid, key=lambda row: row["pooled_wape_pct"])["method"]

    output_rows = []
    for (department, commodity), values in series_by_key.items():
        forecast = make_prediction(values, horizon, selected_method)
        errors = category_errors[(department, commodity)][selected_method]
        output_rows.append({
            "department": department,
            "commodity": commodity,
            "observed_receipts_development": float(values.sum()),
            "historical_daily_mean_last_28": float(np.mean(values[-28:])),
            "forecast_horizon_day_index_units": int(horizon),
            "forecast_method": selected_method,
            "forecast_retailer_receipts": float(forecast.sum()),
            "validation_absolute_error": float(errors["absolute_error"]),
            "validation_actual_receipts": float(errors["actual_total"]),
            "validation_wape_pct": (
                float(errors["absolute_error"] / errors["actual_total"] * 100)
                if errors["actual_total"] > 0 else None
            ),
        })
    frame = pd.DataFrame(output_rows).sort_values(
        "forecast_retailer_receipts", ascending=False
    ).reset_index(drop=True)
    summary = {
        "target": "eligible classified-merchandise retailer receipts by department and commodity",
        "training_cutoff_day_inclusive": int(day_values[-1]),
        "forecast_horizon_day_index_units": int(horizon),
        "validation_design": "Three expanding-window folds contained entirely within the Phase 4B development interval; final sealed holdout not accessed.",
        "validation_folds": fold_rows,
        "candidate_summary": overall,
        "selected_method": selected_method,
        "category_count": int(len(frame)),
        "limitations": [
            "This is a category-level sales baseline, not an individual-product/UPC forecast.",
            "DAY values are sequential source indices, not asserted calendar dates.",
            "The seasonal-naive candidate assumes a repeating seven-index pattern; it is retained only if rolling validation supports it.",
            "Forecasts are retailer receipts, not product units, margin or profit.",
            "The selected global baseline is evaluated only on development-period folds; no new sealed holdout is available for this extension.",
        ],
    }
    return frame, summary


def validate_assumptions(config: dict) -> None:
    depths = config.get("offer_depths")
    if not isinstance(depths, list) or not depths:
        raise ValueError("offer_depths must be a non-empty list")
    if any(not 0 < float(x) < 1 for x in depths) or sorted(set(depths)) != depths:
        raise ValueError("offer_depths must be unique, ascending fractions in (0,1)")
    uplift = config.get("base_uplift_by_segment_and_depth", {})
    if set(uplift) != {"low", "medium", "high"}:
        raise ValueError("Uplift assumptions must define low, medium and high segments")
    for segment in ("low", "medium", "high"):
        values = uplift[segment]
        if len(values) != len(depths) or any(float(x) < 0 for x in values):
            raise ValueError("Each segment needs one nonnegative uplift per offer depth")
    required = {
        "uplift_multiplier", "gross_margin_rate", "incremental_variable_cost_rate",
        "existing_sales_redemption_share", "retailer_discount_funding_share",
        "campaign_cost_per_contact",
    }
    scenarios = config.get("scenarios", {})
    if not scenarios:
        raise ValueError("At least one scenario is required")
    for name, values in scenarios.items():
        if required - set(values):
            raise ValueError(f"Scenario {name} is missing required economic inputs")
        for key in required:
            value = float(values[key])
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"Scenario {name}.{key} must be finite and nonnegative")
        if values["gross_margin_rate"] > 1 or values["incremental_variable_cost_rate"] > 1:
            raise ValueError("Margin and variable cost rates must not exceed 1")
        if values["existing_sales_redemption_share"] > 1 or values["retailer_discount_funding_share"] > 1:
            raise ValueError("Redemption and discount funding shares must not exceed 1")
    if not 0 < float(config["budget_share_of_forecast_receipts"]) <= 1:
        raise ValueError("budget_share_of_forecast_receipts must be in (0,1]")
    if not 0 < float(config["maximum_contact_share"]) <= 1:
        raise ValueError("maximum_contact_share must be in (0,1]")


def calculate_action_economics(
    base_receipts: np.ndarray,
    segments: list[str],
    offer_depths: list[float],
    uplift_by_segment: dict,
    scenario: dict,
    uplift_scale: float = 1.0,
) -> dict[str, np.ndarray]:
    base = np.asarray(base_receipts, dtype=float)
    if base.ndim != 1 or not np.isfinite(base).all() or (base < 0).any():
        raise ValueError("base_receipts must be a finite nonnegative vector")
    if len(segments) != len(base):
        raise ValueError("segments must align with base_receipts")
    offer_count = len(offer_depths)
    uplift = np.array([
        [float(x) for x in uplift_by_segment[segment]]
        for segment in segments
    ], dtype=float)
    if uplift.shape != (len(base), offer_count):
        raise ValueError("Uplift matrix does not align with customers and offers")
    uplift *= float(scenario["uplift_multiplier"]) * float(uplift_scale)
    depth = np.asarray(offer_depths, dtype=float)[None, :]
    incremental_receipts = base[:, None] * uplift
    gross_profit_increment = incremental_receipts * float(scenario["gross_margin_rate"])
    discount_cost = depth * float(scenario["retailer_discount_funding_share"]) * (
        base[:, None] * float(scenario["existing_sales_redemption_share"])
        + incremental_receipts
    )
    variable_cost = incremental_receipts * float(scenario["incremental_variable_cost_rate"])
    campaign_cost = np.full_like(incremental_receipts, float(scenario["campaign_cost_per_contact"]))
    contribution = gross_profit_increment - discount_cost - variable_cost - campaign_cost
    promo_spend = discount_cost + campaign_cost
    return {
        "incremental_receipts": incremental_receipts,
        "gross_profit_increment": gross_profit_increment,
        "discount_cost": discount_cost,
        "variable_cost": variable_cost,
        "campaign_cost": campaign_cost,
        "incremental_contribution": contribution,
        "promo_spend": promo_spend,
    }


def solve_optimizer(
    incremental_contribution: np.ndarray,
    promo_spend: np.ndarray,
    budget_cap: float,
    contact_cap: int,
    time_limit_seconds: float = 30.0,
) -> list[tuple[int, int]]:
    contribution = np.asarray(incremental_contribution, dtype=float)
    spend = np.asarray(promo_spend, dtype=float)
    if contribution.ndim != 2 or contribution.shape != spend.shape:
        raise ValueError("Contribution and spend matrices must have matching 2D shapes")
    if not np.isfinite(contribution).all() or not np.isfinite(spend).all():
        raise ValueError("Optimization matrices must be finite")
    if (spend < 0).any() or budget_cap < 0 or contact_cap < 0:
        raise ValueError("Spend and allocation caps cannot be negative")
    customers, offers = contribution.shape
    if customers == 0 or offers == 0 or contact_cap == 0 or budget_cap == 0:
        return []
    nvars = customers * offers
    rows, cols, data = [], [], []
    for i in range(customers):
        for j in range(offers):
            variable = i * offers + j
            rows.append(i); cols.append(variable); data.append(1.0)
            rows.append(customers); cols.append(variable); data.append(float(spend[i, j]))
            rows.append(customers + 1); cols.append(variable); data.append(1.0)
    matrix = coo_matrix((data, (rows, cols)), shape=(customers + 2, nvars)).tocsr()
    lower = np.full(customers + 2, -np.inf, dtype=float)
    upper = np.concatenate([np.ones(customers), [float(budget_cap), float(contact_cap)]])
    result = milp(
        c=-contribution.reshape(-1),
        integrality=np.ones(nvars, dtype=np.int32),
        bounds=Bounds(np.zeros(nvars), np.ones(nvars)),
        constraints=LinearConstraint(matrix, lower, upper),
        options={"time_limit": float(time_limit_seconds), "mip_rel_gap": 0.001},
    )
    if result.x is None or not result.success:
        raise RuntimeError("Phase 8 MILP failed: " + str(result.message))
    allocation = result.x.reshape(customers, offers)
    selected = []
    for i in range(customers):
        for j in range(offers):
            if allocation[i, j] > 0.5:
                selected.append((i, j))
    if len(selected) > contact_cap:
        raise RuntimeError("MILP exceeded contact cap")
    if sum(spend[i, j] for i, j in selected) > budget_cap + 1e-6:
        raise RuntimeError("MILP exceeded budget cap")
    if len({i for i, _ in selected}) != len(selected):
        raise RuntimeError("MILP assigned multiple offers to one customer")
    if any(contribution[i, j] <= 0 for i, j in selected):
        raise RuntimeError("MILP selected a non-positive expected contribution")
    return selected


def select_fixed_offer(
    promo_spend: np.ndarray,
    offer_index: int,
    budget_cap: float,
    contact_cap: int,
    order: list[int],
) -> list[tuple[int, int]]:
    selected: list[tuple[int, int]] = []
    budget_used = 0.0
    for customer in order:
        if len(selected) >= contact_cap:
            break
        cost = float(promo_spend[customer, offer_index])
        if budget_used + cost <= budget_cap + 1e-9:
            selected.append((int(customer), int(offer_index)))
            budget_used += cost
    return selected


def summarize_policy(name: str, selected, economics: dict, offer_depths: list[float],
                     budget_cap: float, contact_cap: int, population_count: int) -> dict:
    if selected:
        rows = np.asarray([i for i, _ in selected], dtype=int)
        cols = np.asarray([j for _, j in selected], dtype=int)
        sums = {key: float(np.sum(values[rows, cols])) for key, values in economics.items()}
        mix = {
            f"{float(depth):.0%}": int(np.sum(cols == j))
            for j, depth in enumerate(offer_depths) if np.any(cols == j)
        }
    else:
        sums = {key: 0.0 for key in economics}
        mix = {}
    contacts = len(selected)
    return {
        "policy": name,
        "contacts": contacts,
        "eligible_population": int(population_count),
        "contact_cap": int(contact_cap),
        "contact_share": contacts / population_count if population_count else 0.0,
        "promo_budget_cap": float(budget_cap),
        "promo_spend": sums["promo_spend"],
        "budget_remaining": float(max(0.0, budget_cap - sums["promo_spend"])),
        "budget_utilization": sums["promo_spend"] / budget_cap if budget_cap > 0 else 0.0,
        "incremental_receipts_assumption": sums["incremental_receipts"],
        "gross_profit_increment_assumption": sums["gross_profit_increment"],
        "discount_cost_assumption": sums["discount_cost"],
        "incremental_variable_cost_assumption": sums["variable_cost"],
        "campaign_cost_assumption": sums["campaign_cost"],
        "expected_incremental_contribution_scenario": sums["incremental_contribution"],
        "offer_mix": mix,
    }


def jaccard(left: set[int], right: set[int]) -> float | None:
    union = left | right
    # Two empty allocations contain no evidence of customer-level stability.
    return float(len(left & right) / len(union)) if union else None


def break_even_uplift_summary(
    base_receipts: np.ndarray, segments: list[str], offer_depths: list[float],
    uplift_by_segment: dict, scenario: dict, uplift_scale: float = 1.0,
) -> list[dict]:
    rows = []
    margin = float(scenario["gross_margin_rate"])
    variable = float(scenario["incremental_variable_cost_rate"])
    redemption = float(scenario["existing_sales_redemption_share"])
    funding = float(scenario["retailer_discount_funding_share"])
    campaign = float(scenario["campaign_cost_per_contact"])
    for segment in ("low", "medium", "high"):
        mask = np.asarray([value == segment for value in segments], dtype=bool)
        for j, depth in enumerate(offer_depths):
            base_uplift = float(uplift_by_segment[segment][j]) * float(scenario["uplift_multiplier"])
            coefficient = margin - depth * funding - variable
            if not mask.any() or base_uplift <= 0 or coefficient <= 0:
                thresholds = np.array([], dtype=float)
            else:
                base = np.asarray(base_receipts, dtype=float)[mask]
                positive = base > 0
                base = base[positive]
                thresholds = (depth * funding * base * redemption + campaign) / (
                    base * base_uplift * coefficient
                ) if len(base) else np.array([], dtype=float)
            if len(thresholds):
                rows.append({
                    "segment": segment,
                    "offer_depth": float(depth),
                    "customer_offer_pairs": int(len(thresholds)),
                    "break_even_uplift_multiplier_p25": float(np.quantile(thresholds, 0.25)),
                    "break_even_uplift_multiplier_median": float(np.median(thresholds)),
                    "break_even_uplift_multiplier_p75": float(np.quantile(thresholds, 0.75)),
                    "pairs_positive_at_current_multiplier": int(np.sum(thresholds <= 1.0)),
                })
            else:
                rows.append({
                    "segment": segment, "offer_depth": float(depth),
                    "customer_offer_pairs": 0,
                    "break_even_uplift_multiplier_p25": None,
                    "break_even_uplift_multiplier_median": None,
                    "break_even_uplift_multiplier_p75": None,
                    "pairs_positive_at_current_multiplier": 0,
                })
    return rows


def _policy_value(selected, economics: dict) -> float:
    if not selected:
        return 0.0
    return float(sum(economics["incremental_contribution"][i, j] for i, j in selected))


def run(input_path: Path, freeze_path: Path, assumptions_path: Path, output_dir: Path,
        seed: int = 20261211) -> dict:
    from lifetimes import BetaGeoFitter

    freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    if freeze.get("freeze_id") != FREEZE_ID:
        raise ValueError("Unexpected Phase 4B freeze identifier")
    if freeze["source"]["sha256"] != sha256_file(input_path):
        raise ValueError("Phase 2E input hash differs from the frozen Phase 4B source")
    split = freeze["split"]
    train_end_day = int(split["train_end_day"])
    horizon = int(split["forecast_horizon_day_index_difference"])
    config = json.loads(assumptions_path.read_text(encoding="utf-8"))
    validate_assumptions(config)
    if config.get("assumption_notice") is None:
        raise ValueError("Phase 8 assumptions must carry an explicit scenario-only notice")
    forecast_reference = config.get("forecast_reference", {})
    frozen_reference = {
        "freeze_id": FREEZE_ID,
        "development_cutoff_day_inclusive": train_end_day,
        "forecast_horizon_day_index_units": horizon,
        "purchase_days_model": "BG/NBD",
        "bg_nbd_penalizer": float(freeze["selection"]["bg_nbd_penalizer"]),
        "receipt_model": "historical_rate_x_customer_mean",
    }
    for key, value in frozen_reference.items():
        if forecast_reference.get(key) != value:
            raise ValueError(f"Phase 8 forecast reference mismatch for {key}")

    connection = duckdb.connect()
    connection.execute("SET threads=2")
    connection.execute("SET memory_limit='4GB'")
    connection.execute("SET preserve_insertion_order=false")
    connection.execute(f"CREATE VIEW tx AS SELECT * FROM read_parquet({sqlq(input_path)})")
    columns = {row[0] for row in connection.execute("DESCRIBE tx").fetchall()}
    required = {
        "household_key", "DAY", "PRODUCT_ID", "QUANTITY", "SALES_VALUE",
        "customer_receipt_value_eligible", "within_product_unit_demand_eligible",
        "DEPARTMENT", "COMMODITY_DESC",
    }
    if required - columns:
        raise ValueError("Phase 2E schema missing: " + ", ".join(sorted(required - columns)))

    development_day_values = [
        int(row[0]) for row in connection.execute(f"""
            SELECT DISTINCT try_cast(DAY AS BIGINT)
            FROM tx
            WHERE try_cast(DAY AS BIGINT) IS NOT NULL
              AND try_cast(DAY AS BIGINT) <= {train_end_day}
            ORDER BY 1
        """).fetchall()
    ]
    category_daily = connection.execute(f"""
        SELECT try_cast(DAY AS BIGINT) AS day_index,
               coalesce(nullif(trim(DEPARTMENT), ''), 'Unknown department') AS department,
               coalesce(nullif(trim(COMMODITY_DESC), ''), 'Unknown commodity') AS commodity,
               sum(try_cast(SALES_VALUE AS DOUBLE)) AS retailer_receipts
        FROM tx
        WHERE customer_receipt_value_eligible = true
          AND product_analytical_class = 'classified_merchandise'
          AND nullif(trim(household_key), '') IS NOT NULL
          AND try_cast(DAY AS BIGINT) <= {train_end_day}
        GROUP BY 1, 2, 3
        ORDER BY 2, 3, 1
    """).fetchdf()

    # The only transaction predicate used below is DAY <= the frozen 85% cutoff.
    # No final-holdout transaction or customer-level outcome is queried.
    events = connection.execute(f"""
        SELECT household_key, try_cast(DAY AS BIGINT) AS day_index,
               sum(try_cast(SALES_VALUE AS DOUBLE)) AS receipts
        FROM tx
        WHERE customer_receipt_value_eligible = true
          AND nullif(trim(household_key), '') IS NOT NULL
          AND try_cast(DAY AS BIGINT) <= {train_end_day}
        GROUP BY household_key, try_cast(DAY AS BIGINT)
        HAVING sum(try_cast(SALES_VALUE AS DOUBLE)) > 0
    """).fetchdf()
    events["household_key"] = events["household_key"].astype(str)
    events["day_index"] = pd.to_numeric(events["day_index"], errors="raise").astype("int64")
    events["receipts"] = pd.to_numeric(events["receipts"], errors="raise").astype(float)

    category = connection.execute(f"""
        SELECT coalesce(nullif(trim(DEPARTMENT), ''), 'Unknown department') AS department,
               coalesce(nullif(trim(COMMODITY_DESC), ''), 'Unknown commodity') AS commodity,
               count(*) AS receipt_transactions,
               count(DISTINCT household_key) AS households,
               sum(try_cast(SALES_VALUE AS DOUBLE)) AS retailer_receipts
        FROM tx
        WHERE customer_receipt_value_eligible = true
          AND product_analytical_class = 'classified_merchandise'
          AND nullif(trim(household_key), '') IS NOT NULL
          AND try_cast(DAY AS BIGINT) <= {train_end_day}
        GROUP BY 1, 2
        ORDER BY retailer_receipts DESC
    """).fetchdf()
    category["receipt_share"] = category["retailer_receipts"] / category["retailer_receipts"].sum()
    category.to_csv(output_dir / "phase8_product_category_intelligence.csv", index=False)

    product_category_forecast, product_forecast_summary = forecast_category_sales(
        category_daily, development_day_values, horizon
    )
    product_category_forecast.to_csv(
        output_dir / "phase8_product_category_forecast.csv", index=False
    )

    products = connection.execute(f"""
        SELECT PRODUCT_ID,
               any_value(coalesce(nullif(trim(DEPARTMENT), ''), 'Unknown department')) AS department,
               any_value(coalesce(nullif(trim(COMMODITY_DESC), ''), 'Unknown commodity')) AS commodity,
               count(*) FILTER(WHERE customer_receipt_value_eligible = true) AS receipt_transactions,
               count(DISTINCT household_key) FILTER(WHERE customer_receipt_value_eligible = true) AS households,
               sum(try_cast(SALES_VALUE AS DOUBLE)) FILTER(WHERE customer_receipt_value_eligible = true) AS retailer_receipts,
               sum(try_cast(QUANTITY AS DOUBLE)) FILTER(WHERE within_product_unit_demand_eligible = true) AS native_quantity_sum,
               count(*) FILTER(WHERE within_product_unit_demand_eligible = true) AS unit_eligible_transactions
        FROM tx
        WHERE try_cast(DAY AS BIGINT) <= {train_end_day}
          AND product_analytical_class = 'classified_merchandise'
        GROUP BY PRODUCT_ID
        HAVING count(*) FILTER(WHERE customer_receipt_value_eligible = true) > 0
        ORDER BY retailer_receipts DESC
        LIMIT {int(config.get("output_top_product_limit", 50))}
    """).fetchdf()
    products["receipt_share_of_top_limit"] = products["retailer_receipts"] / products["retailer_receipts"].sum()
    products.to_csv(output_dir / "phase8_top_products_by_receipts.csv", index=False)

    excluded_product_classes = connection.execute(f"""
        SELECT product_analytical_class,
               count(*) AS receipt_transactions,
               count(DISTINCT household_key) AS households,
               sum(try_cast(SALES_VALUE AS DOUBLE)) AS retailer_receipts
        FROM tx
        WHERE customer_receipt_value_eligible = true
          AND product_analytical_class <> 'classified_merchandise'
          AND try_cast(DAY AS BIGINT) <= {train_end_day}
        GROUP BY product_analytical_class
        ORDER BY retailer_receipts DESC
    """).fetchdf()
    top_department = connection.execute(f"""
        WITH customer_department AS (
          SELECT household_key, DEPARTMENT,
                 sum(try_cast(SALES_VALUE AS DOUBLE)) AS department_receipts
          FROM tx
          WHERE customer_receipt_value_eligible = true
            AND product_analytical_class = 'classified_merchandise'
            AND nullif(trim(household_key), '') IS NOT NULL
            AND try_cast(DAY AS BIGINT) <= {train_end_day}
          GROUP BY household_key, DEPARTMENT
        )
        SELECT household_key,
               arg_max(coalesce(nullif(trim(DEPARTMENT), ''), 'Unknown department'),
                       department_receipts) AS top_department
        FROM customer_department GROUP BY household_key
    """).fetchdf()
    connection.close()

    if events.empty:
        raise RuntimeError("No eligible household purchase-day events before frozen cutoff")
    if int(events["day_index"].max()) > train_end_day:
        raise RuntimeError("Customer events crossed the frozen development boundary")

    customers = build_customer_history(events, train_end_day)
    if len(customers) < 100:
        raise RuntimeError("Too few eligible customer histories for Phase 8")
    penalizer = float(freeze["selection"]["bg_nbd_penalizer"])
    model = BetaGeoFitter(penalizer_coef=penalizer)
    model.fit(
        customers["frequency"].to_numpy(dtype=np.int64),
        customers["recency"].to_numpy(dtype=np.float64),
        customers["T"].to_numpy(dtype=np.float64),
        verbose=False,
    )
    if not np.isfinite(model.params_.to_numpy(dtype=float)).all() or (model.params_.to_numpy(dtype=float) <= 0).any():
        raise RuntimeError("Frozen BG/NBD fit returned invalid parameters")

    purchase_forecast = bg_nbd_predict(
        model, customers["frequency"], customers["recency"], customers["T"], float(horizon)
    )
    historical_purchase_forecast = (
        customers["frequency"].to_numpy(dtype=float)
        / customers["T"].to_numpy(dtype=float) * float(horizon)
    )
    receipt_forecast = (
        historical_purchase_forecast
        * customers["mean_day_receipts"].to_numpy(dtype=float)
    )
    customers["forecast_purchase_days"] = purchase_forecast
    customers["forecast_receipts"] = receipt_forecast
    customers["days_since_last_purchase"] = train_end_day - customers["last_day"]
    customers = customers.merge(top_department, on="household_key", how="left")
    customers = make_value_segments(customers)
    customers["household_key"] = customers["household_key"].astype(str)

    # Forecast-horizon contribution proxy only: no realized customer profit ledger exists.
    base_scenario = config["scenarios"]["base"]
    customers["forecast_horizon_contribution_proxy_scenario"] = (
        customers["forecast_receipts"]
        * (float(base_scenario["gross_margin_rate"]) - float(base_scenario["incremental_variable_cost_rate"]))
    )
    customer_summary = customers.groupby("forecast_value_segment", as_index=False).agg(
        households=("household_key", "size"),
        observed_retailer_receipts=("observed_receipts", "sum"),
        predicted_purchase_days=("forecast_purchase_days", "sum"),
        predicted_retailer_receipts=("forecast_receipts", "sum"),
        mean_predicted_receipts=("forecast_receipts", "mean"),
        mean_purchase_days_in_development=("purchase_days", "mean"),
        mean_days_since_last_purchase=("days_since_last_purchase", "mean"),
        forecast_horizon_contribution_proxy_scenario=("forecast_horizon_contribution_proxy_scenario", "sum"),
    )
    customer_summary["receipt_share_of_forecast"] = (
        customer_summary["predicted_retailer_receipts"]
        / max(float(customers["forecast_receipts"].sum()), 1e-12)
    )
    customer_summary.to_csv(output_dir / "phase8_customer_segment_summary.csv", index=False)

    private_output_dir = output_dir.parent / "phase8_private"
    private_output_dir.mkdir(parents=True, exist_ok=True)
    private_profiles = customers.loc[
        customers["forecast_receipts"] > 0,
        ["forecast_receipts", "forecast_value_segment"],
    ].rename(columns={
        "forecast_receipts": "forecast_receipts",
        "forecast_value_segment": "segment",
    }).copy()
    if not bool(private_profiles["segment"].isin(["low", "medium", "high"]).all()):
        raise RuntimeError("Private optimization profiles contain an unexpected customer segment")
    private_profiles.to_csv(
        private_output_dir / "optimization_inputs.csv.gz",
        index=False, compression="gzip",
    )

    eligible = customers.loc[customers["forecast_receipts"] > 0].copy().reset_index(drop=True)
    if eligible.empty:
        raise RuntimeError("No customers have positive forecast receipts for the decision population")
    base_receipts = eligible["forecast_receipts"].to_numpy(dtype=float)
    segments = eligible["forecast_value_segment"].astype(str).tolist()
    offer_depths = [float(value) for value in config["offer_depths"]]
    budget_cap = float(base_receipts.sum()) * float(config["budget_share_of_forecast_receipts"])
    contact_cap = min(len(eligible), int(math.floor(len(eligible) * float(config["maximum_contact_share"]))))
    if contact_cap < 1:
        raise RuntimeError("Contact cap is zero for the eligible customer population")
    benchmark_index = int(np.argmin(np.abs(np.asarray(offer_depths) - float(config["benchmark_offer_depth"]))))
    random_order = np.random.default_rng(seed).permutation(len(eligible)).tolist()
    high_value_order = np.argsort(-base_receipts).tolist()
    rfm_order = eligible["rfm_priority_score"].sort_values(ascending=False).index.tolist()

    policy_rows = []
    selected_by_scenario: dict[str, set[int]] = {}
    scenario_optima: dict[str, float] = {}
    for scenario_name, scenario in config["scenarios"].items():
        economics = calculate_action_economics(
            base_receipts, segments, offer_depths,
            config["base_uplift_by_segment_and_depth"], scenario,
        )
        random_selected = select_fixed_offer(
            economics["promo_spend"], benchmark_index, budget_cap, contact_cap, random_order
        )
        high_selected = select_fixed_offer(
            economics["promo_spend"], benchmark_index, budget_cap, contact_cap, high_value_order
        )
        rfm_selected = select_fixed_offer(
            economics["promo_spend"], benchmark_index, budget_cap, contact_cap, rfm_order
        )
        optimized_selected = solve_optimizer(
            economics["incremental_contribution"], economics["promo_spend"],
            budget_cap, contact_cap, float(config["optimizer_time_limit_seconds"]),
        )
        selections = {
            "no_action": [],
            "random_uniform_5pct": random_selected,
            "forecast_value_5pct": high_selected,
            "rfm_priority_5pct": rfm_selected,
            "scenario_milp": optimized_selected,
        }
        scenario_summaries = {}
        for policy_name, selection in selections.items():
            economics_values = {
                key: economics[key]
                for key in (
                    "incremental_receipts", "gross_profit_increment", "discount_cost",
                    "variable_cost", "campaign_cost", "incremental_contribution", "promo_spend",
                )
            }
            summary = summarize_policy(
                policy_name, selection, economics_values, offer_depths,
                budget_cap, contact_cap, len(eligible),
            )
            scenario_summaries[policy_name] = summary
        optimum = float(scenario_summaries["scenario_milp"]["expected_incremental_contribution_scenario"])
        scenario_optima[scenario_name] = optimum
        selected_by_scenario[scenario_name] = {i for i, _ in optimized_selected}
        for policy_name, summary in scenario_summaries.items():
            summary["scenario"] = scenario_name
            summary["policy_regret_vs_scenario_milp"] = (
                optimum - float(summary["expected_incremental_contribution_scenario"])
            )
            summary["regret_interpretation"] = (
                "Scenario-model difference from the MILP optimum under the same assumed response and cost inputs; not empirical policy regret."
            )
            policy_rows.append(summary)

    stability_rows = []
    scenario_names = list(selected_by_scenario)
    for i, left in enumerate(scenario_names):
        for right in scenario_names[i + 1:]:
            a, b = selected_by_scenario[left], selected_by_scenario[right]
            stability_rows.append({
                "scenario_left": left,
                "scenario_right": right,
                "left_contacts": len(a),
                "right_contacts": len(b),
                "selected_customer_jaccard": jaccard(a, b),
                "stability_status": (
                    "not_informative_no_offers_selected"
                    if not (a | b)
                    else "measured_scenario_set_overlap"
                ),
                "interpretation": "Overlap of optimizer-selected customer sets under different illustrative scenarios; empty allocations are not interpreted as perfect stability and no result is empirical response stability.",
            })
    pd.DataFrame(stability_rows).to_csv(output_dir / "phase8_decision_stability.csv", index=False)

    sensitivity_rows = []
    sensitivity_scenario = dict(config["scenarios"]["base"])
    sensitivity_grid = [float(x) for x in config["uplift_sensitivity_multipliers"]]
    for scale in sensitivity_grid:
        economics = calculate_action_economics(
            base_receipts, segments, offer_depths,
            config["base_uplift_by_segment_and_depth"], sensitivity_scenario,
            uplift_scale=scale,
        )
        selected = solve_optimizer(
            economics["incremental_contribution"], economics["promo_spend"],
            budget_cap, contact_cap, float(config["optimizer_time_limit_seconds"]),
        )
        contribution = _policy_value(selected, economics)
        spend = float(sum(economics["promo_spend"][i, j] for i, j in selected))
        sensitivity_rows.append({
            "base_scenario_uplift_scale": scale,
            "selected_contacts": len(selected),
            "expected_incremental_contribution_scenario": contribution,
            "promo_spend": spend,
            "budget_utilization": spend / budget_cap if budget_cap else 0.0,
            "offer_mix": {
                f"{depth:.0%}": sum(1 for _, offer_index in selected if offer_depths[offer_index] == depth)
                for depth in offer_depths
            },
        })
    pd.DataFrame(sensitivity_rows).to_csv(output_dir / "phase8_uplift_sensitivity.csv", index=False)
    break_even = break_even_uplift_summary(
        base_receipts, segments, offer_depths,
        config["base_uplift_by_segment_and_depth"], sensitivity_scenario,
    )
    pd.DataFrame(break_even).to_csv(output_dir / "phase8_break_even_uplift.csv", index=False)

    policy_frame = pd.DataFrame(policy_rows)
    policy_frame.to_csv(output_dir / "phase8_scenario_policy_comparison.csv", index=False)
    category_top = json.loads(category.head(10).to_json(orient="records"))
    product_top = json.loads(products.head(10).to_json(orient="records"))
    positive_sensitivity = [
        row["base_scenario_uplift_scale"] for row in sensitivity_rows
        if row["expected_incremental_contribution_scenario"] > 0 and row["selected_contacts"] > 0
    ]
    summary = {
        "phase": "8",
        "version": "1.1.2",
        "status": "completed_customer_product_and_scenario_decision_analysis",
        "source": {
            "input_file": input_path.name,
            "sha256": sha256_file(input_path),
            "phase2e_transaction_rows": int(freeze["source"]["expected_transaction_rows"]),
            "development_day_cutoff_inclusive": train_end_day,
            "forecast_horizon_day_index_units": horizon,
            "final_holdout_rows_queried": False,
        },
        "frozen_forecasting_models": {
            "purchase_days": "BG/NBD",
            "bg_nbd_penalizer": penalizer,
            "retailer_receipts": "historical_rate_x_customer_mean",
            "forecast_receipts_formula": "frequency / T * 107 DAY-index units * household mean eligible retailer receipts per purchase-day",
            "holdout_validation": "Final chronological holdout was consumed once in Phase 4B and is not accessed by Phase 8.",
        },
        "customer_intelligence": {
            "scored_households": int(len(customers)),
            "positive_forecast_decision_population": int(len(eligible)),
            "zero_forecast_households_excluded_from_promotion_allocation": int((customers["forecast_receipts"] <= 0).sum()),
            "customer_level_profiles_exported": False,
            "value_segment_definitions": "Terciles of forecast retailer receipts among positive-forecast households; zero-forecast history-only households form a separate group.",
            "customer_affinity": "Highest observed department receipts in the 604-day development window; descriptive, not a preference causal estimate.",
        },
        "product_forecasting": product_forecast_summary,
        "product_intelligence": {
            "category_rows": int(len(category)),
            "product_rows": int(len(products)),
            "category_rank_basis": "Positive eligible SALES_VALUE retailer receipts for classified merchandise only",
            "product_rank_basis": "Positive eligible SALES_VALUE retailer receipts for classified merchandise only",
            "excluded_nonmerchandise_receipt_classes": json.loads(excluded_product_classes.to_json(orient="records")),
            "native_quantity_policy": "Quantity is retained only for rows flagged within_product_unit_demand_eligible and reported within each PRODUCT_ID; no cross-product unit comparison is made.",
            "top_categories_by_receipts": category_top,
            "top_products_by_receipts": product_top,
        },
        "economics": {
            "assumption_notice": config["assumption_notice"],
            "forecast_horizon_contribution_proxy": "Predicted retailer receipts multiplied by assumed gross margin less assumed incremental variable cost; excludes promotion discount and campaign cost and is not observed contribution profit.",
            "promotion_contribution_formula": "assumed incremental receipts * gross margin - discount funding on assumed redeemed baseline and incremental sales - incremental variable cost - campaign cost",
            "budget_cap": budget_cap,
            "budget_share_of_decision_population_forecast_receipts": float(config["budget_share_of_forecast_receipts"]),
            "contact_cap": contact_cap,
            "offer_depths": offer_depths,
            "base_uplift_by_segment_and_depth": config["base_uplift_by_segment_and_depth"],
            "scenarios": config["scenarios"],
        },
        "decision_evaluation": {
            "policies": ["no_action", "random_uniform_5pct", "forecast_value_5pct", "rfm_priority_5pct", "scenario_milp"],
            "scenario_optimum_incremental_contribution": scenario_optima,
            "policy_regret_definition": "Scenario-model contribution gap versus MILP allocation under the same assumed inputs; not observed/causal policy regret.",
            "decision_stability_definition": "Jaccard overlap of selected customer sets across illustrative scenario optimizations.",
            "sensitivity_grid": sensitivity_rows,
            "smallest_tested_base_uplift_scale_with_positive_allocation": min(positive_sensitivity) if positive_sensitivity else None,
            "break_even_uplift_summaries": break_even,
        },
        "export_policy": {
            "household_identifiers_exported": False,
            "household_level_predictions_exported": False,
            "household_level_offer_allocations_exported": False,
            "public_outputs_aggregate_only": True,
        },
        "private_storage": {
            "file": "optimization_inputs.csv.gz",
            "row_count": int(len(private_profiles)),
            "columns": ["forecast_receipts", "segment"],
            "contains_household_identifiers": False,
            "contains_individual_forecast_values": True,
            "included_in_public_github_artifact": False,
            "purpose": "Allows the dashboard runtime, using a restricted read-only object-storage credential, to rerun an aggregate-only scenario optimizer without exporting customer assignments.",
        },
        "limitations": [
            "Forecast targets eligible SALES_VALUE retailer receipts, not customer-paid spend, gross margin or lifetime customer profit.",
            "Phase 4B holdout receipt error increased relative to rolling-origin development metrics; Phase 8 inherits that uncertainty.",
            "Single purchase-day customers have zero prediction under the frozen historical purchase-rate receipt baseline and are excluded from the offer population.",
            "Product-category receipts are descriptive revenue proxies; product gross margin and full product cost are unavailable.",
            "Within-product quantities are not comparable across PRODUCT_ID values because unit harmonization is not established.",
            "Offer response, redemption, margin, variable operating costs, discount funding and campaign cost are illustrative assumptions, not causal estimates or retailer financial records.",
            "Coupon and causal exposure data are not used to estimate treatment effects.",
            "Scenario policy regret and decision stability are simulation diagnostics, not empirical policy performance.",
            "No dashboard is built in this analytical phase.",
        ],
    }
    (output_dir / "phase8_summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False, default=str), encoding="utf-8"
    )
    print(json.dumps({
        "phase": summary["phase"],
        "status": summary["status"],
        "scored_households": summary["customer_intelligence"]["scored_households"],
        "decision_population": summary["customer_intelligence"]["positive_forecast_decision_population"],
        "top_categories": category_top[:5],
        "scenario_optimum_incremental_contribution": scenario_optima,
        "smallest_tested_positive_uplift_scale": summary["decision_evaluation"]["smallest_tested_base_uplift_scale_with_positive_allocation"],
        "outputs_aggregate_only": True,
    }, indent=2, allow_nan=False, default=str))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/phase2e/transaction_analytics_contract.parquet")
    parser.add_argument("--freeze", default="data/reference/phase4b_holdout_freeze.json")
    parser.add_argument("--assumptions", default="data/reference/phase8_assumptions.json")
    parser.add_argument("--output-dir", default="reports/phase8")
    parser.add_argument("--seed", type=int, default=20261211)
    args = parser.parse_args()
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    run(Path(args.input), Path(args.freeze), Path(args.assumptions), output_dir, args.seed)


if __name__ == "__main__":
    main()