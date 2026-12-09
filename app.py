from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pandas as pd
import streamlit as st


ROOT = Path(__file__).resolve().parent
SNAPSHOT_PATH = ROOT / "data" / "reference" / "phase8_dashboard_snapshot.json"
PHASE8_ARTIFACT_URL = (
    "https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48297719302/artifacts/16280688622"
)
PHASE8_RUN_URL = "https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48297719302"
PHASE4B_RUN_URL = "https://github.com/Harshithpatali/PROFITMATH-AI/actions/runs/48296003418"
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
    data["data_source"] = "Neon Object Storage"
    return data


def read_neon_config() -> tuple[dict[str, str] | None, str | None]:
    """Read Streamlit's four Neon Object Storage settings without exposing values."""
    try:
        config = {name: str(st.secrets[name]).strip() for name in NEON_SECRET_NAMES}
    except Exception:
        return None, "Neon Object Storage secrets are not configured in Streamlit Cloud."
    if any(not value or "REPLACE_ME" in value for value in config.values()):
        return None, "One or more Neon Object Storage secrets are empty or still contain placeholders."
    if not config["AWS_ENDPOINT_URL_S3"].startswith("https://"):
        return None, "AWS_ENDPOINT_URL_S3 must be the HTTPS endpoint from Neon Connect → Storage."
    return config, None


