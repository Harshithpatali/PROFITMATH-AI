from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pandas as pd
import streamlit as st


ROOT = Path(__file__).resolve().parent
SNAPSHOT_PATH = ROOT / "data" / "reference" / "phase8_dashboard_snapshot.json"
NEON_BUCKET = "profitmath-ai-backup"
NEON_PREFIX = "profitmath/complete-journey/phase8/"
NEON_SECRET_NAMES = ("AWS_ENDPOINT_URL_S3", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_REGION")


def load_snapshot(path: Path = SNAPSHOT_PATH) -> dict:
    with path.open("r", encoding="utf-8") as stream:
        data = json.load(stream)
    required = {
        "phase4b_holdout_metrics", "customer_segments", "top_categories",
        "top_products", "policy_comparison", "sensitivity", "break_even",
        "constraints", "provenance", "interpretation_notice",
    }
    missing = required - set(data)
    if missing:
        raise ValueError("Dashboard snapshot missing fields: " + ", ".join(sorted(missing)))
    return data


def load_phase8_artifact(raw_zip: bytes, holdout_metrics: list[dict], snapshot: dict) -> dict:
    required_files = {
        "phase8_summary.json",
        "phase8_customer_segment_summary.csv",
        "phase8_product_category_intelligence.csv",
        "phase8_top_products_by_receipts.csv",
        "phase8_scenario_policy_comparison.csv",
        "phase8_decision_stability.csv",
        "phase8_uplift_sensitivity.csv",
        "phase8_break_even_uplift.csv",
        "phase8_product_category_forecast.csv",
    }
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw_zip))
    except zipfile.BadZipFile as error:
        raise ValueError("The uploaded file is not a valid Phase 8 artifact ZIP.") from error
    with archive:
        names = set(archive.namelist())
        missing = required_files - names
        if missing:
            raise ValueError("The uploaded ZIP is missing: " + ", ".join(sorted(missing)))

        summary = json.loads(archive.read("phase8_summary.json"))
        return {
            "phase4b_holdout_metrics": pd.DataFrame(holdout_metrics),
            "customer_segments": pd.read_csv(archive.open("phase8_customer_segment_summary.csv")),
            "top_categories": pd.read_csv(archive.open("phase8_product_category_intelligence.csv")),
            "product_category_forecast": pd.read_csv(archive.open("phase8_product_category_forecast.csv")),
            "top_products": pd.read_csv(archive.open("phase8_top_products_by_receipts.csv")),
            "policy_comparison": pd.read_csv(archive.open("phase8_scenario_policy_comparison.csv")),
            "decision_stability": pd.read_csv(archive.open("phase8_decision_stability.csv")),
            "sensitivity": pd.read_csv(archive.open("phase8_uplift_sensitivity.csv")),
            "break_even": pd.read_csv(archive.open("phase8_break_even_uplift.csv")),
            "summary": summary,
            "constraints": {
                "decision_population": summary["customer_intelligence"]["positive_forecast_decision_population"],
                "budget_cap_dataset_units": summary["economics"]["budget_cap"],
                "contact_cap": summary["economics"]["contact_cap"],
                "budget_share_of_forecast_receipts_pct": (
                    summary["economics"]["budget_share_of_decision_population_forecast_receipts"] * 100
                ),
                "contact_share_pct": 20,
                "offer_depths_pct": [int(round(x * 100)) for x in summary["economics"]["offer_depths"]],
            },
            "provenance": summary["source"],
            "interpretation_notice": summary["economics"]["assumption_notice"],
            "is_uploaded_artifact": True,
        }



@st.cache_data(ttl=600, show_spinner=False)
def read_neon_phase8_objects(
    endpoint: str,
    access_key_id: str,
    secret_access_key: str,
    region: str,
) -> dict[str, bytes]:
    """Read only the eight published aggregate Phase 8 objects from Neon."""
    import boto3
    from botocore.config import Config

    client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key_id,
        aws_secret_access_key=secret_access_key,
        region_name=region,
        config=Config(
            s3={"addressing_style": "path"},
            retries={"max_attempts": 3, "mode": "standard"},
            connect_timeout=8,
            read_timeout=20,
        ),
    )
    filenames = (
        "phase8_summary.json",
        "phase8_customer_segment_summary.csv",
        "phase8_product_category_intelligence.csv",
        "phase8_top_products_by_receipts.csv",
        "phase8_scenario_policy_comparison.csv",
        "phase8_decision_stability.csv",
        "phase8_uplift_sensitivity.csv",
        "phase8_break_even_uplift.csv",
        "phase8_product_category_forecast.csv",
    )
    objects: dict[str, bytes] = {}
    for filename in filenames:
        response = client.get_object(Bucket=NEON_BUCKET, Key=NEON_PREFIX + filename)
        objects[filename] = response["Body"].read()
    return objects


