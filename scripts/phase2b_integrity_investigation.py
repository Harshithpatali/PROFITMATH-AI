#!/usr/bin/env python3
"""Phase 2B: exact global integrity checks and transaction/financial diagnostics.

Read-only: source CSVs are never modified. All thresholds are explicit diagnostics,
not automatic cleaning rules.
"""
from __future__ import annotations
import argparse, json
from pathlib import Path
import duckdb
import pandas as pd

def q(path: Path) -> str:
    return "'" + str(path.resolve()).replace("'", "''") + "'"

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--data-dir",default="data/raw")
    ap.add_argument("--output-dir",default="reports/phase2b")
    ap.add_argument("--memory-limit",default="4GB")
    ap.add_argument("--threads",type=int,default=2)
    ap.add_argument("--extreme-quantity-threshold",type=float,default=10.0,
                    help="Flag quantity >= this value; Phase 2 sample p99 was 10. This is a review threshold, not an exclusion rule.")
    a=ap.parse_args()
    root,out=Path(a.data_dir),Path(a.output_dir); out.mkdir(parents=True,exist_ok=True)
    required=["transaction_data.csv","product.csv","coupon.csv","causal_data.csv"]
    missing=[n for n in required if not (root/n).is_file()]
    if missing: raise SystemExit("Missing required files: "+", ".join(missing))
    tx=q(root/"transaction_data.csv"); causal=q(root/"causal_data.csv")
    con=duckdb.connect()
    (out/"duckdb_tmp").mkdir(parents=True,exist_ok=True)
    con.execute(f"SET memory_limit='{a.memory_limit}'")
    con.execute(f"SET threads={int(a.threads)}")
    con.execute("SET preserve_insertion_order=false")
    con.execute(f"SET temp_directory={q(out/'duckdb_tmp')}")
    summary={"phase":"2B","scope":"Read-only transaction anomaly, coupon mapping, global grain and financial-field investigation",
             "source_files_unchanged":True,"decisions":"Diagnostics only; no rows deleted, corrected, deduplicated or declared invalid",
             "thresholds":{"extreme_quantity_review_threshold":a.extreme_quantity_threshold,
                           "basis":"Phase 2 deterministic sample p99 quantity was 10; review threshold only"},
             "transaction":{},"coupon":{},"causal_panel":{},"financial_reconciliation":{},"limitations":[]}

    # Transaction anomalies with contextual columns. A row may carry multiple flags.
    con.execute(f"""
      CREATE VIEW tx AS SELECT * FROM read_csv({tx}, header=true, all_varchar=true)
    """)
    anomaly_sql=f"""
      SELECT *,
        CASE WHEN try_cast(QUANTITY AS DOUBLE)=0 THEN 1 ELSE 0 END AS flag_zero_quantity,
        CASE WHEN try_cast(QUANTITY AS DOUBLE)>={a.extreme_quantity_threshold} THEN 1 ELSE 0 END AS flag_extreme_quantity,
        CASE WHEN try_cast(SALES_VALUE AS DOUBLE)=0 THEN 1 ELSE 0 END AS flag_zero_sales,
        CASE WHEN try_cast(QUANTITY AS DOUBLE)<0 THEN 1 ELSE 0 END AS flag_negative_quantity,
        CASE WHEN try_cast(SALES_VALUE AS DOUBLE)<0 THEN 1 ELSE 0 END AS flag_negative_sales
      FROM tx
      WHERE try_cast(QUANTITY AS DOUBLE)=0
         OR try_cast(QUANTITY AS DOUBLE)>={a.extreme_quantity_threshold}
         OR try_cast(SALES_VALUE AS DOUBLE)=0
         OR try_cast(QUANTITY AS DOUBLE)<0
         OR try_cast(SALES_VALUE AS DOUBLE)<0
    """
    anomaly_path=out/"transaction_anomaly_records.csv"
    con.execute(f"COPY ({anomaly_sql}) TO {q(anomaly_path)} (HEADER, DELIMITER ',')")
    flags=con.execute(f"""
      SELECT
        count(*) FILTER (WHERE try_cast(QUANTITY AS DOUBLE)=0) zero_quantity_rows,
        count(*) FILTER (WHERE try_cast(QUANTITY AS DOUBLE)>={a.extreme_quantity_threshold}) extreme_quantity_rows,
        count(*) FILTER (WHERE try_cast(SALES_VALUE AS DOUBLE)=0) zero_sales_rows,
        count(*) FILTER (WHERE try_cast(QUANTITY AS DOUBLE)<0) negative_quantity_rows,
        count(*) FILTER (WHERE try_cast(SALES_VALUE AS DOUBLE)<0) negative_sales_rows,
        count(*) total_rows
      FROM tx
    """).fetchdf().iloc[0].to_dict()
    summary["transaction"]={"row_flags":{k:int(v) for k,v in flags.items()},\n      "anomaly_extract_rows":int(con.execute(f"SELECT count(*) FROM ({anomaly_sql})").fetchone()[0]),
      "extract":"transaction_anomaly_records.csv",
      "columns_in_extract":["household_key","BASKET_ID","DAY","PRODUCT_ID","QUANTITY","SALES_VALUE","STORE_ID","RETAIL_DISC","TRANS_TIME","WEEK_NO","COUPON_DISC","COUPON_MATCH_DISC","flag_zero_quantity","flag_extreme_quantity","flag_zero_sales","flag_negative_quantity","flag_negative_sales"],
      "grain_checks":"Global candidate-grain duplicate summaries are reported separately; no key is assumed to be definitive."}
    # Exact global duplicate transaction candidate grain and basket-ID diagnostics.
    tx_dups=out/"transaction_candidate_grain_duplicates.csv"
    con.execute(f"""COPY (
      SELECT household_key,BASKET_ID,DAY,PRODUCT_ID,STORE_ID,count(*) row_count
      FROM tx GROUP BY ALL HAVING count(*)>1 ORDER BY row_count DESC
    ) TO {q(tx_dups)} (HEADER, DELIMITER ',')""")
    basket=con.execute("""SELECT count(*) total_rows,count(DISTINCT BASKET_ID) distinct_basket_ids,
      count(DISTINCT household_key || '|' || BASKET_ID) distinct_household_basket_pairs,
      count(*)-count(DISTINCT BASKET_ID) excess_rows_vs_global_basket_id,
      count(*)-count(DISTINCT household_key || '|' || BASKET_ID) excess_rows_vs_household_basket
      FROM tx""").fetchdf().iloc[0].to_dict()
    dup_count=int(con.execute(f"SELECT count(*) FROM read_csv({q(tx_dups)},header=true,all_varchar=true)").fetchone()[0]) if tx_dups.stat().st_size>1 else 0
    summary["transaction"]["candidate_grain"]={"candidate":["household_key","BASKET_ID","DAY","PRODUCT_ID","STORE_ID"],
      "duplicate_key_groups":dup_count,"basket_id_diagnostics":{k:int(v) for k,v in basket.items()},
      "duplicate_groups_file":"transaction_candidate_grain_duplicates.csv"}

    # Coupon dimension: all columns constitute the observed mapping tuple.
    coupon_df=pd.read_csv(root/"coupon.csv",dtype=str,keep_default_na=False)
    tuple_cols=["COUPON_UPC","PRODUCT_ID","CAMPAIGN"]
    dup=coupon_df.groupby(tuple_cols,dropna=False).size().reset_index(name="row_count")
    dup=dup[dup.row_count>1].sort_values(["row_count"]+tuple_cols,ascending=[False,True,True,True])
    dup.to_csv(out/"coupon_duplicate_mapping_groups.csv",index=False)
    upc_product=coupon_df.groupby(["COUPON_UPC","PRODUCT_ID"],dropna=False).CAMPAIGN.nunique().reset_index(name="distinct_campaigns")
    multi=upc_product[upc_product.distinct_campaigns>1]
    multi.to_csv(out/"coupon_upc_product_multi_campaign.csv",index=False)
    summary["coupon"]={"rows":int(len(coupon_df)),"columns":list(coupon_df.columns),
      "observed_tuple":["COUPON_UPC","PRODUCT_ID","CAMPAIGN"],
      "duplicate_tuple_groups":int(len(dup)),"rows_in_duplicate_groups":int(dup.row_count.sum()) if len(dup) else 0,
      "excess_duplicate_rows":int((dup.row_count-1).sum()) if len(dup) else 0,
      "upc_product_pairs_linked_to_multiple_campaigns":int(len(multi)),
      "outputs":["coupon_duplicate_mapping_groups.csv","coupon_upc_product_multi_campaign.csv"],
      "interpretation":"The source exposes only COUPON_UPC, PRODUCT_ID and CAMPAIGN; this tuple is the observed mapping grain, not proof of business-key semantics."}

    # Exact global causal panel grain. DuckDB performs grouping over the complete CSV.
    con.execute(f"CREATE VIEW cp AS SELECT * FROM read_csv({causal}, header=true, all_varchar=true)")
    panel_dups=out/"causal_panel_duplicate_product_store_week.csv"
    con.execute(f"""COPY (
      SELECT PRODUCT_ID,STORE_ID,WEEK_NO,count(*) row_count
      FROM cp GROUP BY ALL HAVING count(*)>1 ORDER BY row_count DESC,PRODUCT_ID,STORE_ID,WEEK_NO
    ) TO {q(panel_dups)} (HEADER, DELIMITER ',')""")
    panel_stats=con.execute("""SELECT count(*) total_rows,
      count(DISTINCT PRODUCT_ID || '|' || STORE_ID || '|' || WEEK_NO) distinct_product_store_week_keys,
      count(*)-count(DISTINCT PRODUCT_ID || '|' || STORE_ID || '|' || WEEK_NO) excess_rows,
      count(*) FILTER (WHERE PRODUCT_ID IS NULL OR STORE_ID IS NULL OR WEEK_NO IS NULL) null_key_rows
      FROM cp""").fetchdf().iloc[0].to_dict()
    summary["causal_panel"]={"candidate_grain":["PRODUCT_ID","STORE_ID","WEEK_NO"],
      "global_statistics":{k:int(v) for k,v in panel_stats.items()},
      "duplicate_key_groups":int(con.execute(f"SELECT count(*) FROM read_csv({q(panel_dups)},header=true,all_varchar=true)").fetchone()[0]) if panel_dups.stat().st_size>1 else 0,
      "duplicate_groups_file":"causal_panel_duplicate_product_store_week.csv",
      "warning":"Global exact key counts do not establish whether duplicate rows are erroneous; inspect duplicate records and source semantics."}

    # Financial field reconciliation: preserve signed source fields and do not presume additive semantics.
    fin=con.execute("""
      SELECT count(*) row_count,
        sum(try_cast(SALES_VALUE AS DOUBLE)) sales_value_sum,
        sum(try_cast(RETAIL_DISC AS DOUBLE)) retail_disc_sum,
        sum(try_cast(COUPON_DISC AS DOUBLE)) coupon_disc_sum,
        sum(try_cast(COUPON_MATCH_DISC AS DOUBLE)) coupon_match_disc_sum,
        sum(try_cast(RETAIL_DISC AS DOUBLE)+try_cast(COUPON_DISC AS DOUBLE)+try_cast(COUPON_MATCH_DISC AS DOUBLE)) all_discount_fields_sum,
        sum(try_cast(SALES_VALUE AS DOUBLE)+try_cast(RETAIL_DISC AS DOUBLE)) sales_plus_retail_discount_sum,
        sum(try_cast(SALES_VALUE AS DOUBLE)+try_cast(RETAIL_DISC AS DOUBLE)+try_cast(COUPON_DISC AS DOUBLE)+try_cast(COUPON_MATCH_DISC AS DOUBLE)) sales_plus_all_discount_fields_sum,
        count(*) FILTER (WHERE try_cast(RETAIL_DISC AS DOUBLE)>0) positive_retail_discount_rows,
        count(*) FILTER (WHERE try_cast(RETAIL_DISC AS DOUBLE)<0) negative_retail_discount_rows,
        count(*) FILTER (WHERE try_cast(COUPON_DISC AS DOUBLE)<0) negative_coupon_discount_rows,
        count(*) FILTER (WHERE try_cast(COUPON_MATCH_DISC AS DOUBLE)<0) negative_coupon_match_discount_rows
      FROM tx
    """).fetchdf().iloc[0].to_dict()
    pd.DataFrame([fin]).to_csv(out/"financial_field_reconciliation.csv",index=False)
    combo=con.execute("""
      SELECT
        CASE WHEN try_cast(RETAIL_DISC AS DOUBLE)=0 THEN 'zero' WHEN try_cast(RETAIL_DISC AS DOUBLE)<0 THEN 'negative' ELSE 'positive' END retail_disc_sign,
        CASE WHEN try_cast(COUPON_DISC AS DOUBLE)=0 THEN 'zero' ELSE 'negative' END coupon_disc_sign,
        CASE WHEN try_cast(COUPON_MATCH_DISC AS DOUBLE)=0 THEN 'zero' ELSE 'negative' END coupon_match_disc_sign,
        count(*) AS row_count, sum(try_cast(SALES_VALUE AS DOUBLE)) sales_value_sum
      FROM tx GROUP BY ALL ORDER BY row_count DESC
    """).fetchdf()
    combo.to_csv(out/"financial_discount_sign_combinations.csv",index=False)
    summary["financial_reconciliation"]={"aggregate_metrics":{k:(int(v) if k in ["row_count","positive_retail_discount_rows","negative_retail_discount_rows","negative_coupon_discount_rows","negative_coupon_match_discount_rows"] else (float(v) if pd.notna(v) else None)) for k,v in fin.items()},
      "outputs":["financial_field_reconciliation.csv","financial_discount_sign_combinations.csv"],
      "interpretation":"Signed fields and arithmetic candidate totals are descriptive only. This audit does not assert whether SALES_VALUE is pre- or post-discount, whether discount fields should be added, or whether the resulting measure is net revenue or contribution profit."}

    summary["limitations"]=[
      "No source rows are changed; anomaly flags are review queues, not cleaning instructions.",
      "Extreme quantity threshold is a transparent review cutoff based on the Phase 2 sample p99, not a statistical outlier verdict or exclusion rule.",
      "Coupon natural-key interpretation remains provisional because the available table contains only the three observed mapping columns.",
      "Candidate transaction grain is tested globally but requires source-semantic confirmation before enforcing uniqueness.",
      "Global panel duplicate counts establish repeated candidate keys, not the reason for repetition.",
      "Financial sums are arithmetic diagnostics; accounting definitions require authoritative dataset documentation.",
      "The dataset does not contain a complete cost ledger and cannot directly establish contribution profit."
    ]
    (out/"phase2b_integrity_summary.json").write_text(json.dumps(summary,indent=2,default=str),encoding="utf-8")
    (out/"data_quality_decision_log.csv")
    decisions=[
      ["transaction_zero_quantity","Investigate","Extract with basket/product/discount context; do not remove automatically"],
      ["transaction_extreme_quantity","Investigate","Review quantity >= configured threshold and contextual basket/product records"],
      ["transaction_zero_sales","Investigate","Check promotion/free-item/adjustment context before revenue inclusion rules"],
      ["coupon_duplicate_mapping","Investigate","Observed tuple is COUPON_UPC + PRODUCT_ID + CAMPAIGN; no deduplication decision"],
      ["transaction_candidate_grain","Pending semantic validation","Global duplicate candidate-key report generated"],
      ["causal_panel_candidate_grain","Pending semantic validation","Global PRODUCT_ID + STORE_ID + WEEK_NO duplicate report generated"],
      ["financial_measure_definition","Unresolved","No net-sales or contribution-profit formula approved"]
    ]
    pd.DataFrame(decisions,columns=["issue","status","decision_or_next_check"]).to_csv(out/"data_quality_decision_log.csv",index=False)
    print(json.dumps({"output_dir":str(out),"transaction_anomaly_rows":summary["transaction"]["anomaly_extract_rows"],"causal_duplicate_groups":summary["causal_panel"]["duplicate_key_groups"],"outputs":len(list(out.glob("*")))},indent=2))
    con.close()

if __name__=="__main__": main()
