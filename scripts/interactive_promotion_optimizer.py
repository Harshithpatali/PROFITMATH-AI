"""Aggregate-only, interactive MILP optimizer for the Streamlit research dashboard."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix


def optimize_interactive_scenario(
    profiles: pd.DataFrame,
    uplift_schedule: dict,
    offer_depths: list[float],
    uplift_multiplier: float,
    gross_margin_rate: float,
    variable_cost_rate: float,
    existing_sales_redemption_share: float,
    discount_funding_share: float,
    campaign_cost_per_contact: float,
    budget_share: float,
    contact_share: float,
) -> dict:
    """Re-solve the MILP using identifier-free profiles; never return selected rows."""
    required = {"forecast_receipts", "segment", "rfm_priority_score"}
    if required - set(profiles.columns) or profiles.empty:
        raise ValueError("Optimization profiles are empty or have an unexpected schema")
    values = (
        uplift_multiplier, gross_margin_rate, variable_cost_rate,
        existing_sales_redemption_share, discount_funding_share,
        campaign_cost_per_contact, budget_share, contact_share,
    )
    if not np.isfinite(np.asarray(values, dtype=float)).all():
        raise ValueError("Scenario parameters must be finite")
    if not 0 <= uplift_multiplier <= 20:
        raise ValueError("Uplift multiplier must be between 0 and 20")
    for name, value in (
        ("gross margin", gross_margin_rate),
        ("variable cost", variable_cost_rate),
        ("redemption share", existing_sales_redemption_share),
        ("discount funding share", discount_funding_share),
        ("budget share", budget_share),
        ("contact share", contact_share),
    ):
        if not 0 <= float(value) <= 1:
            raise ValueError(name + " must be between 0 and 1")
    if campaign_cost_per_contact < 0:
        raise ValueError("Campaign cost cannot be negative")

    base = pd.to_numeric(profiles["forecast_receipts"], errors="raise").to_numpy(float)
    segments = profiles["segment"].astype(str).tolist()
    if not np.isfinite(base).all() or (base <= 0).any():
        raise ValueError("Forecast receipts must be finite and positive")
    depths = np.asarray(offer_depths, dtype=float)
    if depths.ndim != 1 or len(depths) == 0 or not np.isfinite(depths).all():
        raise ValueError("Offer depths are invalid")
    if (depths <= 0).any() or (depths >= 1).any():
        raise ValueError("Offer depths must be fractions between zero and one")
    if set(segments) - {"low", "medium", "high"}:
        raise ValueError("Unknown forecast tier")
    uplift = np.asarray([uplift_schedule[segment] for segment in segments], dtype=float)
    if uplift.shape != (len(base), len(depths)) or not np.isfinite(uplift).all():
        raise ValueError("Uplift schedule does not align with the forecast profiles")
    if (uplift < 0).any():
        raise ValueError("Uplift assumptions cannot be negative")
    uplift *= float(uplift_multiplier)
    incremental_receipts = base[:, None] * uplift
    gross_increment = incremental_receipts * float(gross_margin_rate)
    discount_cost = depths[None, :] * float(discount_funding_share) * (
        base[:, None] * float(existing_sales_redemption_share) + incremental_receipts
    )
    variable_cost = incremental_receipts * float(variable_cost_rate)
    campaign_cost = np.full_like(incremental_receipts, float(campaign_cost_per_contact))
    contribution = gross_increment - discount_cost - variable_cost - campaign_cost
    spend = discount_cost + campaign_cost

    budget_cap = float(base.sum()) * float(budget_share)
    contact_cap = min(len(base), int(np.floor(len(base) * float(contact_share))))
    customer_count, offer_count = contribution.shape
    if contact_cap == 0 or budget_cap <= 0:
        selected_rows = np.asarray([], dtype=int)
        selected_cols = np.asarray([], dtype=int)
    else:
        n_variables = customer_count * offer_count
        rows, cols, values = [], [], []
        for customer in range(customer_count):
            for offer in range(offer_count):
                variable = customer * offer_count + offer
                rows.extend([customer, customer_count, customer_count + 1])
                cols.extend([variable, variable, variable])
                values.extend([1.0, float(spend[customer, offer]), 1.0])
        matrix = coo_matrix(
            (values, (rows, cols)), shape=(customer_count + 2, n_variables)
        ).tocsr()
        upper = np.concatenate([np.ones(customer_count), [budget_cap, float(contact_cap)]])
        result = milp(
            c=-contribution.reshape(-1),
            integrality=np.ones(n_variables, dtype=np.int32),
            bounds=Bounds(np.zeros(n_variables), np.ones(n_variables)),
            constraints=LinearConstraint(
                matrix, np.full(customer_count + 2, -np.inf), upper
            ),
            options={"time_limit": 30.0, "mip_rel_gap": 0.001},
        )
        if result.x is None or not result.success:
            raise RuntimeError("Interactive optimization failed: " + result.message)
        allocation = result.x.reshape(customer_count, offer_count) > 0.5
        selected_rows, selected_cols = np.where(allocation)

    if len(selected_rows) > contact_cap:
        raise RuntimeError("Interactive optimizer exceeded the contact limit")
    selected_spend = float(spend[selected_rows, selected_cols].sum())
    if selected_spend > budget_cap + 1e-6:
        raise RuntimeError("Interactive optimizer exceeded the budget")
    if len(set(selected_rows.tolist())) != len(selected_rows):
        raise RuntimeError("Interactive optimizer assigned multiple offers to one household")

    return {
        "households_selected": int(len(selected_rows)),
        "promotion_spend": selected_spend,
        "incremental_receipts": float(incremental_receipts[selected_rows, selected_cols].sum()),
        "gross_profit_increment_assumption": float(gross_increment[selected_rows, selected_cols].sum()),
        "discount_cost_assumption": float(discount_cost[selected_rows, selected_cols].sum()),
        "variable_cost_assumption": float(variable_cost[selected_rows, selected_cols].sum()),
        "campaign_cost_assumption": float(campaign_cost[selected_rows, selected_cols].sum()),
        "expected_incremental_contribution": float(contribution[selected_rows, selected_cols].sum()),
        "budget_cap": budget_cap,
        "budget_remaining": max(0.0, budget_cap - selected_spend),
        "contact_cap": int(contact_cap),
        "offer_mix": {
            f"{depth:.0%}": int(np.sum(selected_cols == index))
            for index, depth in enumerate(depths)
        },
        "selected_customer_rows_or_assignments_exported": False,
    }
