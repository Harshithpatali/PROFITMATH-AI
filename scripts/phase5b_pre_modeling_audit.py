from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import duckdb

def q(path):
    return "'" + str(path.resolve()).replace("'", "''") + "'"

def run(source: Path, out: Path):
    if not source.is_file() or source.stat().st_size == 0:
        raise ValueError("Missing Phase 2E Parquet")
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "duckdb_tmp"
    tmp.mkdir(exist_ok=True)
    con = duckdb.connect()
    con.execute("SET memory_limit='4GB'")
    con.execute("SET threads=2")
    con.execute("SET preserve_insertion_order=false")
    con.execute(f"SET temp_directory={q(tmp)}")
    con.execute(f"CREATE VIEW tx AS SELECT * FROM read_parquet({q(source)})")
    cols = {r[0] for r in con.execute("DESCRIBE tx").fetchall()}
    required = {"household_key","PRODUCT_ID","STORE_ID","DAY","QUANTITY","SALES_VALUE",
                "quantity_numeric","sales_value_numeric","product_analytical_class",
                "within_product_unit_demand_eligible","loyalty_card_price_formula_candidate",
                "non_loyalty_card_price_formula_candidate"}
    if required - cols:
        raise ValueError("Missing contract fields: " + str(sorted(required-cols)))
    loyalty_fields = sorted(c for c in cols if any(x in c.lower() for x in
                           ("loyalty","card_status","member_status","pricing_status")))
    con.execute("""CREATE VIEW eligible AS SELECT *,
        try_cast(DAY AS BIGINT) day_index,
        try_cast(loyalty_card_price_formula_candidate AS DOUBLE) loyalty_price,
        try_cast(non_loyalty_card_price_formula_candidate AS DOUBLE) nonloyalty_price
        FROM tx WHERE within_product_unit_demand_eligible
        AND try_cast(QUANTITY AS DOUBLE)>0
        AND nullif(trim(PRODUCT_ID),'') IS NOT NULL
        AND nullif(trim(STORE_ID),'') IS NOT NULL
        AND try_cast(DAY AS BIGINT) IS NOT NULL""")
    vals = con.execute("""SELECT count(*),
        count(*) FILTER(WHERE loyalty_price IS NOT NULL),
        count(*) FILTER(WHERE nonloyalty_price IS NOT NULL),
        count(*) FILTER(WHERE loyalty_price IS NOT NULL AND nonloyalty_price IS NOT NULL
                         AND abs(loyalty_price-nonloyalty_price)>1e-9),
        count(*) FILTER(WHERE loyalty_price<=0),
        count(*) FILTER(WHERE nonloyalty_price<=0),
        count(DISTINCT PRODUCT_ID), count(DISTINCT STORE_ID), count(DISTINCT day_index)
        FROM eligible""").fetchone()
    con.execute(f"""COPY (
        SELECT PRODUCT_ID, STORE_ID, count(DISTINCT day_index) observed_days,
          min(day_index) first_day, max(day_index) last_day,
          count(DISTINCT round(loyalty_price,4)) FILTER(WHERE loyalty_price>0) loyalty_distinct_prices,
          count(DISTINCT round(nonloyalty_price,4)) FILTER(WHERE nonloyalty_price>0) nonloyalty_distinct_prices,
          stddev_samp(loyalty_price) FILTER(WHERE loyalty_price>0) loyalty_price_sd,
          stddev_samp(nonloyalty_price) FILTER(WHERE nonloyalty_price>0) nonloyalty_price_sd,
          min(loyalty_price) FILTER(WHERE loyalty_price>0) loyalty_price_min,
          max(loyalty_price) FILTER(WHERE loyalty_price>0) loyalty_price_max,
          min(nonloyalty_price) FILTER(WHERE nonloyalty_price>0) nonloyalty_price_min,
          max(nonloyalty_price) FILTER(WHERE nonloyalty_price>0) nonloyalty_price_max
        FROM eligible GROUP BY 1,2 ORDER BY 1,2
    ) TO {q(out/'product_store_price_support.parquet')} (FORMAT PARQUET, COMPRESSION ZSTD)""")
    con.execute(f"""COPY (
        WITH daily AS (SELECT PRODUCT_ID,STORE_ID,day_index,
          sum(quantity_numeric) qty,sum(sales_value_numeric) FILTER(WHERE sales_value_numeric>0) receipts,
          count(*) n FROM eligible GROUP BY 1,2,3),
        bounds AS (SELECT PRODUCT_ID,STORE_ID,min(day_index) first_day,max(day_index) last_day
          FROM daily GROUP BY 1,2),
        cal AS (SELECT PRODUCT_ID,STORE_ID,day_index FROM bounds,
          LATERAL generate_series(first_day,last_day) g(day_index))
        SELECT c.PRODUCT_ID,c.STORE_ID,c.day_index,coalesce(d.qty,0) quantity_units,
          coalesce(d.receipts,0) retailer_receipts,coalesce(d.n,0) transaction_rows,
          (d.day_index IS NOT NULL) transaction_observed,(d.day_index IS NULL) no_transaction_observed,
          false zero_demand_label_approved,
          'unobserved_transaction_day_not_verified_in_stock' absent_day_semantics
        FROM cal c LEFT JOIN daily d USING(PRODUCT_ID,STORE_ID,day_index)
    ) TO {q(out/'product_store_active_interval_calendar.parquet')} (FORMAT PARQUET, COMPRESSION ZSTD)""")
    days=[int(r[0]) for r in con.execute("SELECT DISTINCT day_index FROM eligible ORDER BY day_index").fetchall()]
    if len(days)<100: raise ValueError("Insufficient DAY indices for temporal audit")
    holdout_pos=int(len(days)*.85)
    origins=[]
    for fraction in (.60,.65,.70,.75,.80):
        end=int(len(days)*fraction); stop=min(end+28,holdout_pos)
        if end>0 and stop>end:
            origins.append({"train_end_day_index":days[end-1],"validation_start_day_index":days[end],
                "validation_end_day_index":days[stop-1],"train_days":end,"validation_days":stop-end})
    cal=con.execute(f"""SELECT count(*),count(*) FILTER(WHERE no_transaction_observed)
        FROM read_parquet({q(out/'product_store_active_interval_calendar.parquet')})""").fetchone()
    support=con.execute(f"""SELECT count(*),count(*) FILTER(WHERE observed_days>=30),
        median(observed_days),quantile_cont(observed_days,.9)
        FROM read_parquet({q(out/'product_store_price_support.parquet')})""").fetchone()
    digest=hashlib.sha256(source.read_bytes()).hexdigest()
    result={"phase":"5B","contract_version":"1.0.0","input_sha256":digest,
      "price_semantics":{"eligible_transaction_rows":int(vals[0]),"loyalty_candidate_rows":int(vals[1]),
        "nonloyalty_candidate_rows":int(vals[2]),"candidate_disagreement_rows":int(vals[3]),
        "nonpositive_loyalty_rows":int(vals[4]),"nonpositive_nonloyalty_rows":int(vals[5]),
        "products":int(vals[6]),"stores":int(vals[7]),"distinct_DAY_indices":int(vals[8]),
        "loyalty_related_source_fields":loyalty_fields,"transaction_level_loyalty_status_established":False,
        "price_formula_selected":False},
      "price_support":{"product_store_pairs":int(support[0]),"pairs_with_30plus_days":int(support[1]),
        "median_observed_days":float(support[2]),"p90_observed_days":float(support[3])},
      "active_interval_calendar":{"cells":int(cal[0]),"no_transaction_cells":int(cal[1]),
        "zero_demand_label_approved":False,
        "interpretation":"Calendar spans first to last observed positive-quantity transaction for each product-store pair. Missing transaction days are not verified in-stock zero demand."},
      "temporal_validation":{"time_key":"DAY is sequential, not calendar time","distinct_days":len(days),
        "development_end":days[int(len(days)*.70)-1],"validation_start":days[int(len(days)*.70)],
        "final_holdout_start":days[holdout_pos],"final_holdout_customer_rows_materialized":False,
        "primary_split":"chronological 70/15/15","rolling_origin_candidates":origins},
      "modeling_gate":{"price_elasticity_estimation_approved":False,"zero_demand_forecasting_approved":False,
        "promotion_join_approved":False,"reason":"Price regime and in-stock assortment are not established; promotion conflicts and DAY-to-WEEK mapping remain unresolved."},
      "outputs":["phase5b_pre_modeling_audit.json","product_store_price_support.parquet",
        "product_store_active_interval_calendar.parquet"],"models_fitted":False}
    (out/"phase5b_pre_modeling_audit.json").write_text(json.dumps(result,indent=2,allow_nan=False))
    con.close()
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--input",default="data/phase2e/transaction_analytics_contract.parquet")
    p.add_argument("--output-dir",default="reports/phase5b")
    a=p.parse_args()
    print(json.dumps(run(Path(a.input),Path(a.output_dir)),indent=2))
