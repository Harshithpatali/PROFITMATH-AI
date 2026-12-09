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
st.subheader("Retail customer, product and scenario contribution intelligence")
st.caption(
    "A portfolio research prototype connecting customer forecasts, merchandise intelligence "
    "and constrained marketing decisions."
)

st.warning(
    "Research scenario, not verified company profit. Customer receipts are not contribution profit. "
    "Promotion response and finance inputs are illustrative assumptions—not experimentally estimated uplift."
)

left, right = st.columns([3, 1])
with left:
    st.markdown(
        "Move from historical purchase behaviour to forecast customer value, product/category "
        "insights and budget-constrained promotional decisions."
    )
with right:
    st.markdown(f"[Phase 8 workflow]({PHASE8_RUN_URL}) · [Aggregate artifact]({PHASE8_ARTIFACT_URL})")
    st.markdown(f"[One-time Phase 4B holdout]({PHASE4B_RUN_URL})")

tab_overview, tab_customers, tab_products, tab_decisions, tab_method = st.tabs(
    ["Overview", "Customer intelligence", "Product intelligence", "Decision engine", "Methodology"]
)

with tab_overview:
    segment_label_col = (
        "forecast_value_segment" if "forecast_value_segment" in segments.columns else "segment"
    )
    high = segments.loc[segments[segment_label_col].astype(str).str.lower() == "high"]
    if not high.empty and "receipt_share_of_forecast" in high.columns:
        high_share = float(high["receipt_share_of_forecast"].iloc[0] * 100)
    elif not high.empty and "forecast_receipt_share_pct" in high.columns:
        high_share = float(high["forecast_receipt_share_pct"].iloc[0])
    else:
        high_share = 0.0
    base_opt = policies.loc[
        (policies["scenario"].astype(str).str.lower() == "base")
        & (policies["policy"].astype(str).str.lower().isin(["scenario_milp", "scenario milp"]))
    ]
    base_contacts = int(base_opt["contacts"].iloc[0]) if not base_opt.empty else 0
    contribution_col = (
        "expected_incremental_contribution_scenario"
        if "expected_incremental_contribution_scenario" in policies.columns
        else "contribution"
    )

    k1, k2, k3, k4 = st.columns(4)
    scored_households = (
        int(data["summary"]["customer_intelligence"]["scored_households"])
        if data.get("summary")
        else int(segments["households"].sum())
    )
    k1.metric("Households scored", f"{scored_households:,}")
    k2.metric("Positive forecast population", f"{int(constraints['decision_population']):,}")
    k3.metric("High-tier receipt share", f"{high_share:.1f}%")
    k4.metric("Base-case offers selected", f"{base_contacts:,}")

    st.markdown("### Frozen out-of-time forecast performance")
    metric_df = holdout.copy()
    purchase = metric_df.loc[metric_df["target"] == "purchase_days", ["model", "mae", "rmse", "wape_pct"]]
    receipts = metric_df.loc[metric_df["target"] == "retailer_receipts", ["model", "mae", "rmse", "wape_pct"]]
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Purchase-day forecasts**")
        st.dataframe(purchase, hide_index=True, use_container_width=True)
    with c2:
        st.markdown("**Retailer-receipt forecasts**")
        st.dataframe(receipts, hide_index=True, use_container_width=True)

    st.info(
        "The frozen receipt forecast beat the global-mean alternatives, but its final-holdout MAE "
        "was 234.39 versus 150.25 in rolling validation, and it underpredicted aggregate receipts by 7.68%. "
        "The forecast is useful evidence, not a perfect customer value estimate."
    )

with tab_customers:
    st.markdown("### Forecast-receipt segments")
    st.caption(
        "Terciles of predicted retailer receipts among households with positive forecast receipts. "
        "These are value tiers based on a model forecast, not profit tiers."
    )
    display_segments = segments.copy()
    if "forecast_receipt_share_pct" not in display_segments and "receipt_share_of_forecast" in display_segments:
        display_segments["forecast_receipt_share_pct"] = display_segments["receipt_share_of_forecast"] * 100
    chart_key = (
        "predicted_retailer_receipts"
        if "predicted_retailer_receipts" in display_segments
        else "forecast_receipts"
    )
    segment_label_col = (
        "forecast_value_segment" if "forecast_value_segment" in display_segments.columns else "segment"
    )
    st.dataframe(display_segments, hide_index=True, use_container_width=True)
    st.bar_chart(display_segments.set_index(segment_label_col)[[chart_key]])
    st.caption("Only aggregate segment totals are shown; customer identifiers, individual scores and allocations are not exported.")

with tab_products:
    st.markdown("### Merchandise category intelligence")
    st.caption(
        "Rankings use eligible positive retailer receipts for classified merchandise only. "
        "Gasoline/fuel and miscellaneous sales are excluded from product rankings."
    )
    category_view = categories.copy()
    if "receipt_share" in category_view.columns and "receipt_share_pct" not in category_view.columns:
        category_view["receipt_share_pct"] = category_view["receipt_share"] * 100
    category_view = category_view.head(15)
    category_label_col = "commodity"
    show_cols = [
        col for col in ["department", category_label_col, "households",
                        "retailer_receipts", "receipt_share_pct"] if col in category_view.columns
    ]
    st.dataframe(category_view[show_cols], hide_index=True, use_container_width=True)
    if "retailer_receipts" in category_view.columns:
        st.bar_chart(category_view.set_index(category_label_col)[["retailer_receipts"]])

    st.markdown("### Leading products by retailer receipts")
    product_view = products.head(20).copy()
    product_cols = [
        col for col in ["PRODUCT_ID", "product_id", "department", "commodity",
                        "households", "retailer_receipts", "native_quantity_sum",
                        "unit_eligible_transactions"] if col in product_view.columns
    ]
    st.dataframe(product_view[product_cols], hide_index=True, use_container_width=True)
    st.caption(
        "Native quantity is displayed only for eligible rows within each PRODUCT_ID. "
        "Do not compare or sum units across different products."
    )

