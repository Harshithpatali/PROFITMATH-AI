#!/usr/bin/env python3
"""Assumption-driven contribution-profit allocation; not causal ROI."""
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


def q(path: Path) -> str:
    return "'" + str(path.resolve()).replace("'", "''") + "'"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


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
    scenarios = config.get("scenarios", {})
    if not scenarios:
        raise ValueError("At least one scenario is required")
    required = {
        "uplift_multiplier", "gross_margin_rate", "incremental_variable_cost_rate",
        "existing_sales_redemption_share", "retailer_discount_funding_share",
        "campaign_cost_per_contact",
    }
    for name, values in scenarios.items():
        missing = required - set(values)
        if missing:
            raise ValueError(f"Scenario {name} missing: {sorted(missing)}")
        for key in required:
            if float(values[key]) < 0:
                raise ValueError(f"Scenario {name}.{key} cannot be negative")
    if not 0 < float(config["budget_share_of_forecast_receipts"]) <= 1:
        raise ValueError("budget_share_of_forecast_receipts must be in (0,1]")
    if not 0 < float(config["maximum_contact_share"]) <= 1:
        raise ValueError("maximum_contact_share must be in (0,1]")
    if float(config["benchmark_offer_depth"]) not in [float(x) for x in depths]:
        raise ValueError("benchmark_offer_depth must appear in offer_depths")


def compute_action_economics(base_receipts, segments, offer_depths, config, scenario):
    base = np.asarray(base_receipts, dtype=float)
    if base.ndim != 1 or not np.isfinite(base).all() or (base < 0).any():
        raise ValueError("base_receipts must be a finite nonnegative vector")
    if len(segments) != len(base):
        raise ValueError("segments must align with base_receipts")
    uplift = np.array([
        [float(x) for x in config["base_uplift_by_segment_and_depth"][segment]]
        for segment in segments
    ], dtype=float)
    uplift *= float(scenario["uplift_multiplier"])
    depth = np.asarray(offer_depths, dtype=float)[None, :]
    incremental_receipts = base[:, None] * uplift
    gross_profit = incremental_receipts * float(scenario["gross_margin_rate"])
    discount_cost = depth * float(scenario["retailer_discount_funding_share"]) * (
        base[:, None] * float(scenario["existing_sales_redemption_share"])
        + incremental_receipts
    )
    variable_cost = incremental_receipts * float(scenario["incremental_variable_cost_rate"])
    campaign_cost = np.full_like(incremental_receipts, float(scenario["campaign_cost_per_contact"]))
    contribution = gross_profit - discount_cost - variable_cost - campaign_cost
    promo_spend = discount_cost + campaign_cost
    return {
        "incremental_receipts": incremental_receipts,
        "gross_profit_increment": gross_profit,
        "discount_cost": discount_cost,
        "variable_cost": variable_cost,
        "campaign_cost": campaign_cost,
        "incremental_contribution": contribution,
        "promo_spend": promo_spend,
    }


def solve_optimizer(incremental_contribution, promo_spend, budget_cap, contact_cap, time_limit_seconds=30.0):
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
        raise RuntimeError("MILP optimizer did not solve: " + str(result.message))
    allocation = result.x.reshape(customers, offers)
    selected = []
    for i in range(customers):
        j = int(np.argmax(allocation[i]))
        if allocation[i, j] > 0.5:
            selected.append((i, j))
    if len(selected) > contact_cap:
        raise RuntimeError("Optimizer exceeded the contact cap")
    if sum(spend[i, j] for i, j in selected) > budget_cap + 1e-6:
        raise RuntimeError("Optimizer exceeded the promotional budget")
    if len({i for i, _ in selected}) != len(selected):
        raise RuntimeError("Optimizer assigned multiple offers to a customer")
    return selected


def select_fixed_offer(base_receipts, promo_spend, offer_index, budget_cap, contact_cap, strategy, seed):
    count = len(base_receipts)
    if strategy == "uniform":
        order = np.random.default_rng(seed).permutation(count).tolist()
    elif strategy == "high_value":
        order = np.argsort(-np.asarray(base_receipts, dtype=float)).tolist()
    else:
        raise ValueError("Unknown benchmark strategy")
    selected, budget_used = [], 0.0
    for customer in order:
        cost = float(promo_spend[customer, offer_index])
        if len(selected) >= contact_cap:
            break
        if budget_used + cost <= budget_cap + 1e-9:
            selected.append((int(customer), int(offer_index)))
            budget_used += cost
    return selected


