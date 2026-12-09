from __future__ import annotations
import argparse, hashlib, json, math
from pathlib import Path
import duckdb

def q(p):
    return "'" + str(p.resolve()).replace("'", "''") + "'"

def run(source: Path, out: Path, memory_limit="4GB", threads=2):
    if not source.is_file() or not source.stat().st_size:
        raise ValueError("Phase 2E Parquet input missing or empty")
    out.mkdir(parents=True, exist_ok=True)
    temp=out/"duckdb_tmp"
    temp.mkdir(exist_ok=True)
    con=duckdb.connect()
    con.execute(f"SET memory_limit='{memory_limit}'")
    con.execute(f"SET threads={int(threads)}")
    con.execute("SET preserve_insertion_order=false")
    con.execute(f"SET temp_directory={q(temp)}")
    con.execute(f"CREATE VIEW tx AS SELECT * FROM read_parquet({q(source)})")
    cols={r[0] for r in con.execute("DESCRIBE tx").fetchall()}
    required={"PRODUCT_ID","STORE_ID","DAY","household_key","quantity_numeric","sales_value_numeric","product_analytical_class","within_product_unit_demand_eligible","loyalty_card_price_formula_candidate","non_loyalty_card_price_formula_candidate"}
    if required-cols:
        raise ValueError("Missing Phase 2E fields: "+", ".join(sorted(required-cols)))
    con.execute("""CREATE TABLE ranked_days AS
      SELECT day_index,row_number() OVER(ORDER BY day_index) day_rank
      FROM(
        SELECT DISTINCT try_cast(DAY AS BIGINT) day_index
        FROM tx
        WHERE within_product_unit_demand_eligible AND quantity_numeric>0
          AND nullif(trim(PRODUCT_ID),'') IS NOT NULL
          AND nullif(trim(STORE_ID),'') IS NOT NULL
          AND try_cast(DAY AS BIGINT) IS NOT NULL
      )""")
    n=int(con.execute("SELECT count(*) FROM ranked_days").fetchone()[0])
    if n<40:
        raise ValueError("Fewer than 40 observed DAY indices; chronological study cannot proceed")
    c1=max(7,int(math.floor(n*.70)))
    c2=max(c1+1,int(math.floor(n*.775)))
    h=max(1,int(math.floor(n*.075)))
    cutoffs=con.execute("SELECT max(day_index) FILTER(WHERE day_rank=?), max(day_index) FILTER(WHERE day_rank=?), max(day_index) FILTER(WHERE day_rank=?) FROM ranked_days",[c1,c2,int(math.floor(n*.85))]).fetchone()
    validation_end=int(cutoffs[2])
    con.execute(f"""CREATE TABLE day_panel AS
      SELECT PRODUCT_ID, STORE_ID, try_cast(DAY AS BIGINT) day_index,
        sum(quantity_numeric) observed_purchase_day_quantity,
        count(*) source_transaction_rows,
        count(DISTINCT household_key) purchasing_households,
        sum(sales_value_numeric) FILTER(WHERE sales_value_numeric>0) retailer_receipts,
        sum(quantity_numeric) FILTER(WHERE try_cast(loyalty_card_price_formula_candidate AS DOUBLE) IS NOT NULL AND try_cast(non_loyalty_card_price_formula_candidate AS DOUBLE) IS NOT NULL) price_quantity,
        sum(try_cast(loyalty_card_price_formula_candidate AS DOUBLE)*quantity_numeric) FILTER(WHERE try_cast(loyalty_card_price_formula_candidate AS DOUBLE) IS NOT NULL AND try_cast(non_loyalty_card_price_formula_candidate AS DOUBLE) IS NOT NULL)
          / nullif(sum(quantity_numeric) FILTER(WHERE try_cast(loyalty_card_price_formula_candidate AS DOUBLE) IS NOT NULL AND try_cast(non_loyalty_card_price_formula_candidate AS DOUBLE) IS NOT NULL),0) regular_price_candidate,
        sum(try_cast(non_loyalty_card_price_formula_candidate AS DOUBLE)*quantity_numeric) FILTER(WHERE try_cast(loyalty_card_price_formula_candidate AS DOUBLE) IS NOT NULL AND try_cast(non_loyalty_card_price_formula_candidate AS DOUBLE) IS NOT NULL)
          / nullif(sum(quantity_numeric) FILTER(WHERE try_cast(loyalty_card_price_formula_candidate AS DOUBLE) IS NOT NULL AND try_cast(non_loyalty_card_price_formula_candidate AS DOUBLE) IS NOT NULL),0) discounted_price_candidate
      FROM tx
      WHERE within_product_unit_demand_eligible AND quantity_numeric>0
        AND nullif(trim(PRODUCT_ID),'') IS NOT NULL AND nullif(trim(STORE_ID),'') IS NOT NULL
        AND try_cast(DAY AS BIGINT) IS NOT NULL AND try_cast(DAY AS BIGINT)<=${validation_end}
      GROUP BY PRODUCT_ID,STORE_ID,try_cast(DAY AS BIGINT)""")
    con.execute("""CREATE TABLE scored AS
      WITH features AS (
        SELECT p.*,d.day_rank,
          count(*) OVER w prior_purchase_days,
          lag(p.observed_purchase_day_quantity) OVER w last_quantity,
          avg(p.observed_purchase_day_quantity) OVER w mean_7,
          median(p.observed_purchase_day_quantity) OVER w median_7
        FROM day_panel p JOIN ranked_days d USING(day_index)
        WINDOW w AS(PARTITION BY PRODUCT_ID,STORE_ID ORDER BY d.day_rank ROWS BETWEEN 7 PRECEDING AND 1 PRECEDING)
      ), folds AS (
        SELECT 1 fold_id,? cutoff_rank,? horizon
        UNION ALL SELECT 2,?,?
      )
      SELECT f.fold_id,x.PRODUCT_ID,x.STORE_ID,x.day_index,x.day_rank,
        x.observed_purchase_day_quantity actual,x.last_quantity,x.mean_7,x.median_7,x.prior_purchase_days
      FROM features x CROSS JOIN folds f
      WHERE x.day_rank>f.cutoff_rank AND x.day_rank<=f.cutoff_rank+f.horizon
        AND x.prior_purchase_days>=7""",[c1,h,c2,h])
    metrics=con.execute("""SELECT fold_id,model,count(*) scored_purchase_days,
      avg(abs(actual-prediction)) mae,sqrt(avg(power(actual-prediction,2))) rmse,
      sum(abs(actual-prediction))/nullif(sum(actual),0) wape,
      avg(prediction-actual) mean_error,sum(actual) actual_quantity_total,
      sum(prediction) predicted_quantity_total
      FROM(
        SELECT fold_id,actual,'last_observed_purchase_day' model,last_quantity prediction FROM scored
        UNION ALL SELECT fold_id,actual,'trailing_mean_7_observed_purchase_days',mean_7 FROM scored
        UNION ALL SELECT fold_id,actual,'trailing_median_7_observed_purchase_days',median_7 FROM scored
      ) GROUP BY fold_id,model ORDER BY fold_id,model""").fetchdf()
    metrics.to_csv(out/"baseline_validation_metrics.csv",index=False)
    support_path=out/"product_store_price_support.csv"
    con.execute(f"""COPY(
      SELECT PRODUCT_ID,STORE_ID,count(*) observed_purchase_days,
        sum(source_transaction_rows) source_transaction_rows,
        sum(observed_purchase_day_quantity) observed_quantity_units_within_product,
        count(DISTINCT round(regular_price_candidate,4)) FILTER(WHERE regular_price_candidate>0) distinct_regular_candidate_prices,
        count(DISTINCT round(discounted_price_candidate,4)) FILTER(WHERE discounted_price_candidate>0) distinct_discounted_candidate_prices,
        min(regular_price_candidate) FILTER(WHERE regular_price_candidate>0) regular_candidate_min,
        max(regular_price_candidate) FILTER(WHERE regular_price_candidate>0) regular_candidate_max,
        min(discounted_price_candidate) FILTER(WHERE discounted_price_candidate>0) discounted_candidate_min,
        max(discounted_price_candidate) FILTER(WHERE discounted_price_candidate>0) discounted_candidate_max,
        CASE WHEN count(*)>=30 THEN '30plus_observed_purchase_days' WHEN count(*)>=10 THEN '10_to_29_observed_purchase_days' ELSE 'under_10_observed_purchase_days' END support_band
      FROM day_panel GROUP BY PRODUCT_ID,STORE_ID ORDER BY PRODUCT_ID,STORE_ID
    ) TO {q(support_path)} (HEADER,DELIMITER ',')""")
    support=con.execute(f"""SELECT count(*) product_store_pairs,
      count(*) FILTER(WHERE observed_purchase_days>=10) pairs_10plus_days,
      count(*) FILTER(WHERE observed_purchase_days>=30) pairs_30plus_days,
      median(observed_purchase_days) median_observed_purchase_days,
      quantile_cont(observed_purchase_days,.9) p90_observed_purchase_days,
      count(*) FILTER(WHERE distinct_regular_candidate_prices>1) pairs_with_regular_candidate_variation,
      count(*) FILTER(WHERE distinct_discounted_candidate_prices>1) pairs_with_discounted_candidate_variation
      FROM read_csv_auto({q(support_path)})""").fetchdf().iloc[0].to_dict()
    support={k:(int(v) if k.startswith("pairs") or k=="product_store_pairs" else float(v)) for k,v in support.items()}
    panel=con.execute("""SELECT count(*) product_store_purchase_day_rows,
      count(DISTINCT PRODUCT_ID) products,count(DISTINCT STORE_ID) stores,
      count(DISTINCT day_index) day_indices,count(DISTINCT PRODUCT_ID||'|'||STORE_ID) product_store_pairs,
      sum(source_transaction_rows) source_transaction_rows,
      sum(observed_purchase_day_quantity) observed_quantity_units_within_product
      FROM day_panel""").fetchdf().iloc[0].to_dict()
    panel={k:int(v) for k,v in panel.items()}
    metric_records=[]
    for r in metrics.to_dict(orient="records"):
        metric_records.append({k:(int(v) if k in ("fold_id","scored_purchase_days","actual_quantity_total","predicted_quantity_total") else (float(v) if math.isfinite(float(v)) else None)) for k,v in r.items()})
    result={
      "phase":"5C","version":"1.0.0",
      "input":{"file":source.name,"sha256":hashlib.sha256(source.read_bytes()).hexdigest()},
      "population":{"eligibility":"positive quantity and Phase 2E classified-merchandise eligibility",
        "grain":"PRODUCT_ID x STORE_ID x observed sequential DAY",
        "absence_semantics":"No rows are created for days without an observed purchase; missing days are not zero-demand labels.",
        "quantity_semantics":"Quantity is compared within PRODUCT_ID only."},
      "chronology":{"distinct_day_indices":n,"development_cutoff_day_index":int(cutoffs[0]),
        "rolling_origin_cutoff_ranks":[c1,c2],"validation_horizon_day_ranks":h,
        "validation_end_day_index":int(cutoffs[2]),"final_holdout_start_rank_exclusive":int(math.floor(n*.85)),
        "final_holdout_rows_materialized":False,"final_holdout_rows_scored":False,
        "day_index_note":"DAY is a sequential index, not a calendar date."},
      "observed_purchase_day_panel":panel,
      "baseline_models":{"models":["last_observed_purchase_day","trailing_mean_7_observed_purchase_days","trailing_median_7_observed_purchase_days"],
        "target":"Quantity conditional on an observed purchase-day, not unconditional calendar-day demand.",
        "rolling_origin_validation_metrics":metric_records},
      "price_support":support,
      "price_semantics":{"formula_selected":False,"candidate_prices_kept_separate":True,"price_response_model_fitted":False,
        "interpretation":"Variation is descriptive; price endogeneity, selection and formula semantics remain unresolved."},
      "modeling_gates":{"price_elasticity_estimation_approved":False,"zero_demand_forecasting_approved":False,"promotion_join_approved":False},
      "outputs":["phase5c_observed_demand_summary.json","baseline_validation_metrics.csv","product_store_price_support.csv"],
      "models_fitted":["observed_purchase_day_baselines"],"contribution_profit_estimated":False}
    (out/"phase5c_observed_demand_summary.json").write_text(json.dumps(result,indent=2,allow_nan=False),encoding="utf-8")
    con.close()
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",default="data/phase2e/transaction_analytics_contract.parquet")
    p.add_argument("--output-dir",default="reports/phase5c")
    p.add_argument("--memory-limit",default="4GB")
    p.add_argument("--threads",type=int,default=2)
    a=p.parse_args()
    print(json.dumps(run(Path(a.input),Path(a.output_dir),a.memory_limit,a.threads),indent=2,allow_nan=False))

if __name__=="__main__":
    main()