def load_neon_phase8_data(snapshot: dict, config: dict[str, str]) -> dict:
    """Adapt Neon objects to the validated aggregate loader used by ZIP uploads."""
    objects = read_neon_phase8_objects(
        config["AWS_ENDPOINT_URL_S3"],
        config["AWS_ACCESS_KEY_ID"],
        config["AWS_SECRET_ACCESS_KEY"],
        config["AWS_REGION"],
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for filename, content in objects.items():
            archive.writestr(filename, content)
    data = load_phase8_artifact(buffer.getvalue(), snapshot["phase4b_holdout_metrics"], snapshot)
    data["is_uploaded_artifact"] = False
    data["data_source"] = "Published results"
    return data



@st.cache_data(ttl=600, show_spinner=False)
def read_forecast_diagnostics(
    endpoint: str, access_key_id: str, secret_access_key: str, region: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Read aggregate-only rolling-origin calibration diagnostics."""
    import boto3
    from botocore.config import Config

    client = boto3.client(
        "s3", endpoint_url=endpoint, aws_access_key_id=access_key_id,
        aws_secret_access_key=secret_access_key, region_name=region,
        config=Config(s3={"addressing_style": "path"}, connect_timeout=8, read_timeout=20),
    )
    prefix = "profitmath/complete-journey/phase4b/"
    calibration = client.get_object(
        Bucket=NEON_BUCKET, Key=prefix + "phase4b_rolling_origin_calibration.csv"
    )["Body"].read()
    uncertainty = client.get_object(
        Bucket=NEON_BUCKET, Key=prefix + "phase4b_rolling_origin_uncertainty.csv"
    )["Body"].read()
    return pd.read_csv(io.BytesIO(calibration)), pd.read_csv(io.BytesIO(uncertainty))


@st.cache_data(ttl=600, show_spinner=False)
def read_private_optimization_profiles(
    endpoint: str, access_key_id: str, secret_access_key: str, region: str,
) -> pd.DataFrame:
    """Read identifier-free per-household forecast inputs from restricted storage."""
    import boto3
    from botocore.config import Config

    client = boto3.client(
        "s3", endpoint_url=endpoint, aws_access_key_id=access_key_id,
        aws_secret_access_key=secret_access_key, region_name=region,
        config=Config(s3={"addressing_style": "path"}, connect_timeout=8, read_timeout=20),
    )
    key = "profitmath/complete-journey/phase8/private/optimization_inputs.csv.gz"
    body = client.get_object(Bucket=NEON_BUCKET, Key=key)["Body"].read()
    profiles = pd.read_csv(io.BytesIO(body), compression="gzip")
    required = {"forecast_receipts", "segment", "rfm_priority_score"}
    if required - set(profiles.columns):
        raise ValueError("Private optimization input has an unexpected schema")
    if profiles.empty or profiles[list(required)].isna().any().any():
        raise ValueError("Private optimization input is empty or incomplete")
    if not profiles["segment"].isin(["low", "medium", "high"]).all():
        raise ValueError("Private optimization input has an unknown forecast tier")
    if (pd.to_numeric(profiles["forecast_receipts"], errors="coerce") <= 0).any():
        raise ValueError("Private optimization inputs must have positive forecast receipts")
    return profiles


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
    """Re-solve the MILP for user-supplied assumptions; return aggregate results only."""
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp
    from scipy.sparse import coo_matrix

    base = pd.to_numeric(profiles["forecast_receipts"], errors="raise").to_numpy(float)
    segment_values = profiles["segment"].astype(str).tolist()
    if len(base) == 0 or not np.isfinite(base).all() or (base <= 0).any():
        raise ValueError("Optimization profiles must have finite positive forecast receipts")
    depths = np.asarray(offer_depths, dtype=float)
    uplift = np.asarray([uplift_schedule[segment] for segment in segment_values], dtype=float)
    if uplift.shape != (len(base), len(depths)):
        raise ValueError("Uplift schedule does not align with the private forecast profiles")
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
        constraints=LinearConstraint(matrix, np.full(customer_count + 2, -np.inf), upper),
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


def read_neon_config() -> tuple[dict[str, str] | None, str | None]:
    """Read Streamlit's four Neon Object Storage settings without exposing values."""
    try:
        config = {name: str(st.secrets[name]).strip() for name in NEON_SECRET_NAMES}
    except Exception:
        return None, "Published results are not configured. Showing the built-in backup data."
    if any(not value or "REPLACE_ME" in value for value in config.values()):
        return None, "The published-results connection settings are incomplete."
    if not config["AWS_ENDPOINT_URL_S3"].startswith("https://"):
        return None, "The published-results endpoint must use HTTPS."
    return config, None


def snapshot_to_dashboard(snapshot: dict) -> dict:
    return {
        "phase4b_holdout_metrics": pd.DataFrame(snapshot["phase4b_holdout_metrics"]),
        "customer_segments": pd.DataFrame(snapshot["customer_segments"]),
        "top_categories": pd.DataFrame(snapshot["top_categories"]),
        "product_category_forecast": pd.DataFrame(),
        "top_products": pd.DataFrame(snapshot["top_products"]),
        "policy_comparison": pd.DataFrame(snapshot["policy_comparison"]),
        "decision_stability": pd.DataFrame([
            {
                "scenario_left": "Conservative",
                "scenario_right": "Base",
                "left_contacts": 0,
                "right_contacts": 0,
                "selected_customer_jaccard": None,
                "stability_status": "not_informative_no_offers_selected",
            },
            {
                "scenario_left": "Conservative",
                "scenario_right": "Optimistic",
                "left_contacts": 0,
                "right_contacts": 0,
                "selected_customer_jaccard": None,
                "stability_status": "not_informative_no_offers_selected",
            },
            {
                "scenario_left": "Base",
                "scenario_right": "Optimistic",
                "left_contacts": 0,
                "right_contacts": 0,
                "selected_customer_jaccard": None,
                "stability_status": "not_informative_no_offers_selected",
            },
        ]),
        "sensitivity": pd.DataFrame(snapshot["sensitivity"]),
        "break_even": pd.DataFrame(snapshot["break_even"]),
        "constraints": snapshot["constraints"],
        "provenance": snapshot["provenance"],
        "interpretation_notice": snapshot["interpretation_notice"],
        "is_uploaded_artifact": False,
    }


def number(value, digits: int = 2) -> str:
    if pd.isna(value):
        return "—"
    return f"{float(value):,.{digits}f}"


st.set_page_config(
    page_title="PROFITMATH AI | Retail Decision Intelligence",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)


st.markdown(
    """
    <style>
    .stApp { background: #f5f7fb; }
    [data-testid="stSidebar"] { background: #14243b; }
    [data-testid="stSidebar"] * { color: #e7eef7; }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p { color: #c2cede; }
    .block-container { max-width: 1450px; padding-top: 1.8rem; }
    h1, h2, h3 { color: #172a43; letter-spacing: -0.025em; }
    [data-testid="stMetric"] { background: white; border: 1px solid #e4eaf2;
      padding: 16px 18px; border-radius: 13px; box-shadow: 0 3px 12px rgba(19,43,77,.04); }
    [data-testid="stMetricLabel"] { color: #66768c; font-weight: 600; }
    [data-testid="stMetricValue"] { color: #172a43; font-weight: 700; }
    [data-testid="stDataFrame"] { border: 1px solid #e4eaf2; border-radius: 10px; overflow: hidden; }
    [data-testid="stTabs"] button { font-weight: 600; }
    </style>
    """,
    unsafe_allow_html=True,
)


snapshot = load_snapshot()
published_config, published_config_message = read_neon_config()

st.sidebar.markdown("### Dashboard data")
if published_config:
    selected_source = st.sidebar.radio(
        "Show data",
        ["Latest published results", "Built-in backup snapshot"],
        index=0,
        help="Use the latest published analysis or the backup included with this app.",
    )
else:
    selected_source = "Built-in backup snapshot"
    st.sidebar.info(published_config_message or "Showing the built-in backup data.")

if st.sidebar.button("Refresh data", use_container_width=True):
    st.cache_data.clear()
    st.rerun()

if selected_source == "Latest published results" and published_config:
    try:
        with st.spinner("Loading the latest published analysis..."):
            data = load_neon_phase8_data(snapshot, published_config)
        st.sidebar.success("Latest published results loaded")
    except Exception as error:
        data = snapshot_to_dashboard(snapshot)
        st.sidebar.warning("Could not load the latest results. Showing the built-in backup.")
        st.sidebar.caption(
            f"Connection issue: {type(error).__name__}. The backup keeps the dashboard available."
        )
else:
    data = snapshot_to_dashboard(snapshot)
    if published_config:
        st.sidebar.caption("Showing the built-in backup snapshot.")


forecast_calibration = None
forecast_uncertainty = None
private_optimization_profiles = None
if published_config:
    try:
        forecast_calibration, forecast_uncertainty = read_forecast_diagnostics(
            published_config["AWS_ENDPOINT_URL_S3"],
            published_config["AWS_ACCESS_KEY_ID"],
            published_config["AWS_SECRET_ACCESS_KEY"],
            published_config["AWS_REGION"],
        )
    except Exception:
        forecast_calibration, forecast_uncertainty = None, None
    try:
        private_optimization_profiles = read_private_optimization_profiles(
            published_config["AWS_ENDPOINT_URL_S3"],
            published_config["AWS_ACCESS_KEY_ID"],
            published_config["AWS_SECRET_ACCESS_KEY"],
            published_config["AWS_REGION"],
        )
    except Exception:
        private_optimization_profiles = None

segments = data["customer_segments"]
categories = data["top_categories"]
products = data["top_products"]
policies = data["policy_comparison"]
sensitivity = data["sensitivity"]
break_even = data["break_even"]
holdout = data["phase4b_holdout_metrics"]
constraints = data["constraints"]

# The dashboard supports both the compact committed snapshot and the full published output.
segment_label_col = (
    "forecast_value_segment" if "forecast_value_segment" in segments.columns else "segment"
)
receipt_forecast_col = (
    "predicted_retailer_receipts"
    if "predicted_retailer_receipts" in segments.columns
    else "forecast_receipts"
)
receipt_share_col = (
    "receipt_share_of_forecast"
    if "receipt_share_of_forecast" in segments.columns
    else "forecast_receipt_share_pct"
)
contribution_col = (
    "expected_incremental_contribution_scenario"
    if "expected_incremental_contribution_scenario" in policies.columns
    else "contribution"
)
segment_labels = {
    "high": "Highest forecast-sales group",
    "medium": "Middle forecast-sales group",
    "low": "Lowest forecast-sales group",
    "no_positive_repeat_forecast": "No positive repeat-sales forecast",
    "no positive repeat forecast": "No positive repeat-sales forecast",
}
segments_view = segments.copy()
segments_view["Customer group"] = (
    segments_view[segment_label_col].astype(str).str.lower().map(segment_labels)
    .fillna(segments_view[segment_label_col].astype(str))
)
segments_view["Forecast sales (dataset units)"] = pd.to_numeric(
    segments_view[receipt_forecast_col], errors="coerce"
).fillna(0.0)
if receipt_share_col == "receipt_share_of_forecast":
    segments_view["Share of forecast sales (%)"] = (
        pd.to_numeric(segments_view[receipt_share_col], errors="coerce").fillna(0.0) * 100
    )
else:
    segments_view["Share of forecast sales (%)"] = pd.to_numeric(
        segments_view[receipt_share_col], errors="coerce"
    ).fillna(0.0)
forecast_receipts_total = float(segments_view["Forecast sales (dataset units)"].sum())
forecast_purchase_days_total = (
    float(pd.to_numeric(segments["predicted_purchase_days"], errors="coerce").fillna(0).sum())
    if "predicted_purchase_days" in segments.columns else None
)
high_group = segments_view.loc[
    segments_view[segment_label_col].astype(str).str.lower() == "high"
]
high_share = (
    float(high_group["Share of forecast sales (%)"].iloc[0])
    if not high_group.empty else 0.0
)
households_assessed = int(pd.to_numeric(segments["households"], errors="coerce").fillna(0).sum())
positive_population = int(constraints["decision_population"])

def selected_holdout_row(target: str, model_fragment: str) -> pd.Series | None:
    rows = holdout.loc[
        (holdout["target"].astype(str) == target)
        & holdout["model"].astype(str).str.contains(model_fragment, case=False, regex=False)
    ]
    return None if rows.empty else rows.iloc[0]

purchase_test = selected_holdout_row("purchase_days", "BG/NBD")
receipt_test = selected_holdout_row("retailer_receipts", "customer mean")
base_optimizer_rows = policies.loc[
    (policies["scenario"].astype(str).str.lower() == "base")
    & policies["policy"].astype(str).str.lower().isin(["scenario_milp", "scenario milp"])
]
base_optimizer_row = None if base_optimizer_rows.empty else base_optimizer_rows.iloc[0]
base_offers = int(base_optimizer_row["contacts"]) if base_optimizer_row is not None else 0
base_contribution = (
    float(base_optimizer_row[contribution_col])
    if base_optimizer_row is not None and contribution_col in base_optimizer_row.index else 0.0
)

st.title("PROFITMATH AI")
st.subheader("Forecast retail sales. Understand products. Make better promotion decisions.")
st.markdown(
    "A retail analytics workspace that turns past shopping activity into a view of expected "
    "customer sales, shows which products recorded the most sales, and tests whether promotions "
    "could be worth their cost."
)
st.warning(
    "Research prototype: forecasts are estimates, not guarantees. Sales are not the same as profit. "
    "Promotion results are simulations based on assumptions, not proven campaign outcomes."
)

tab_overview, tab_forecast, tab_customers, tab_products, tab_optimization, tab_method = st.tabs(
    ["Overview", "Forecast", "Customer groups", "Products", "Optimization", "Methodology"]
)

with tab_overview:
    st.markdown("### At a glance")
    st.write(
        "Start here for the business picture. Open **Forecast** to see expected future sales and "
        "how the forecasts performed on a later test period. Open **Optimization** to see whether "
        "promotions appear worthwhile under the current assumptions."
    )
    a, b, c, d = st.columns(4)
    a.metric("Households assessed", f"{households_assessed:,}")
    b.metric("Forecast sales", number(forecast_receipts_total), help="Estimated retailer receipts across the forecast horizon, in dataset units.")
    c.metric("Sales from highest group", f"{high_share:.1f}%", help="Share of forecast retailer receipts attributed to the highest forecast-sales group. Not profit.")
    d.metric("Offers recommended", f"{base_offers:,}", help="The optimizer's recommendation under the standard base assumptions.")
    st.markdown("### What the analysis currently says")
    st.markdown(
        f"- **Future sales:** approximately **{number(forecast_receipts_total)} dataset units** are forecast across the customer groups over 107 sequential time-index units."
    )
    st.markdown(
        f"- **Customer concentration:** the highest forecast-sales group represents **{high_share:.1f}%** of forecast receipts."
    )
    st.markdown(
        f"- **Promotion decision:** the optimizer recommends **{base_offers} offers** under the standard base assumptions."
    )
    st.caption(
        "Dataset units are shown as provided in the source data. No currency symbol is assumed."
    )

with tab_forecast:
    st.markdown("### What sales and shopping activity could we expect?")
    st.write(
        "The forecast estimates two things: how often households may shop, and how much retailer "
        "sales those shopping visits may generate. The forecast covers 107 sequential time-index "
        "units from the source dataset; it should not be interpreted as a calendar-date promise."
    )

    f1, f2, f3 = st.columns(3)
    f1.metric(
        "Expected retailer sales",
        number(forecast_receipts_total),
        help="Total forecast receipts across all scored households, in dataset units.",
    )
    f2.metric(
        "Households with forecast sales",
        f"{positive_population:,}",
        help="Households with a positive future sales estimate.",
    )
    f3.metric(
        "Expected shopping days",
        number(forecast_purchase_days_total, 0) if forecast_purchase_days_total is not None else "Included in detailed model outputs",
        help="Expected purchase-day count aggregated from the full published customer-segment output. Not available in the compact backup snapshot.",
    )

    st.markdown("#### Where are forecast sales expected to come from?")
    st.bar_chart(
        segments_view.set_index("Customer group")[["Forecast sales (dataset units)"]]
    )
    forecast_cols = [
        "Customer group", "households",
        "Forecast sales (dataset units)", "Share of forecast sales (%)",
    ]
    if "predicted_purchase_days" in segments.columns:
        segments_view["Expected shopping days"] = pd.to_numeric(
            segments["predicted_purchase_days"], errors="coerce"
        ).fillna(0)
        forecast_cols.append("Expected shopping days")
    forecast_table = segments_view[forecast_cols].rename(
        columns={"households": "Number of households"}
    )
    st.dataframe(forecast_table, hide_index=True, use_container_width=True)
    st.caption(
        "These figures describe predicted retailer receipts based on historical purchasing patterns. "
        "They are not profit, customer lifetime value or guaranteed future sales."
    )

    st.markdown("#### How accurate were the forecasts on a later test period?")
    st.write(
        "The project kept a later part of the historical data separate from model development. "
        "The frozen forecasts were evaluated on that untouched period. The table below compares "
        "the model's total prediction with what was actually recorded."
    )
    if purchase_test is not None:
        st.markdown("**Shopping frequency forecast**")
        p1, p2, p3, p4 = st.columns(4)
        p1.metric("Predicted purchase days", number(purchase_test["predicted_total"], 0))
        p2.metric("Actual purchase days", number(purchase_test["actual_total"], 0))
        p3.metric("Average household error", number(purchase_test["mae"], 2))
        p4.metric("Weighted error", f"{float(purchase_test['wape_pct']):.2f}%")
        st.caption(
            "The purchase-frequency model estimated the number of distinct shopping days. "
            "Average household error is the average absolute difference between estimated and actual days."
        )
    if receipt_test is not None:
        st.markdown("**Retailer sales forecast**")
        r1, r2, r3, r4 = st.columns(4)
        r1.metric("Predicted sales", number(receipt_test["predicted_total"]))
        r2.metric("Actual sales", number(receipt_test["actual_total"]))
        r3.metric("Average household error", number(receipt_test["mae"]))
        r4.metric("Weighted error", f"{float(receipt_test['wape_pct']):.2f}%")
        st.caption(
            "Weighted error compares the total absolute forecast miss with total actual receipts. "
            "Lower is better. These are dataset monetary units, not a confirmed currency."
        )
        underprediction = (
            (float(receipt_test["actual_total"]) - float(receipt_test["predicted_total"]))
            / float(receipt_test["actual_total"]) * 100
            if float(receipt_test["actual_total"]) else 0.0
        )
        st.warning(
            f"The selected sales forecast underestimated total receipts by {underprediction:.2f}% "
            "on this test period. This limitation is carried into the decision analysis."
        )

    st.markdown("#### How to read the forecast quality")
    with st.expander("What does average error mean?"):
        st.write(
            "It is the average size of the difference between a household's forecast and what "
            "actually happened. Smaller values mean forecasts were closer on average."
        )
    with st.expander("What does weighted error mean?"):
        st.write(
            "It compares all forecast misses with the total actual amount. For example, a weighted "
            "error of 41.42% means the sum of absolute forecast errors was about 41.42% of actual "
            "receipts. Smaller values are better."
        )
    with st.expander("Which methods are used?"):
        st.write(
            "Shopping frequency uses BG/NBD, a statistical repeat-purchase model based on how often "
            "and how recently households shopped. Retailer sales use each household's historical "
            "purchase rate multiplied by its average receipts per shopping day. These methods were "
            "frozen before the final test period."
        )


    st.markdown("#### How consistent were forecasts across development test periods?")
    if forecast_calibration is not None and not forecast_calibration.empty:
        receipt_calibration = forecast_calibration.loc[
            (forecast_calibration["target"] == "retailer_receipts")
            & (forecast_calibration["model"] == "historical_rate_x_customer_mean")
        ]
        if not receipt_calibration.empty:
            calibration_plot = receipt_calibration.groupby("forecast_bin", as_index=True).agg(
                mean_predicted=("mean_predicted", "mean"),
                mean_actual=("mean_actual", "mean"),
            ).rename(columns={
                "mean_predicted": "Average predicted receipts",
                "mean_actual": "Average actual receipts",
            })
            st.line_chart(calibration_plot)
            st.caption(
                "Predicted and actual averages closer together indicate better group-level calibration. "
                "These are aggregate rolling-validation bins, not household-level predictions."
            )
        if forecast_uncertainty is not None and not forecast_uncertainty.empty:
            receipt_errors = forecast_uncertainty.loc[
                (forecast_uncertainty["target"] == "retailer_receipts")
                & (forecast_uncertainty["model"] == "historical_rate_x_customer_mean")
            ]
            if not receipt_errors.empty:
                st.markdown("**Observed development forecast-error range**")
                st.dataframe(receipt_errors[[
                    "fold", "mae", "mae_bootstrap_95ci_low", "mae_bootstrap_95ci_high",
                    "residual_p05", "residual_p95", "absolute_error_p90",
                ]].rename(columns={
                    "fold": "Test period",
                    "mae": "Average absolute error",
                    "mae_bootstrap_95ci_low": "MAE confidence lower",
                    "mae_bootstrap_95ci_high": "MAE confidence upper",
                    "residual_p05": "5th percentile signed error",
                    "residual_p95": "95th percentile signed error",
                    "absolute_error_p90": "90th percentile absolute error",
                }), hide_index=True, use_container_width=True)
                st.caption(
                    "The bootstrap interval describes uncertainty in each fold's average error. "
                    "Residual percentiles describe past validation misses; they are not guaranteed "
                    "prediction intervals for the next 107 time-index units."
                )
    else:
        st.info(
            "Rolling-origin calibration diagnostics will appear after the updated development-only "
            "validation workflow completes."
        )

with tab_customers:
    st.markdown("### Which customer groups are expected to bring in sales?")
    st.write(
        "Households with a positive sales forecast are ranked from highest to lowest expected "
        "receipts and split into three similarly sized groups. This chart shows each group's "
        "share of all forecast retailer sales."
    )
    customer_chart = segments_view.set_index("Customer group")[["Share of forecast sales (%)"]]
    st.bar_chart(customer_chart)
    customer_cols = [
        "Customer group", "households",
        "Forecast sales (dataset units)", "Share of forecast sales (%)",
    ]
    customer_table = segments_view[customer_cols].rename(
        columns={"households": "Number of households"}
    )
    st.dataframe(customer_table, hide_index=True, use_container_width=True)
    st.success(
        f"The highest forecast-sales group contains {int(high_group['households'].iloc[0]):,} households "
        f"and represents {high_share:.2f}% of forecast retailer sales."
        if not high_group.empty else
        "Customer groups summarise predicted retailer sales; they are not profit groups."
    )
    st.info(
        "A group's share is a percentage of predicted sales, not its percentage of customers or profit. "
        "These groupings are based on forecast receipts; they are not independently discovered customer types."
    )

with tab_products:
    st.markdown("### Which products and categories recorded the most sales?")
    st.write(
        "These rankings summarise eligible historical transactions in the development period. "
        "They show recorded retailer receipts, not product margin or profit."
    )
    category_view = categories.copy()
    if "receipt_share" in category_view.columns and "receipt_share_pct" not in category_view.columns:
        category_view["receipt_share_pct"] = category_view["receipt_share"] * 100
    category_view = category_view.head(15)
    category_cols = [
        col for col in [
            "department", "commodity", "households", "receipt_transactions",
            "retailer_receipts", "receipt_share_pct",
        ] if col in category_view.columns
    ]
    category_display = category_view[category_cols].rename(columns={
        "department": "Department",
        "commodity": "Product category",
        "households": "Households buying",
        "receipt_transactions": "Recorded transactions",
        "retailer_receipts": "Recorded sales (dataset units)",
        "receipt_share_pct": "Share of merchandise sales (%)",
    })
    st.dataframe(category_display, hide_index=True, use_container_width=True)
    if "retailer_receipts" in category_view.columns:
        category_chart = category_view[["commodity", "retailer_receipts"]].rename(
            columns={
                "commodity": "Product category",
                "retailer_receipts": "Recorded sales (dataset units)",
            }
        ).set_index("Product category")
        st.bar_chart(category_chart)

    st.markdown("#### Products with the highest recorded sales")
    st.write(
        "The dataset identifies products using product codes rather than consumer-facing names. "
        "The table shows the products with the highest eligible recorded receipts."
    )
    product_view = products.head(20).copy()
    product_cols = [
        col for col in [
            "PRODUCT_ID", "product_id", "department", "commodity", "households",
            "retailer_receipts", "native_quantity_sum", "unit_eligible_transactions",
        ] if col in product_view.columns
    ]
    product_display = product_view[product_cols].rename(columns={
        "PRODUCT_ID": "Product code",
        "product_id": "Product code",
        "department": "Department",
        "commodity": "Product category",
        "households": "Households buying",
        "retailer_receipts": "Recorded sales (dataset units)",
        "native_quantity_sum": "Quantity (this product only)",
        "unit_eligible_transactions": "Transactions with usable quantity",
    })
    st.dataframe(product_display, hide_index=True, use_container_width=True)
    st.caption(
        "Quantity units are not standardised across products. Compare quantities only within the "
        "same product code. Fuel and miscellaneous sales are excluded from merchandise rankings."
    )

    category_forecast = data.get("product_category_forecast", pd.DataFrame())
    st.markdown("### What category sales could look like over the next forecast period")
    st.write(
        "This is a separate category-level forecast. It compares two daily forecasting baselines "
        "across development-only historical windows, selects the one with lower pooled weighted "
        "error, and applies it to the next 107 sequential time-index units."
    )
    if category_forecast is not None and not category_forecast.empty:
        forecast_view = category_forecast.head(20).copy()
        forecast_cols = [
            col for col in [
                "department", "commodity", "forecast_method",
                "forecast_horizon_day_index_units", "forecast_retailer_receipts",
                "validation_wape_pct",
            ] if col in forecast_view.columns
        ]
        forecast_display = forecast_view[forecast_cols].rename(columns={
            "department": "Department",
            "commodity": "Product category",
            "forecast_method": "Selected method",
            "forecast_horizon_day_index_units": "Forecast time units",
            "forecast_retailer_receipts": "Forecast sales (dataset units)",
            "validation_wape_pct": "Development validation error (%)",
        })
        st.dataframe(forecast_display, hide_index=True, use_container_width=True)
        if "forecast_retailer_receipts" in forecast_view.columns:
            category_prediction_chart = forecast_view[["commodity", "forecast_retailer_receipts"]].rename(
                columns={
                    "commodity": "Product category",
                    "forecast_retailer_receipts": "Forecast sales (dataset units)",
                }
            ).set_index("Product category")
            st.bar_chart(category_prediction_chart)
        product_forecast_meta = data.get("summary", {}).get("product_forecasting", {})
        if product_forecast_meta:
            st.caption(
                f"Selected baseline: {product_forecast_meta.get('selected_method', 'not available')}. "
                f"Development-only folds: {len(product_forecast_meta.get('validation_folds', []))}. "
                "This is category-level retailer receipts, not SKU units or product profit."
            )
    else:
        st.info(
            "The category-level forecast will appear after the updated analysis pipeline "
            "publishes its next results. Historical product rankings remain available."
        )

with tab_optimization:
    st.markdown("### Should the retailer spend money on promotions?")
    st.write(
        "The optimizer compares different ways of choosing households for discounts. It estimates "
        "the extra sales a promotion might create, then subtracts estimated discounts and campaign "
        "costs. It is allowed to recommend **no promotion** when the offers do not look worthwhile."
    )
    st.warning(
        "The response rates, margin, discount funding and campaign costs are assumptions for "
        "testing possible outcomes. They have not been measured in a randomised campaign."
    )


    st.markdown("#### Recalculate the offer plan with your own assumptions")
    if private_optimization_profiles is not None and data.get("summary"):
        base_economics = data["summary"]["economics"]
        base_scenario = base_economics["scenarios"]["base"]
        uplift_schedule = base_economics["base_uplift_by_segment_and_depth"]
        offer_depth_values = [float(value) for value in base_economics["offer_depths"]]
        with st.form("interactive_optimizer"):
            st.caption(
                "Change the assumptions and submit to rerun the integer optimizer on the private "
                "forecast profiles. Only aggregate results are displayed; household rows and selections "
                "are never shown or downloaded."
            )
            i1, i2, i3 = st.columns(3)
            with i1:
                user_uplift = st.slider("Assumed customer response multiple", 0.0, 10.0, 1.0, 0.25)
                user_margin = st.slider("Assumed gross margin (%)", 0.0, 80.0, float(base_scenario["gross_margin_rate"] * 100), 1.0)
                user_variable = st.slider("Assumed extra operating cost (%)", 0.0, 50.0, float(base_scenario["incremental_variable_cost_rate"] * 100), 1.0)
            with i2:
                user_redemption = st.slider("Assumed baseline redemption (%)", 0.0, 100.0, float(base_scenario["existing_sales_redemption_share"] * 100), 1.0)
                user_funding = st.slider("Retailer-funded discount share (%)", 0.0, 100.0, float(base_scenario["retailer_discount_funding_share"] * 100), 1.0)
                user_campaign_cost = st.number_input("Campaign cost per contact (dataset units)", min_value=0.0, value=float(base_scenario["campaign_cost_per_contact"]), step=0.05)
            with i3:
                user_budget_share = st.slider("Promotion budget (% of forecast sales)", 0.0, 10.0, float(base_economics["budget_share_of_decision_population_forecast_receipts"] * 100), 0.25)
                user_contact_share = st.slider("Maximum households contacted (%)", 0.0, 50.0, 20.0, 1.0)
            run_optimizer = st.form_submit_button("Run optimization with these assumptions", type="primary")
        if run_optimizer:
            try:
                live_result = optimize_interactive_scenario(
                    private_optimization_profiles,
                    uplift_schedule,
                    offer_depth_values,
                    user_uplift,
                    user_margin / 100,
                    user_variable / 100,
                    user_redemption / 100,
                    user_funding / 100,
                    user_campaign_cost,
                    user_budget_share / 100,
                    user_contact_share / 100,
                )
                x1, x2, x3 = st.columns(3)
                x1.metric("Households selected", f"{live_result['households_selected']:,}")
                x2.metric("Promotion spend", number(live_result["promotion_spend"]))
                x3.metric("Expected extra contribution", number(live_result["expected_incremental_contribution"]))
                if live_result["households_selected"] == 0:
                    st.success("No promotion is recommended under these assumptions.")
                else:
                    st.info(
                        f"The optimizer selected {live_result['households_selected']:,} households "
                        "in a simulated allocation. This is not a campaign contact list."
                    )
                st.dataframe(
                    pd.DataFrame([
                        {"Offer depth": depth, "Households selected": count}
                        for depth, count in live_result["offer_mix"].items()
                    ]),
                    hide_index=True, use_container_width=True,
                )
                with st.expander("View aggregate cost and contribution breakdown"):
                    st.json({
                        key: value for key, value in live_result.items()
                        if key not in {"offer_mix", "selected_customer_rows_or_assignments_exported"}
                    })
            except Exception as error:
                st.error(f"The interactive optimization could not complete: {type(error).__name__}.")
    else:
        st.info(
            "Interactive optimization becomes available after the updated analysis pipeline "
            "publishes its restricted, identifier-free forecast inputs. The standard scenario "
            "results below remain available."
        )

    with st.expander("Design a controlled promotion experiment"):
        st.write(
            "To replace the current assumptions with evidence, run a household-randomized pilot: "
            "a no-offer control group and 5%, 10% and 15% offer groups. Assign households before "
            "sending offers, stratify by forecast tier and prior shopping frequency, and analyze "
            "results by assigned group (intention-to-treat). Redemption alone is not a causal effect."
        )
        st.caption(
            "Enter the measured pre-period standard deviation of the planned business outcome and "
            "the smallest improvement the business wants to detect. Do not use the optimizer's "
            "assumed uplift as either input."
        )
        with st.form("experiment_power_calculator"):
            baseline_sd = st.number_input(
                "Measured baseline standard deviation (dataset units)",
                min_value=0.0, value=0.0, step=1.0,
            )
            minimum_effect = st.number_input(
                "Minimum detectable improvement (dataset units)",
                min_value=0.0, value=0.0, step=1.0,
            )
            alpha = st.selectbox(
                "Two-sided significance level",
                [0.0167, 0.05, 0.10], index=0,
                help="0.0167 applies a simple Bonferroni adjustment for three treatment-versus-control comparisons.",
            )
            desired_power = st.selectbox("Statistical power", [0.80, 0.90, 0.95], index=0)
            calculate_power = st.form_submit_button("Calculate sample size")
        if calculate_power:
            try:
                from scripts.promotion_experiment_design import calculate_two_arm_sample_size
                sample = calculate_two_arm_sample_size(
                    baseline_sd, minimum_effect, alpha=alpha, power=desired_power
                )
                st.success(
                    f"Plan for approximately {sample['control_sample_size']:,} control households "
                    f"and {sample['treatment_sample_size']:,} households per treatment arm."
                )
                st.caption(
                    "This is a normal-approximation two-arm calculation. Add allowance for attrition "
                    "and validate assumptions with an analyst before launching a multi-arm campaign."
                )
            except Exception as error:
                st.error(str(error))

    scenario_names = list(policies["scenario"].dropna().astype(str).unique())
    default_index = next(
        (i for i, value in enumerate(scenario_names) if value.lower() == "base"), 0
    )
    chosen_scenario = st.selectbox(
        "Choose a business assumption",
        scenario_names,
        index=default_index,
        help="The conservative, base and optimistic settings use different assumed response and cost inputs.",
    )
    scenario_rows = policies.loc[
        policies["scenario"].astype(str) == chosen_scenario
    ].copy()
    scenario_rows["policy_key"] = scenario_rows["policy"].astype(str).str.lower()
    policy_labels = {
        "no_action": "Do not offer a promotion",
        "no action": "Do not offer a promotion",
        "random_uniform_5pct": "Choose households at random (5% discount)",
        "random 5%": "Choose households at random (5% discount)",
        "forecast_value_5pct": "Prioritise highest forecast-sales households (5% discount)",
        "forecast-value 5%": "Prioritise highest forecast-sales households (5% discount)",
        "rfm_priority_5pct": "Prioritise recent and frequent shoppers (5% discount)",
        "rfm-priority 5%": "Prioritise recent and frequent shoppers (5% discount)",
        "scenario_milp": "Optimizer's recommended plan",
        "scenario milp": "Optimizer's recommended plan",
    }
    scenario_rows["Strategy"] = (
        scenario_rows["policy_key"].map(policy_labels)
        .fillna(scenario_rows["policy"].astype(str))
    )
    optimizer_row = scenario_rows.loc[
        scenario_rows["policy_key"].isin(["scenario_milp", "scenario milp"])
    ]
    recommended_contacts = int(optimizer_row["contacts"].iloc[0]) if not optimizer_row.empty else 0
    recommended_contribution = (
        float(optimizer_row[contribution_col].iloc[0])
        if not optimizer_row.empty and contribution_col in optimizer_row.columns else 0.0
    )
    recommended_spend = (
        float(optimizer_row["promo_spend"].iloc[0])
        if not optimizer_row.empty and "promo_spend" in optimizer_row.columns else 0.0
    )

    o1, o2, o3 = st.columns(3)
    o1.metric("Households to contact", f"{recommended_contacts:,}")
    o2.metric("Estimated promotion spend", number(recommended_spend))
    o3.metric("Estimated extra contribution", number(recommended_contribution))
    if recommended_contacts == 0:
        st.success(
            f"Current recommendation: do not send a promotion under the {chosen_scenario.lower()} "
            "assumptions. The model estimates that every available offer would produce zero or "
            "negative extra contribution after assumed costs."
        )
    else:
        st.info(
            f"Current recommendation: contact {recommended_contacts:,} households under the "
            f"{chosen_scenario.lower()} assumptions. This is a simulated allocation, not a live campaign list."
        )

    st.markdown("#### Compare the available strategies")
    comparison_cols = ["Strategy"]
    rename_policy_cols = {
        "contacts": "Households to contact",
        "promo_spend": "Estimated promotion spend (dataset units)",
        "budget_utilization": "Share of budget used",
        "expected_incremental_contribution_scenario": "Estimated extra contribution (dataset units)",
        "contribution": "Estimated extra contribution (dataset units)",
    }
    for col in rename_policy_cols:
        if col in scenario_rows.columns:
            comparison_cols.append(col)
    comparison = scenario_rows[comparison_cols].rename(columns=rename_policy_cols)
    if "Share of budget used" in comparison.columns:
        comparison["Share of budget used"] = (
            pd.to_numeric(comparison["Share of budget used"], errors="coerce") * 100
        ).round(1)
        comparison = comparison.rename(columns={"Share of budget used": "Budget used (%)"})
    st.dataframe(comparison, hide_index=True, use_container_width=True)
    if contribution_col in scenario_rows.columns:
        policy_chart = scenario_rows[["Strategy", contribution_col]].copy().set_index("Strategy")
        policy_chart = policy_chart.rename(columns={
            contribution_col: "Estimated extra contribution (dataset units)"
        })
        st.bar_chart(policy_chart)

    st.markdown("#### What limits does the optimizer respect?")
    q1, q2 = st.columns(2)
    q1.metric("Maximum promotion budget", number(constraints["budget_cap_dataset_units"]))
    q2.metric("Maximum households to contact", f"{int(constraints['contact_cap']):,}")
    st.caption(
        f"The budget is capped at {constraints['budget_share_of_forecast_receipts_pct']:.1f}% "
        "of forecast retailer sales in the eligible group. The contact limit is 20% of that group. "
        "These are model constraints, not company-approved budget settings."
    )

    st.markdown("#### When might a promotion become worthwhile?")
    st.write(
        "The next chart increases the assumed customer response step by step. It shows the first "
        "tested response level at which the optimizer finds a positive simulated result."
    )
    if "base_scenario_uplift_scale" in sensitivity.columns:
        scale_col = "base_scenario_uplift_scale"
        value_col = "expected_incremental_contribution_scenario"
        contact_col = "selected_contacts"
        spend_col = "promo_spend"
    else:
        scale_col = "uplift_multiplier"
        value_col = "contribution"
        contact_col = "contacts"
        spend_col = "spend"
    sensitivity_view = sensitivity.copy()
    sensitivity_view = sensitivity_view.rename(columns={
        scale_col: "Assumed customer response (multiple of base)",
        contact_col: "Households selected",
        value_col: "Estimated extra contribution (dataset units)",
        spend_col: "Estimated promotion spend (dataset units)",
    })
    st.line_chart(
        sensitivity_view.set_index("Assumed customer response (multiple of base)")[
            ["Estimated extra contribution (dataset units)"]
        ]
    )
    st.dataframe(sensitivity_view, hide_index=True, use_container_width=True)
    st.caption(
        "For example, 4× means four times the response curve used in the base assumptions. "
        "It is a what-if test, not evidence that real customers will respond at that level."
    )

    st.markdown("#### How much customer response is needed to break even?")
    if "median_required_uplift_multiplier" in break_even.columns:
        median_col = "median_required_uplift_multiplier"
    else:
        median_col = "break_even_uplift_multiplier_median"
    break_even_view = break_even.copy()
    break_even_view["Customer group"] = (
        break_even_view["segment"].astype(str).str.lower().map({
            "high": "Highest forecast-sales group",
            "medium": "Middle forecast-sales group",
            "low": "Lowest forecast-sales group",
        }).fillna(break_even_view["segment"].astype(str))
    )
    break_even_view = break_even_view[["Customer group", "offer_depth", median_col]].rename(
        columns={
            "offer_depth": "Discount offered",
            median_col: "Response multiple needed to break even",
        }
    )
    break_even_view["Discount offered"] = break_even_view["Discount offered"].apply(
        lambda value: f"{float(value):.0%}" if isinstance(value, (int, float)) else str(value)
    )
    st.dataframe(break_even_view, hide_index=True, use_container_width=True)
    st.caption(
        "A break-even multiple is measured against the response assumptions already built into "
        "the scenario. It is not a forecast of actual campaign performance."
    )

with tab_method:
    st.markdown("### How the analysis works")
    st.write(
        "The project uses historical retail transactions to estimate repeat shopping, forecast "
        "retailer receipts, summarise product sales and test constrained promotion decisions."
    )
    with st.expander("How is future shopping frequency estimated?"):
        st.write(
            "A BG/NBD repeat-purchase model uses how often a household has shopped, how recently "
            "it shopped and how long it has been observed. It estimates expected future shopping days."
        )
    with st.expander("How are future retailer sales estimated?"):
        st.write(
            "The system combines each household's historical shopping rate with its average "
            "eligible retailer receipts per shopping day. That gives an estimate of retailer "
            "receipts across the forecast horizon. It is not customer lifetime profit."
        )
    with st.expander("How does the promotion optimizer choose?"):
        st.write(
            "It compares possible offers for each eligible household, then selects the combination "
            "with the highest estimated extra contribution while respecting a total spending limit "
            "and a maximum number of households to contact. It can decide that no offer is worthwhile."
        )
    with st.expander("What do the accuracy measures mean?"):
        st.write(
            "Average error is the average size of the forecast miss. Weighted error compares the "
            "sum of forecast misses with the total actual result. Lower values indicate closer forecasts."
        )

    st.markdown("### Important limitations")
    st.markdown(
        """
        - Forecast receipts are not customer spend, gross margin or lifetime profit.
        - The final test period showed a 7.68% underprediction of aggregate retailer receipts.
        - Product rankings use sales, not product profitability.
        - Promotion response, margins, discounts and campaign costs are illustrative assumptions.
        - No randomised campaign has been used to estimate causal promotion effects.
        - The dashboard shows aggregated results only, never household identities or individual offer assignments.
        """
    )
    st.caption(
        "All monetary values are displayed in the source dataset's units. The source does not establish "
        "a currency label or a complete retailer cost ledger."
    )