with tab_decisions:
    st.markdown("### Scenario policy comparison")
    st.caption(
        "Contribution figures are generated from illustrative response and cost assumptions. "
        "They are not measured campaign outcomes."
    )
    scenario_names = list(policies["scenario"].dropna().astype(str).unique())
    default_index = scenario_names.index("base") if "base" in scenario_names else 0
    selected_scenario = st.selectbox("Economic scenario", scenario_names, index=default_index)
    scenario_rows = policies.loc[policies["scenario"].astype(str) == selected_scenario].copy()
    if "policy" in scenario_rows.columns and contribution_col in scenario_rows.columns:
        st.bar_chart(scenario_rows.set_index("policy")[[contribution_col]])
    show_policy_cols = [
        col for col in ["policy", "contacts", "promo_spend", "budget_utilization",
                        contribution_col, "policy_regret_vs_scenario_milp"] if col in scenario_rows.columns
    ]
    st.dataframe(scenario_rows[show_policy_cols], hide_index=True, use_container_width=True)

    a, b, c = st.columns(3)
    a.metric("Forecast-receipt budget cap", number(constraints["budget_cap_dataset_units"]))
    b.metric("Contact cap", f"{int(constraints['contact_cap']):,}")
    c.metric("Budget share", f"{constraints['budget_share_of_forecast_receipts_pct']:.1f}%")

    st.markdown("### Base-scenario uplift sensitivity")
    st.caption("The x-axis scales the assumed segment/depth response curve; it does not represent estimated treatment effect.")
    if "base_scenario_uplift_scale" in sensitivity.columns:
        sensitivity_chart = sensitivity.set_index("base_scenario_uplift_scale")[[
            "expected_incremental_contribution_scenario"
        ]]
    else:
        sensitivity_chart = sensitivity.set_index("uplift_multiplier")[["contribution"]]
    st.line_chart(sensitivity_chart)
    st.dataframe(sensitivity, hide_index=True, use_container_width=True)

    st.markdown("### Median break-even response multiplier")
    st.caption("Multiplier relative to each segment's current assumed uplift schedule.")
    st.dataframe(break_even, hide_index=True, use_container_width=True)
    stability = data.get("decision_stability")
    if stability is not None and not stability.empty:
        st.markdown("### Scenario decision-set stability")
        st.dataframe(stability, hide_index=True, use_container_width=True)
        if (
            "stability_status" in stability.columns
            and stability["stability_status"].astype(str).eq("not_informative_no_offers_selected").any()
        ):
            st.info("The standard scenarios all select no offers. Empty-set overlap is not interpreted as perfect stability.")

    st.warning(
        "Current conservative/base/optimistic assumptions select no offers. The first tested base-case "
        "sensitivity point with a positive solution is 4× the assumed response curve. This is a break-even "
        "stress test—not evidence that customers actually respond at that level."
    )

with tab_method:
    st.markdown("### Data and temporal protocol")
    provenance = data["provenance"]
    st.write(
        f"Source transaction contract: {int(provenance.get('phase2e_transaction_rows', 2595732)):,} rows."
    )
    cutoff = int(provenance.get("development_day_cutoff_inclusive", 604))
    horizon = int(provenance.get("forecast_horizon_day_index_units", 107))
    st.write(f"Forecast development cutoff: DAY ≤ {cutoff}. Forecast horizon: {horizon} sequential DAY-index units.")
    st.write(
        f"Phase 4B final holdout: DAY {snapshot['provenance']['holdout_day_start']}–"
        f"{snapshot['provenance']['holdout_day_end']}, evaluated exactly once."
    )
    st.markdown("### Interpretation boundaries")
    st.write(data["interpretation_notice"])
    st.markdown(
        """
        - SALES_VALUE is retailer receipts, not verified customer spend, gross margin or contribution profit.
        - Product/category rankings are receipt-based and exclude non-merchandise eligibility classes.
        - Forecast contribution proxies apply assumed margin/cost rates; they are not observed profit.
        - Promotion response, redemption, discount funding and campaign costs are scenario assumptions.
        - Coupon redemption is not randomized treatment assignment, and the conflicted causal panel is not used to estimate uplift.
        - Policy regret and decision-set sensitivity are simulator diagnostics, not empirical policy outcomes.
        - No household-level records or customer-level offer allocation is published.
        """
    )
    st.markdown("### Reproducibility")
    st.markdown(f"- [Phase 4B one-time holdout workflow]({PHASE4B_RUN_URL})")
    st.markdown(f"- [Phase 8 analysis workflow]({PHASE8_RUN_URL})")
    st.markdown("[Source code and documentation](https://github.com/Harshithpatali/PROFITMATH-AI)")