def snapshot_to_dashboard(snapshot: dict) -> dict:
    return {
        "phase4b_holdout_metrics": pd.DataFrame(snapshot["phase4b_holdout_metrics"]),
        "customer_segments": pd.DataFrame(snapshot["customer_segments"]),
        "top_categories": pd.DataFrame(snapshot["top_categories"]),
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
neon_config, neon_config_message = read_neon_config()

st.sidebar.markdown("### Data source")
if neon_config:
    selected_source = st.sidebar.radio(
        "Load published results from",
        ["Neon Object Storage", "Committed snapshot"],
        index=0,
        help="Neon is the default source. The committed snapshot remains available as a fallback.",
    )
else:
    selected_source = "Committed snapshot"
    st.sidebar.info(neon_config_message or "Showing the committed aggregate snapshot.")

st.sidebar.caption(f"Neon bucket: {NEON_BUCKET}")
st.sidebar.caption(f"Neon prefix: {NEON_PREFIX}")
if st.sidebar.button("Refresh published results", use_container_width=True):
    st.cache_data.clear()
    st.rerun()

if selected_source == "Neon Object Storage" and neon_config:
    try:
        with st.spinner("Loading published aggregate results from Neon Object Storage..."):
            data = load_neon_phase8_data(snapshot, neon_config)
        st.sidebar.success("Connected · aggregate results loaded")
    except Exception as error:  # Fallback keeps the public portfolio dashboard usable.
        data = snapshot_to_dashboard(snapshot)
        st.sidebar.error("Neon storage could not be read. Showing the committed snapshot.")
        st.sidebar.caption(
            f"Failure type: {type(error).__name__}. Check the read-only credential, "
            "endpoint, region, bucket and object prefix."
        )
else:
    data = snapshot_to_dashboard(snapshot)
    if neon_config:
        st.sidebar.caption("Using the repository's committed aggregate snapshot.")

segments = data["customer_segments"]
categories = data["top_categories"]
products = data["top_products"]
policies = data["policy_comparison"]
sensitivity = data["sensitivity"]
break_even = data["break_even"]
holdout = data["phase4b_holdout_metrics"]
constraints = data["constraints"]


st.title("PROFITMATH AI")
st.subheader("Understand customer sales, products and promotion decisions")
st.markdown(
    "A retail decision-support dashboard that helps answer three practical questions: "
    "**Which customer groups are expected to bring in sales? Which products sell most? "
    "Would a promotion be worth its cost under our current assumptions?**"
)
st.warning(
    "This is a research prototype. Sales forecasts are not profit forecasts. "
    "Promotion results are simulations based on assumptions, not proven campaign outcomes."
)

left, right = st.columns([3, 1])
with left:
    st.markdown(
        "**What this dashboard does:** learns from past shopping patterns, estimates future "
        "retailer sales, summarises product sales and tests whether discount offers could make "
        "economic sense."
    )
with right:
    st.markdown(f"[View analysis run]({PHASE8_RUN_URL})")
    st.markdown(f"[View forecast test]({PHASE4B_RUN_URL})")

tab_overview, tab_customers, tab_products, tab_decisions, tab_method = st.tabs(
    ["At a glance", "Customer groups", "Products", "Promotions", "How it works"]
)

# Friendly display helpers. Keep the source data and calculations unchanged.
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

with tab_overview:
    st.markdown("### The main findings")
    high_rows = segments.loc[segments[segment_label_col].astype(str).str.lower() == "high"]
    if not high_rows.empty:
        if receipt_share_col == "receipt_share_of_forecast":
            high_share = float(high_rows[receipt_share_col].iloc[0]) * 100
        else:
            high_share = float(high_rows[receipt_share_col].iloc[0])
    else:
        high_share = 0.0

    scored_households = (
        int(data["summary"]["customer_intelligence"]["scored_households"])
        if data.get("summary")
        else int(segments["households"].sum())
    )
    positive_population = int(constraints["decision_population"])
    base_rows = policies.loc[
        (policies["scenario"].astype(str).str.lower() == "base")
        & (policies["policy"].astype(str).str.lower().isin(["scenario_milp", "scenario milp"]))
    ]
    offers_selected = int(base_rows["contacts"].iloc[0]) if not base_rows.empty else 0

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Households assessed", f"{scored_households:,}", help="Anonymised household records with enough history for the forecast.")
    m2.metric("Households with forecast sales", f"{positive_population:,}", help="Households with a positive forecast, eligible for the simulated promotion analysis.")
    m3.metric("Sales share from highest group", f"{high_share:.1f}%", help="Share of all forecast retailer receipts attributed to the highest forecast-sales group. This is not profit.")
    m4.metric("Promotions selected", f"{offers_selected:,}", help="Number of households the optimiser recommends contacting in the standard base scenario.")

    st.markdown("### What does the customer result mean?")
    st.info(
        f"The highest forecast-sales group contains about one-third of the households, "
        f"but accounts for **{high_share:.1f}% of predicted retailer sales** over the forecast period. "
        "This helps the retailer see where forecast sales are concentrated. It does not show "
        "which households are most profitable."
    )

    st.markdown("### How accurate were the forecasts on later historical data?")
    st.write(
        "The models were tested on a later period of the dataset that was kept separate from model "
        "development. The figures below describe average forecast errors on that test period."
    )
    metric_df = holdout.copy()
    purchase = metric_df.loc[
        metric_df["target"] == "purchase_days",
        ["model", "mae", "rmse", "wape_pct"],
    ].rename(columns={
        "model": "Forecast method",
        "mae": "Average error (purchase days)",
        "rmse": "Error score (larger misses count more)",
        "wape_pct": "Weighted error (%)",
    })
    receipts = metric_df.loc[
        metric_df["target"] == "retailer_receipts",
        ["model", "mae", "rmse", "wape_pct"],
    ].rename(columns={
        "model": "Forecast method",
        "mae": "Average household error (dataset units)",
        "rmse": "Error score (larger misses count more)",
        "wape_pct": "Weighted error (%)",
    })
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Future shopping days**")
        st.dataframe(purchase, hide_index=True, use_container_width=True)
    with c2:
        st.markdown("**Future retailer sales**")
        st.dataframe(receipts, hide_index=True, use_container_width=True)

    st.caption(
        "Average error = typical size of a miss. Weighted error = total absolute error divided "
        "by total actual sales or purchase days. Lower is better. Dataset monetary units are "
        "reported as provided by the source; no currency conversion is implied."
    )
    st.warning(
        "The sales forecast was better than the two tested global-average alternatives, but it "
        "still underpredicted total test-period receipts by 7.68%. Its test-period average household "
        "error was 234.39 dataset units, compared with 150.25 during rolling development checks. "
        "Use it as an estimate, not a promise."
    )

with tab_customers:
    st.markdown("### Where we expect sales to come from")
    st.write(
        "We ranked households by their predicted retailer sales for the next 107 sequential "
        "DAY-index units, then divided the positive-forecast households into three similarly "
        "sized groups. The chart shows each group's **share of all forecast sales**."
    )

    display_segments = segments.copy()
    if receipt_share_col == "receipt_share_of_forecast":
        display_segments["share_of_forecast_sales_pct"] = display_segments[receipt_share_col] * 100
    elif receipt_share_col in display_segments.columns:
        display_segments["share_of_forecast_sales_pct"] = display_segments[receipt_share_col]

    label_map = {
        "high": "Highest forecast-sales group",
        "medium": "Middle forecast-sales group",
        "low": "Lowest forecast-sales group",
        "no_positive_repeat_forecast": "No repeat sales forecast",
        "no positive repeat forecast": "No repeat sales forecast",
    }
    display_segments["Customer group"] = (
        display_segments[segment_label_col].astype(str).str.lower().map(label_map)
        .fillna(display_segments[segment_label_col].astype(str))
    )
    share_table = display_segments[[
        "Customer group", "households", receipt_forecast_col, "share_of_forecast_sales_pct"
    ]].rename(columns={
        "households": "Number of households",
        receipt_forecast_col: "Predicted retailer sales (dataset units)",
        "share_of_forecast_sales_pct": "Share of forecast sales (%)",
    })
    st.bar_chart(
        share_table.set_index("Customer group")[["Share of forecast sales (%)"]],
        y="Share of forecast sales (%)",
    )
    st.dataframe(share_table, hide_index=True, use_container_width=True)
    st.success(
        f"How to read this: the highest group has {int(high_rows['households'].iloc[0]):,} households "
        f"and contributes {high_share:.2f}% of forecast sales. Each main group contains roughly "
        "the same number of households, so the difference is the sales each group is expected to generate."
        if not high_rows.empty else
        "The customer groups are summaries of predicted retailer sales, not profit groups."
    )
    st.caption(
        "Important: these are forecast-sales groups, not customer-profit tiers. "
        "The 71.13% figure is a share of predicted sales, not a share of customers or profit. "
        "No individual household scores or identities are shown."
    )

with tab_products:
    st.markdown("### Which merchandise categories had the highest recorded sales?")
    st.write(
        "This section looks back at eligible recorded transactions in the development period. "
        "It ranks ordinary merchandise by retailer receipts. These are sales amounts, not product profit."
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
        chart_category = category_view[["commodity", "retailer_receipts"]].copy()
        chart_category = chart_category.rename(columns={
            "commodity": "Product category",
            "retailer_receipts": "Recorded sales (dataset units)",
        }).set_index("Product category")
        st.bar_chart(chart_category)

    st.markdown("### Individual products with the highest recorded sales")
    st.write(
        "The source uses product codes rather than consumer-facing product names. "
        "These rankings show which codes generated the most eligible recorded receipts."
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
        "Quantity units are not standardised across all products. Compare quantities only within "
        "the same product code, not between different products. Fuel and miscellaneous sales "
        "are excluded from these merchandise rankings."
    )

with tab_decisions:
    st.markdown("### Would offering discounts be worth the cost?")
    st.write(
        "The decision tool estimates whether extra sales from a promotion could cover the discount, "
        "other assumed costs and campaign expenses. It compares several ways to choose households "
        "and allows the optimiser to recommend no promotion when none of the offers looks worthwhile."
    )
    st.warning(
        "This is a what-if simulation. Customer response, profit margin, discount funding and "
        "campaign costs are assumptions—not results from a randomised promotion experiment."
    )

    scenario_names = list(policies["scenario"].dropna().astype(str).unique())
    default_index = next(
        (i for i, value in enumerate(scenario_names) if value.lower() == "base"), 0
    )
    selected_scenario = st.selectbox(
        "Choose an assumption setting",
        scenario_names,
        index=default_index,
        help="Conservative, base and optimistic settings use different assumed response and cost inputs.",
    )
    scenario_rows = policies.loc[
        policies["scenario"].astype(str) == selected_scenario
    ].copy()

    policy_labels = {
        "no_action": "No promotion (keep the budget)",
        "random_uniform_5pct": "Choose households at random (5% offer)",
        "forecast_value_5pct": "Offer to highest forecast-sales households (5%)",
        "rfm_priority_5pct": "Prioritise recent and frequent shoppers (5%)",
        "scenario_milp": "Optimiser's recommended offer plan",
        "no action": "No promotion (keep the budget)",
        "random 5%": "Choose households at random (5% offer)",
        "forecast-value 5%": "Offer to highest forecast-sales households (5%)",
        "rfm-priority 5%": "Prioritise recent and frequent shoppers (5%)",
        "scenario milp": "Optimiser's recommended offer plan",
    }
    scenario_rows["Strategy"] = (
        scenario_rows["policy"].astype(str).str.lower().map(policy_labels)
        .fillna(scenario_rows["policy"].astype(str))
    )

    display_policy_cols = ["Strategy"]
    policy_rename = {
        "contacts": "Households contacted",
        "promo_spend": "Estimated promotion cost (dataset units)",
        "budget_utilization": "Share of budget used",
        "expected_incremental_contribution_scenario": "Estimated extra contribution (dataset units)",
        "contribution": "Estimated extra contribution (dataset units)",
    }
    for col in policy_rename:
        if col in scenario_rows.columns and col not in display_policy_cols:
            display_policy_cols.append(col)
    policy_display = scenario_rows[display_policy_cols].rename(columns=policy_rename)
    if "Share of budget used" in policy_display.columns:
        policy_display["Share of budget used"] = (
            pd.to_numeric(policy_display["Share of budget used"], errors="coerce") * 100
        ).round(1)
        policy_display = policy_display.rename(columns={"Share of budget used": "Budget used (%)"})
    st.dataframe(policy_display, hide_index=True, use_container_width=True)
    if contribution_col in scenario_rows.columns:
        policy_chart = scenario_rows[["Strategy", contribution_col]].copy().set_index("Strategy")
        policy_chart = policy_chart.rename(columns={
            contribution_col: "Estimated extra contribution (dataset units)"
        })
        st.bar_chart(policy_chart)

    a, b, c = st.columns(3)
    a.metric(
        "Maximum promotion budget",
        number(constraints["budget_cap_dataset_units"]),
        help="A model constraint equal to 3% of forecast retailer sales in the eligible decision group.",
    )
    b.metric(
        "Maximum households to contact",
        f"{int(constraints['contact_cap']):,}",
        help="The model cannot contact more than 20% of the positive-forecast group.",
    )
    c.metric(
        "Budget set aside",
        f"{constraints['budget_share_of_forecast_receipts_pct']:.1f}%",
        help="The budget cap is set as a share of forecast retailer sales; it is not actual company-approved budget.",
    )

    st.markdown("### What would need to change for a promotion to pay off?")
    st.write(
        "The chart tests increasingly strong customer-response assumptions. It asks: "
        "if promotions generated more additional sales than currently assumed, when would "
        "the estimated benefit first exceed the estimated costs?"
    )
    if "base_scenario_uplift_scale" in sensitivity.columns:
        scale_col = "base_scenario_uplift_scale"
        value_col = "expected_incremental_contribution_scenario"
    else:
        scale_col = "uplift_multiplier"
        value_col = "contribution"
    sensitivity_display = sensitivity.copy()
    sensitivity_display = sensitivity_display.rename(columns={
        scale_col: "Customer response assumption (multiple)",
        "selected_contacts": "Households selected",
        "contacts": "Households selected",
        value_col: "Estimated extra contribution (dataset units)",
        "contribution": "Estimated extra contribution (dataset units)",
        "promo_spend": "Estimated promotion cost (dataset units)",
        "spend": "Estimated promotion cost (dataset units)",
    })
    st.line_chart(
        sensitivity_display.set_index("Customer response assumption (multiple)")[
            ["Estimated extra contribution (dataset units)"]
        ]
    )
    st.dataframe(sensitivity_display, hide_index=True, use_container_width=True)
    st.caption(
        "A 4× point means four times the response curve assumed in the base case. "
        "It is a sensitivity test, not an observed customer response or a measured treatment effect."
    )

    st.markdown("### How much extra response is needed to break even?")
    st.write(
        "Break-even is the response level at which the estimated benefit and estimated cost of "
        "an offer are equal. The multiplier is measured relative to the response assumptions "
        "already entered into this research scenario."
    )
    break_even_display = break_even.copy()
    if "median_required_uplift_multiplier" in break_even_display.columns:
        median_col = "median_required_uplift_multiplier"
    else:
        median_col = "break_even_uplift_multiplier_median"
    break_even_display["Customer group"] = (
        break_even_display["segment"].astype(str).str.lower().map({
            "high": "Highest forecast-sales group",
            "medium": "Middle forecast-sales group",
            "low": "Lowest forecast-sales group",
        }).fillna(break_even_display["segment"].astype(str))
    )
    break_even_cols = ["Customer group", "offer_depth", median_col]
    break_even_display = break_even_display[break_even_cols].rename(columns={
        "offer_depth": "Discount offered",
        median_col: "Response multiple needed to break even",
    })
    if "Discount offered" in break_even_display.columns:
        break_even_display["Discount offered"] = break_even_display["Discount offered"].apply(
            lambda value: f"{float(value):.0%}" if isinstance(value, (int, float)) else str(value)
        )
    st.dataframe(break_even_display, hide_index=True, use_container_width=True)

    stability = data.get("decision_stability")
    if stability is not None and not stability.empty:
        with st.expander("Why does the dashboard show that the optimiser selected no households?"):
            st.write(
                "Under the current conservative, base and optimistic assumptions, every available "
                "offer has an estimated contribution of zero or less after assumed costs. The "
                "optimiser therefore chooses no promotion. Empty selections are not evidence that "
                "real-world promotions never work."
            )
    st.success(
        "Current result: the optimiser recommends keeping the budget unspent under all three "
        "standard assumption settings. A positive simulated result first appears at 4× the base "
        "response assumption. This is a scenario result, not a real campaign forecast."
    )

with tab_method:
    st.markdown("### Where the information comes from")
    provenance = data["provenance"]
    row_count = int(provenance.get("phase2e_transaction_rows", 2595732))
    cutoff = int(provenance.get("development_day_cutoff_inclusive", 604))
    horizon = int(provenance.get("forecast_horizon_day_index_units", 107))
    holdout_start = int(snapshot["provenance"]["holdout_day_start"])
    holdout_end = int(snapshot["provenance"]["holdout_day_end"])
    st.write(
        f"The analysis uses {row_count:,} eligible source transaction rows. "
        f"Model development uses history through DAY {cutoff}. The forecast covers "
        f"{horizon} sequential DAY-index units."
    )
    st.write(
        f"The forecast was checked once on the later historical period, DAY {holdout_start}–{holdout_end}. "
        "That test period was kept separate from model development."
    )

    st.markdown("### Simple explanation of the modelling")
    with st.expander("How does the repeat-purchase forecast work?"):
        st.write(
            "The BG/NBD statistical model uses how often a household bought, how recently it "
            "bought and how long it has been observed to estimate future purchase days."
        )
    with st.expander("How are future sales estimated?"):
        st.write(
            "For each household, the project combines its historical purchase rate with its "
            "average eligible receipts per purchase day. The result is an estimate of retailer "
            "receipts over the forecast horizon—not lifetime value or profit."
        )
    with st.expander("How does the promotion optimiser work?"):
        st.write(
            "It tests available discount levels and chooses the combination with the highest "
            "estimated extra contribution, while staying within the promotion budget and "
            "household contact limit. It can choose no action."
        )
    with st.expander("What do the forecast error measures mean?"):
        st.write(
            "Average error (MAE) is the typical absolute gap between a forecast and the actual "
            "result. RMSE gives greater weight to large errors. Weighted percentage error (WAPE) "
            "shows the total absolute error relative to the total actual amount. Lower values "
            "are better for all three."
        )

    st.markdown("### What this dashboard cannot tell you")
    st.markdown(
        """
        - It does not calculate verified customer lifetime profit or product gross margin.
        - It does not know the retailer's complete cost of goods, fulfilment, payment or service costs.
        - It has not measured the causal effect of a discount on customer behaviour.
        - It cannot guarantee future sales, campaign returns or business outcomes.
        - It does not display household identities, individual predictions or offer assignments.
        """
    )
    st.markdown("### Research records")
    st.markdown(f"- [Phase 4B forecast test]({PHASE4B_RUN_URL})")
    st.markdown(f"- [Phase 8 analysis run]({PHASE8_RUN_URL})")
    st.markdown("[Project source and technical reports](https://github.com/Harshithpatali/PROFITMATH-AI)")