def summarize_policy(name, selected, economics, offer_depths, budget_cap, contact_cap, population_count):
    if selected:
        rows = np.array([i for i, _ in selected], dtype=int)
        cols = np.array([j for _, j in selected], dtype=int)
        sums = {key: float(np.sum(values[rows, cols])) for key, values in economics.items()}
        mix = {
            f"{float(depth):.0%}": int(np.sum(cols == j))
            for j, depth in enumerate(offer_depths)
            if np.any(cols == j)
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
        "incremental_receipts_assumption": sums["incremental_receipts"],
        "gross_profit_increment_assumption": sums["gross_profit_increment"],
        "discount_cost_assumption": sums["discount_cost"],
        "incremental_variable_cost_assumption": sums["variable_cost"],
        "campaign_cost_assumption": sums["campaign_cost"],
        "expected_incremental_contribution_scenario": sums["incremental_contribution"],
        "offer_mix": mix,
    }


def run(input_path: Path, assumptions_path: Path, output_dir: Path, seed: int = 20261209) -> dict:
    if not input_path.is_file() or input_path.stat().st_size == 0:
        raise FileNotFoundError("Missing Phase 2E analytical contract Parquet")
    config = json.loads(assumptions_path.read_text(encoding="utf-8"))
    validate_assumptions(config)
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
            FROM tx WHERE try_cast(DAY AS BIGINT) IS NOT NULL ORDER BY 1
        """).fetchall()
    ]
    if len(days) < 100:
        raise ValueError("Insufficient distinct DAY values for scenario forecast")
    train_index = math.floor(len(days) * 0.75) - 1
    decision_index = math.floor(len(days) * 0.85) - 1
    train_end_day, decision_day = days[train_index], days[decision_index]
    horizon_days = decision_day - train_end_day
    if horizon_days <= 0:
        raise ValueError("Scenario forecast horizon must be positive")

    # Customer events stop at 85%; the final 15% is never queried at customer level.
    events = connection.execute(f"""
        SELECT household_key, try_cast(DAY AS BIGINT) AS day_index,
               sum(try_cast(SALES_VALUE AS DOUBLE)) AS receipts
        FROM tx
        WHERE customer_receipt_value_eligible = true
          AND nullif(trim(household_key), '') IS NOT NULL
          AND try_cast(DAY AS BIGINT) <= {decision_day}
        GROUP BY household_key, try_cast(DAY AS BIGINT)
        HAVING sum(try_cast(SALES_VALUE AS DOUBLE)) > 0
    """).fetchdf()
    connection.close()
    customers = events.groupby("household_key", as_index=False).agg(
        first_day=("day_index", "min"),
        last_day=("day_index", "max"),
        purchase_days=("day_index", "nunique"),
        retailer_receipts=("receipts", "sum"),
        mean_day_receipts=("receipts", "mean"),
    )
    customers["frequency"] = customers["purchase_days"] - 1
    customers["T"] = decision_day - customers["first_day"]
    prefilter_households = len(customers)
    customers = customers.loc[
        (customers["frequency"] > 0)
        & (customers["T"] > 0)
        & (customers["mean_day_receipts"] > 0)
        & np.isfinite(customers["mean_day_receipts"])
    ].copy()
    customers["base_forecast_receipts"] = (
        customers["frequency"] / customers["T"] * horizon_days * customers["mean_day_receipts"]
    )
    customers = customers.loc[
        np.isfinite(customers["base_forecast_receipts"])
        & (customers["base_forecast_receipts"] > 0)
    ].copy()
    if len(customers) < 30:
        raise ValueError("Fewer than 30 repeat customers eligible for scenario allocation")

    rank_share = customers["base_forecast_receipts"].rank(method="first", pct=True)
    customers["segment"] = np.where(
        rank_share <= 1 / 3, "low",
        np.where(rank_share <= 2 / 3, "medium", "high"),
    )
    base_receipts = customers["base_forecast_receipts"].to_numpy(dtype=float)
    segments = customers["segment"].tolist()
    offer_depths = [float(x) for x in config["offer_depths"]]
    benchmark_index = offer_depths.index(float(config["benchmark_offer_depth"]))
    total_base_receipts = float(base_receipts.sum())
    budget_cap = total_base_receipts * float(config["budget_share_of_forecast_receipts"])
    contact_cap = int(math.floor(len(customers) * float(config["maximum_contact_share"])))

    policy_rows, scenario_details = [], {}
    for number, (scenario_name, scenario) in enumerate(config["scenarios"].items()):
        economics = compute_action_economics(base_receipts, segments, offer_depths, config, scenario)
        optimized = solve_optimizer(
            economics["incremental_contribution"], economics["promo_spend"],
            budget_cap, contact_cap,
            time_limit_seconds=float(config.get("optimizer_time_limit_seconds", 30)),
        )
        uniform = select_fixed_offer(
            base_receipts, economics["promo_spend"], benchmark_index,
            budget_cap, contact_cap, "uniform", seed + number,
        )
        heuristic = select_fixed_offer(
            base_receipts, economics["promo_spend"], benchmark_index,
            budget_cap, contact_cap, "high_value", seed + number,
        )
        policies = [
            summarize_policy("no_action", [], economics, offer_depths, budget_cap, contact_cap, len(customers)),
            summarize_policy("uniform_offer", uniform, economics, offer_depths, budget_cap, contact_cap, len(customers)),
            summarize_policy("high_value_heuristic", heuristic, economics, offer_depths, budget_cap, contact_cap, len(customers)),
            summarize_policy("milp_optimized", optimized, economics, offer_depths, budget_cap, contact_cap, len(customers)),
        ]
        for row in policies:
            row["scenario"] = scenario_name
            row["assumption_based_not_observed"] = True
            policy_rows.append(row)
        best = max(policies, key=lambda row: row["expected_incremental_contribution_scenario"])
        scenario_details[scenario_name] = {
            "assumptions": {key: float(value) for key, value in scenario.items()},
            "budget_cap": float(budget_cap),
            "contact_cap": int(contact_cap),
            "best_scenario_policy": best["policy"],
            "best_scenario_contribution": best["expected_incremental_contribution_scenario"],
        }

    pd.DataFrame(policy_rows).to_csv(output_dir / "phase7_policy_comparison.csv", index=False)
    summary = {
        "phase": "7",
        "version": "1.0.0",
        "status": "scenario_based_contribution_profit_allocation",
        "source": {
            "input_file": input_path.name,
            "input_sha256": sha256_file(input_path),
            "assumptions_file": assumptions_path.name,
            "assumptions_sha256": sha256_file(assumptions_path),
            "distinct_day_values": len(days),
            "training_end_day_index": train_end_day,
            "decision_day_index": decision_day,
            "forecast_horizon_days": horizon_days,
            "customer_events_materialized_only_through_day": decision_day,
            "final_holdout_customer_rows_materialized": False,
        },
        "forecast_baseline": {
            "model": "historical_rate_x_customer_mean",
            "selection_source": "Phase 4B four-fold rolling-origin mean retailer-receipt MAE",
            "base_forecast_definition": "frequency / customer_age_days × forecast_horizon_days × mean household purchase-day retailer receipts",
            "scoreable_population": "Repeat customers with positive frequency and positive base forecast receipts",
            "eligible_repeat_customers": int(len(customers)),
            "pre_filter_households": int(prefilter_households),
            "excluded_from_offer_population": int(prefilter_households - len(customers)),
            "forecast_base_retailer_receipts": total_base_receipts,
        },
        "scenario_method": {
            "assumptions_are_observed_or_estimated": False,
            "response_uplifts_causal": False,
            "costs_actual_or_verified": False,
            "description": "All response uplifts, gross-margin rates, discount funding, redemption shares, variable costs and campaign costs are explicit scenario assumptions.",
            "contribution_formula": "incremental receipts × gross-margin rate − discount funding − incremental variable costs − campaign cost",
            "discount_funding_formula": "offer depth × retailer-funded share × (baseline receipts × assumed baseline redemption share + incremental receipts)",
            "budget_definition": "discount funding + campaign cost",
            "optimizer": "Binary MILP; at most one offer per customer; constrained by promo budget and maximum contacts.",
            "segments": "Equal-count low/medium/high groups formed from predicted base receipts only.",
        },
        "constraints": {
            "offer_depths": offer_depths,
            "benchmark_offer_depth": float(config["benchmark_offer_depth"]),
            "budget_share_of_forecast_receipts": float(config["budget_share_of_forecast_receipts"]),
            "promo_budget_cap": float(budget_cap),
            "maximum_contact_share": float(config["maximum_contact_share"]),
            "maximum_contacts": int(contact_cap),
        },
        "scenarios": scenario_details,
        "policy_comparison": policy_rows,
        "limitations": [
            "This is an assumption-driven scenario simulator, not an empirically identified causal uplift model.",
            "The dataset has no complete COGS, fulfilment, payment, service, returns or campaign-cost ledger.",
            "SALES_VALUE and the selected forecast are retailer receipts, not profit.",
            "The customer population excludes one-time buyers because the selected validated receipt baseline forecasts zero for frequency-zero customers.",
            "Replace the illustrative assumptions with retailer-approved finance inputs and experimentally supported response estimates before operational use.",
            "The final 15% of ordered DAY indices is kept sealed.",
        ],
        "outputs": [
            "phase7_scenario_profit_summary.json",
            "phase7_policy_comparison.csv",
        ],
    }
    (output_dir / "phase7_scenario_profit_summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8"
    )
    print(json.dumps({
        "eligible_repeat_customers": len(customers),
        "forecast_base_retailer_receipts": total_base_receipts,
        "scenario_policy_comparison": policy_rows,
        "final_holdout_customer_rows_materialized": False,
    }, indent=2, allow_nan=False))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/phase2e/transaction_analytics_contract.parquet")
    parser.add_argument("--assumptions", default="data/reference/profit_scenario_assumptions.json")
    parser.add_argument("--output-dir", default="reports/phase7")
    parser.add_argument("--seed", type=int, default=20261209)
    args = parser.parse_args()
    run(Path(args.input), Path(args.assumptions), Path(args.output_dir), args.seed)


if __name__ == "__main__":
    main()
