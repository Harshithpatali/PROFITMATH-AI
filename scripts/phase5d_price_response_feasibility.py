from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import duckdb

VERSION = "1.0.0"

def q(path: Path) -> str:
    return "'" + str(path.resolve()).replace("'", "''") + "'"

def finite(value):
    if value is None:
        return None
    value = float(value)
    return value if math.isfinite(value) else None

def run(source: Path, out: Path, memory_limit: str = "4GB", threads: int = 2) -> dict:
    if not source.is_file() or not source.stat().st_size:
        raise ValueError("Neon-exported product-store panel is missing or empty")
    out.mkdir(parents=True, exist_ok=True)
    temp = out / "duckdb_tmp"
    temp.mkdir(exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET memory_limit='{memory_limit}'")
    con.execute(f"SET threads={int(threads)}")
    con.execute("SET preserve_insertion_order=false")
    con.execute(f"SET temp_directory={q(temp)}")
    con.execute(f"CREATE VIEW tx AS SELECT * FROM read_csv_auto({q(source)},header=true)")
    cols = {r[0] for r in con.execute("DESCRIBE tx").fetchall()}
    required = {"PRODUCT_ID", "STORE_ID", "day_index", "quantity_units_within_product", "source_transaction_rows", "purchasing_households", "retailer_receipts", "loyalty_card_price_candidate_weighted", "non_loyalty_card_price_candidate_weighted"}
    if required - cols:
        raise ValueError("Missing required panel fields: " + ", ".join(sorted(required - cols)))
    con.execute("""CREATE TABLE ranked_days AS
      SELECT day_index,row_number() OVER(ORDER BY day_index) day_rank
      FROM(SELECT DISTINCT try_cast(day_index AS BIGINT) day_index FROM tx
           WHERE try_cast(day_index AS BIGINT) IS NOT NULL)""")
    n = int(con.execute("SELECT count(*) FROM ranked_days").fetchone()[0])
    if n < 40:
        raise ValueError("Fewer than 40 distinct DAY indices")
    end_rank = int(math.floor(n * .85))
    end_day = int(con.execute("SELECT max(day_index) FROM ranked_days WHERE day_rank=?", [end_rank]).fetchone()[0])
    con.execute("""CREATE TABLE panel AS
      SELECT t.PRODUCT_ID,t.STORE_ID,try_cast(t.day_index AS BIGINT) day_index,
        d.day_rank,try_cast(t.quantity_units_within_product AS DOUBLE) quantity,
        try_cast(t.source_transaction_rows AS BIGINT) transaction_rows,
        try_cast(t.purchasing_households AS BIGINT) purchasing_households,
        try_cast(t.retailer_receipts AS DOUBLE) retailer_receipts,
        try_cast(t.loyalty_card_price_candidate_weighted AS DOUBLE) regular_price,
        try_cast(t.non_loyalty_card_price_candidate_weighted AS DOUBLE) discounted_price
      FROM tx t JOIN ranked_days d ON try_cast(t.day_index AS BIGINT)=d.day_index
      WHERE d.day_rank<=?""", [end_rank])
    base = con.execute("""SELECT count(*) panel_rows,count(DISTINCT PRODUCT_ID) products,
      count(DISTINCT STORE_ID) stores,count(DISTINCT day_index) day_indices,
      count(DISTINCT PRODUCT_ID||'|'||STORE_ID) product_store_pairs,
      min(day_index) first_day_index,max(day_index) last_day_index,
      sum(transaction_rows) source_transaction_rows
      FROM panel""").fetchdf().iloc[0].to_dict()
    con.execute("""CREATE TABLE pair_support AS
      SELECT PRODUCT_ID,STORE_ID,count(*) observed_purchase_days,
        count(DISTINCT round(regular_price,4)) FILTER(WHERE regular_price>0) regular_price_levels,
        count(DISTINCT round(discounted_price,4)) FILTER(WHERE discounted_price>0) discounted_price_levels,
        count(*) FILTER(WHERE regular_price>0 AND discounted_price>0 AND abs(regular_price-discounted_price)>1e-9) candidate_disagreement_days,
        count(*) FILTER(WHERE regular_price>0 AND discounted_price>0) both_candidate_days,
        min(day_index) first_observed_day,max(day_index) last_observed_day
      FROM panel GROUP BY PRODUCT_ID,STORE_ID""")
    support = con.execute("""SELECT count(*) pairs,
      count(*) FILTER(WHERE observed_purchase_days>=5) pairs_5plus_days,
      count(*) FILTER(WHERE observed_purchase_days>=10) pairs_10plus_days,
      count(*) FILTER(WHERE observed_purchase_days>=30) pairs_30plus_days,
      median(observed_purchase_days) median_observed_days,
      quantile_cont(observed_purchase_days,.9) p90_observed_days,
      count(*) FILTER(WHERE regular_price_levels>1) pairs_regular_price_varies,
      count(*) FILTER(WHERE discounted_price_levels>1) pairs_discounted_price_varies,
      count(*) FILTER(WHERE regular_price_levels>1 AND observed_purchase_days>=10) regular_varies_10plus,
      count(*) FILTER(WHERE discounted_price_levels>1 AND observed_purchase_days>=10) discounted_varies_10plus
      FROM pair_support""").fetchdf().iloc[0].to_dict()
    con.execute("""CREATE TABLE candidate_rows AS
      SELECT *,ln(quantity) log_quantity,ln(regular_price) log_regular_price,
        ln(discounted_price) log_discounted_price,
        ln(purchasing_households) log_purchasing_households
      FROM panel
      WHERE quantity>0 AND purchasing_households>0
        AND regular_price>0 AND discounted_price>0""")
    candidate = con.execute("""SELECT count(*) eligible_rows,
      count(*) FILTER(WHERE abs(regular_price-discounted_price)>1e-9) disagreement_rows,
      count(DISTINCT PRODUCT_ID||'|'||STORE_ID) eligible_pairs,
      count(*) FILTER(WHERE regular_price=discounted_price) same_price_rows,
      corr(log_regular_price,log_quantity) raw_regular_price_quantity_corr,
      corr(log_discounted_price,log_quantity) raw_discounted_price_quantity_corr,
      corr(log_regular_price,log_purchasing_households) regular_price_household_count_corr,
      corr(log_discounted_price,log_purchasing_households) discounted_price_household_count_corr
      FROM candidate_rows""").fetchdf().iloc[0].to_dict()
    con.execute("""CREATE TABLE within_pair AS
      SELECT *,log_regular_price-avg(log_regular_price) OVER(PARTITION BY PRODUCT_ID,STORE_ID) regular_price_pair_demeaned,
        log_discounted_price-avg(log_discounted_price) OVER(PARTITION BY PRODUCT_ID,STORE_ID) discounted_price_pair_demeaned,
        log_quantity-avg(log_quantity) OVER(PARTITION BY PRODUCT_ID,STORE_ID) quantity_pair_demeaned
      FROM candidate_rows""")
    demeaned = con.execute("""SELECT corr(regular_price_pair_demeaned,quantity_pair_demeaned) regular_pair_demeaned_corr,
      corr(discounted_price_pair_demeaned,quantity_pair_demeaned) discounted_pair_demeaned_corr
      FROM within_pair""").fetchdf().iloc[0].to_dict()
    con.execute("""CREATE TABLE two_way_demeaned AS
      SELECT *,
        log_regular_price
          -avg(log_regular_price) OVER(PARTITION BY PRODUCT_ID,STORE_ID)
          -avg(log_regular_price) OVER(PARTITION BY day_index)
          +avg(log_regular_price) OVER() regular_price_two_way_demeaned,
        log_discounted_price
          -avg(log_discounted_price) OVER(PARTITION BY PRODUCT_ID,STORE_ID)
          -avg(log_discounted_price) OVER(PARTITION BY day_index)
          +avg(log_discounted_price) OVER() discounted_price_two_way_demeaned,
        log_quantity
          -avg(log_quantity) OVER(PARTITION BY PRODUCT_ID,STORE_ID)
          -avg(log_quantity) OVER(PARTITION BY day_index)
          +avg(log_quantity) OVER() quantity_two_way_demeaned
      FROM candidate_rows""")
    two_way = con.execute("""SELECT corr(regular_price_two_way_demeaned,quantity_two_way_demeaned) regular_price_two_way_demeaned_corr,
      corr(discounted_price_two_way_demeaned,quantity_two_way_demeaned) discounted_price_two_way_demeaned_corr
      FROM two_way_demeaned""").fetchdf().iloc[0].to_dict()
    con.execute("""CREATE TABLE ordered AS
      SELECT *,lead(log_regular_price) OVER(PARTITION BY PRODUCT_ID,STORE_ID ORDER BY day_rank) next_observed_regular_log_price,
        lead(log_discounted_price) OVER(PARTITION BY PRODUCT_ID,STORE_ID ORDER BY day_rank) next_observed_discounted_log_price
      FROM candidate_rows""")
    lead = con.execute("""SELECT corr(next_observed_regular_log_price,log_quantity) next_regular_price_current_quantity_corr,
      corr(next_observed_discounted_log_price,log_quantity) next_discounted_price_current_quantity_corr,
      count(*) FILTER(WHERE next_observed_regular_log_price IS NOT NULL) lead_comparison_rows
      FROM ordered""").fetchdf().iloc[0].to_dict()
    con.execute("""CREATE TABLE pair_variation AS
      SELECT PRODUCT_ID,STORE_ID,count(*) n,
        corr(log_regular_price,log_quantity) regular_price_quantity_corr,
        corr(log_discounted_price,log_quantity) discounted_price_quantity_corr,
        stddev_pop(log_regular_price) regular_log_price_sd,
        stddev_pop(log_discounted_price) discounted_log_price_sd
      FROM candidate_rows GROUP BY PRODUCT_ID,STORE_ID""")
    variation = con.execute("""SELECT count(*) pairs_with_2plus_rows,
      count(*) FILTER(WHERE n>=10) pairs_with_10plus_rows,
      median(regular_log_price_sd) median_pair_regular_log_price_sd,
      median(discounted_log_price_sd) median_pair_discounted_log_price_sd,
      median(regular_price_quantity_corr) median_pair_regular_corr,
      median(discounted_price_quantity_corr) median_pair_discounted_corr
      FROM pair_variation WHERE n>=2""").fetchdf().iloc[0].to_dict()
    support_path = out / "phase5d_pair_price_support.csv"
    con.execute(f"""COPY(SELECT * FROM pair_support ORDER BY PRODUCT_ID,STORE_ID)
      TO {q(support_path)} (HEADER,DELIMITER ',')""")
    def records(obj):
        return {k: (None if v is None or (isinstance(v,float) and not math.isfinite(v)) else (int(v) if k in {"panel_rows","products","stores","day_indices","product_store_pairs","source_transaction_rows","eligible_rows","disagreement_rows","eligible_pairs","same_price_rows","pairs","pairs_5plus_days","pairs_10plus_days","pairs_30plus_days","pairs_regular_price_varies","pairs_discounted_price_varies","regular_varies_10plus","discounted_varies_10plus","pairs_with_2plus_rows","pairs_with_10plus_rows","lead_comparison_rows"} else float(v))) for k,v in obj.items()}
    base, support, candidate, demeaned, two_way, lead, variation = [records(x) for x in (base,support,candidate,demeaned,two_way,lead,variation)]
    findings = {
      "price_variation": "Within-pair price variation is present for some product-store histories, but support is highly sparse and does not establish exogenous variation.",
      "endogeneity": [
        "The available daily price fields are quantity-weighted averages across the same purchase-day transactions used to construct quantity. Their construction creates simultaneity and possible mechanical coupling between price and quantity.",
        "Purchasing-household count is contemporaneous and does not remove household composition, demand shocks, stockouts, assortment, or product-mix confounding.",
        "No valid cost, tax, supply, competitor-price, randomized-price, or other excluded instrument is present in the approved panel.",
        "The panel contains observed purchase days only; selection into a purchase day is unobserved and zero-demand outcomes cannot be constructed."
      ],
      "identification": {
        "product_store_fixed_effects": "Can remove time-invariant pair heterogeneity but not time-varying demand shocks or simultaneous price setting.",
        "day_fixed_effects": "Can absorb common day shocks but not product-store-specific shocks or product-store-specific trends.",
        "instrumental_variables": "No defensible excluded instrument identified in the available tables.",
        "randomized_or_quasi_experimental_variation": "Not established.",
        "promotion_controls": "Not available; causal_data join remains blocked.",
        "availability_controls": "Not available; no assortment, inventory, in-stock or stockout fields.",
        "household_composition": "Only contemporaneous purchasing-household counts are available in this aggregate panel."
      },
      "decision": "Descriptive price-support diagnostics only. No defensible causal price-response model is identified from the current approved panel."
    }
    result = {
      "phase": "5D",
      "version": VERSION,
      "input": {"file": source.name, "sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "source": "Neon PostgreSQL profitmath.product_store_day_panel"},
      "chronology": {"distinct_day_indices": n, "analysis_end_rank": end_rank, "analysis_end_day_index": end_day,
        "final_holdout_start_rank_exclusive": end_rank, "final_holdout_rows_materialized": False,
        "final_holdout_rows_scored": False, "day_index_note": "DAY is a sequential index, not a calendar date."},
      "panel": base,
      "price_support": support,
      "candidate_price_diagnostics": candidate,
      "within_product_store_diagnostics": demeaned,
      "product_store_and_day_demeaned_diagnostics": two_way,
      "future_price_placebo_diagnostics": lead,
      "pair_level_variation": variation,
      "identification_assessment": findings,
      "price_semantics": {"formula_selected": False, "loyalty_status_inferred": False,
        "weighted_price_endogeneity_warning": True, "causal_elasticity_estimated": False},
      "modeling_gates": {"price_elasticity_estimation_approved": False, "zero_demand_forecasting_approved": False, "promotion_join_approved": False},
      "outputs": ["phase5d_price_response_feasibility.json", "phase5d_pair_price_support.csv"],
      "models_fitted": [],
      "contribution_profit_estimated": False
    }
    (out / "phase5d_price_response_feasibility.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    con.close()
    return result

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/phase5d/product_store_day_panel.csv")
    parser.add_argument("--output-dir", default="reports/phase5d")
    parser.add_argument("--memory-limit", default="4GB")
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()
    print(json.dumps(run(Path(args.input), Path(args.output_dir), args.memory_limit, args.threads), indent=2, allow_nan=False))

if __name__ == "__main__":
    main()
