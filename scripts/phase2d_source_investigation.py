#!/usr/bin/env python3
"""Phase 2D: source-level investigation of causal conflicts and transaction units.

Read-only. No source row is removed, corrected, or reclassified.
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
    ap.add_argument("--phase2c-dir",default="reports/phase2c")
    ap.add_argument("--output-dir",default="reports/phase2d")
    ap.add_argument("--memory-limit",default="4GB")
    ap.add_argument("--threads",type=int,default=2)
    a=ap.parse_args()
    data, prior, out=Path(a.data_dir),Path(a.phase2c_dir),Path(a.output_dir)
    out.mkdir(parents=True,exist_ok=True)
    for f in ["causal_data.csv","transaction_data.csv","product.csv"]:
        if not (data/f).is_file(): raise SystemExit(f"Missing source: {f}")
    for f in ["causal_duplicate_records.csv","causal_duplicate_key_classification.csv",
              "transaction_anomalies_with_context.csv","transaction_anomaly_product_context_top500.csv"]:
        if not (prior/f).is_file(): raise SystemExit(f"Missing Phase 2C report: {f}")
    con=duckdb.connect()
    tmp=out/"duckdb_tmp"; tmp.mkdir(exist_ok=True)
    con.execute(f"SET memory_limit='{a.memory_limit}'")
    con.execute(f"SET threads={a.threads}")
    con.execute("SET preserve_insertion_order=false")
    con.execute(f"SET temp_directory={q(tmp)}")
    con.execute(f"CREATE VIEW causal AS SELECT * FROM read_csv({q(data/'causal_data.csv')},header=true,all_varchar=true)")
    con.execute(f"CREATE VIEW tx AS SELECT * FROM read_csv({q(data/'transaction_data.csv')},header=true,all_varchar=true)")
    con.execute(f"CREATE VIEW prod AS SELECT * FROM read_csv({q(data/'product.csv')},header=true,all_varchar=true)")
    con.execute(f"CREATE VIEW dup AS SELECT * FROM read_csv({q(prior/'causal_duplicate_records.csv')},header=true,all_varchar=true)")
    con.execute(f"CREATE VIEW anomaly AS SELECT * FROM read_csv({q(prior/'transaction_anomalies_with_context.csv')},header=true,all_varchar=true)")
    con.execute(f"CREATE VIEW classification AS SELECT * FROM read_csv({q(prior/'causal_duplicate_key_classification.csv')},header=true,all_varchar=true)")

    # Causal panel: establish how conflicts are distributed and whether each
    # duplicated key is visible in the transaction fact table for that week.
    con.execute("""CREATE VIEW dup_key AS SELECT PRODUCT_ID,STORE_ID,WEEK_NO,
      count(*) n_rows,count(DISTINCT display) display_n,count(DISTINCT mailer) mailer_n,
      string_agg(DISTINCT display,';' ORDER BY display) display_codes,
      string_agg(DISTINCT mailer,';' ORDER BY mailer) mailer_codes
      FROM dup GROUP BY ALL""")
    con.execute("""CREATE VIEW tx_product_store_week AS
      SELECT PRODUCT_ID,STORE_ID,WEEK_NO,count(*) tx_rows,
      sum(try_cast(QUANTITY AS DOUBLE)) tx_quantity,
      sum(try_cast(SALES_VALUE AS DOUBLE)) tx_sales
      FROM tx GROUP BY ALL""")
    key_join=con.execute("""SELECT d.*,p.DEPARTMENT,p.COMMODITY_DESC,p.SUB_COMMODITY_DESC,
      t.tx_rows,t.tx_quantity,t.tx_sales,
      CASE WHEN t.PRODUCT_ID IS NULL THEN false ELSE true END AS has_transaction
      FROM dup_key d LEFT JOIN prod p USING(PRODUCT_ID)
      LEFT JOIN tx_product_store_week t USING(PRODUCT_ID,STORE_ID,WEEK_NO)""").fetchdf()
    key_join.to_csv(out/"causal_conflict_key_context.csv",index=False)
    by_display=con.execute("""SELECT display, count(*) AS source_rows,
      count(DISTINCT PRODUCT_ID||'|'||STORE_ID||'|'||WEEK_NO) AS distinct_keys
      FROM dup GROUP BY display ORDER BY source_rows DESC""").fetchdf()
    by_display.to_csv(out/"causal_conflict_display_code_distribution.csv",index=False)
    by_dept=con.execute("""SELECT coalesce(p.DEPARTMENT,'<NULL>') department,
      coalesce(p.COMMODITY_DESC,'<NULL>') commodity_desc,
      count(*) conflict_keys,count(DISTINCT d.PRODUCT_ID) products,
      count(DISTINCT d.STORE_ID) stores,count(DISTINCT d.WEEK_NO) AS week_count,
      count(*) FILTER(WHERE t.PRODUCT_ID IS NOT NULL) keys_with_transactions
      FROM dup_key d LEFT JOIN prod p USING(PRODUCT_ID)
      LEFT JOIN tx_product_store_week t USING(PRODUCT_ID,STORE_ID,WEEK_NO)
      GROUP BY ALL ORDER BY conflict_keys DESC LIMIT 500""").fetchdf()
    by_dept.to_csv(out/"causal_conflict_product_distribution.csv",index=False)
    causal_summary=con.execute("""SELECT
      count(*) duplicate_keys,
      sum(n_rows) duplicate_source_rows,
      sum(n_rows-1) excess_rows,
      count(*) FILTER(WHERE display_n>1 AND mailer_n=1) display_only_conflicts,
      count(*) FILTER(WHERE display_n=1 AND mailer_n>1) mailer_only_conflicts,
      count(*) FILTER(WHERE display_n>1 AND mailer_n>1) both_dimension_conflicts,
      count(*) FILTER(WHERE display_n=1 AND mailer_n=1) no_conflict_keys,
      count(*) FILTER(WHERE tx_rows IS NOT NULL) keys_with_transaction_activity,
      count(*) FILTER(WHERE tx_rows IS NULL) keys_without_transaction_activity
      FROM (SELECT d.*,t.tx_rows FROM dup_key d LEFT JOIN tx_product_store_week t USING(PRODUCT_ID,STORE_ID,WEEK_NO))""").fetchdf().iloc[0].to_dict()
    causal_summary={k:int(v) for k,v in causal_summary.items()}

    # Transaction quantities: separate product taxonomy before interpreting
    # extreme values. Percentiles are descriptive, not automatic unit conversions.
    tx_profile=con.execute("""SELECT
      coalesce(p.DEPARTMENT,'<NULL>') department,
      coalesce(p.COMMODITY_DESC,'<NULL>') commodity_desc,
      coalesce(p.SUB_COMMODITY_DESC,'<NULL>') sub_commodity_desc,
      count(*) rows,
      count(*) FILTER(WHERE try_cast(t.QUANTITY AS DOUBLE)=0) zero_quantity_rows,
      count(*) FILTER(WHERE try_cast(t.SALES_VALUE AS DOUBLE)=0) zero_sales_rows,
      count(*) FILTER(WHERE try_cast(t.QUANTITY AS DOUBLE)>=10) quantity_ge_10_rows,
      approx_quantile(try_cast(t.QUANTITY AS DOUBLE),0.5) quantity_p50,
      approx_quantile(try_cast(t.QUANTITY AS DOUBLE),0.95) quantity_p95,
      approx_quantile(try_cast(t.QUANTITY AS DOUBLE),0.99) quantity_p99,
      max(try_cast(t.QUANTITY AS DOUBLE)) quantity_max,
      approx_quantile(try_cast(t.SALES_VALUE AS DOUBLE),0.5) sales_value_p50,
      approx_quantile(try_cast(t.SALES_VALUE AS DOUBLE),0.95) sales_value_p95,
      sum(try_cast(t.SALES_VALUE AS DOUBLE)) sales_value_sum
      FROM tx t LEFT JOIN prod p USING(PRODUCT_ID)
      GROUP BY ALL ORDER BY rows DESC""").fetchdf()
    tx_profile.to_csv(out/"transaction_quantity_profile_by_taxonomy.csv",index=False)
    gas=con.execute("""SELECT t.PRODUCT_ID,p.DEPARTMENT,p.COMMODITY_DESC,p.SUB_COMMODITY_DESC,
      count(*) rows,sum(try_cast(t.QUANTITY AS DOUBLE)) quantity_sum,
      avg(try_cast(t.QUANTITY AS DOUBLE)) quantity_mean,
      approx_quantile(try_cast(t.QUANTITY AS DOUBLE),0.5) quantity_p50,
      approx_quantile(try_cast(t.QUANTITY AS DOUBLE),0.95) quantity_p95,
      max(try_cast(t.QUANTITY AS DOUBLE)) quantity_max,
      sum(try_cast(t.SALES_VALUE AS DOUBLE)) sales_value_sum,
      approx_quantile(try_cast(t.SALES_VALUE AS DOUBLE),0.5) sales_value_p50,
      approx_quantile(try_cast(t.SALES_VALUE AS DOUBLE)/
        nullif(try_cast(t.QUANTITY AS DOUBLE),0),0.5) median_sales_per_quantity
      FROM tx t LEFT JOIN prod p USING(PRODUCT_ID)
      WHERE upper(coalesce(p.COMMODITY_DESC,'')) LIKE '%GASOLINE%'
         OR upper(coalesce(p.SUB_COMMODITY_DESC,'')) LIKE '%GASOLINE%'
         OR upper(coalesce(p.DEPARTMENT,'')) LIKE '%GAS%'
      GROUP BY ALL ORDER BY quantity_sum DESC""").fetchdf()
    gas.to_csv(out/"transaction_gasoline_product_diagnostics.csv",index=False)
    top_anomaly=con.execute("""SELECT PRODUCT_ID,DEPARTMENT,COMMODITY_DESC,SUB_COMMODITY_DESC,
      count(*) flagged_rows,
      count(*) FILTER(WHERE try_cast(QUANTITY AS DOUBLE)>=10) qty_ge_10,
      count(*) FILTER(WHERE try_cast(QUANTITY AS DOUBLE)=0) qty_zero,
      count(*) FILTER(WHERE try_cast(SALES_VALUE AS DOUBLE)=0) sales_zero,
      approx_quantile(try_cast(QUANTITY AS DOUBLE),0.5) flagged_qty_p50,
      approx_quantile(try_cast(QUANTITY AS DOUBLE),0.95) flagged_qty_p95,
      max(try_cast(QUANTITY AS DOUBLE)) flagged_qty_max,
      sum(try_cast(SALES_VALUE AS DOUBLE)) flagged_sales_sum
      FROM anomaly GROUP BY ALL ORDER BY flagged_rows DESC LIMIT 500""").fetchdf()
    top_anomaly.to_csv(out/"transaction_anomaly_product_diagnostics.csv",index=False)

    # Compare repeated records with documented reference shape and explicitly
    # preserve uncertainty: reference sources describe a single placement state.
    decisions=[
      ["causal_duplicate_grain","Unresolved source inconsistency","The user guide and completejourney reference describe product/store/week placement records. This extract has conflicting display states for repeated candidate keys. No valid canonical state or deduplication rule is established."],
      ["causal_display_conflicts","Investigated distribution","Use key-context, display-code, and product-distribution reports to localize conflicts. Treat display as nominal categorical state; never take numeric max/min."],
      ["causal_transaction_overlap","Diagnostic only","Transaction activity overlap can establish whether a conflicting key has sales records, not which placement assignment is correct."],
      ["gasoline_quantity","Separate measurement regime candidate","Gasoline taxonomy has extremely large quantity values relative to ordinary grocery items. Do not convert units or include in unit-demand/price models until source units are verified."],
      ["zero_quantity_or_sales","Retain and isolate by use case","Keep source rows. Exclude zero quantity only from division-based price formulas; zero-sales rows remain receipt-level observations pending semantic review."],
      ["ordinary_merchandise","Conditional analytical eligibility","Define a versioned eligibility view by taxonomy and nonzero quantity after inspecting product-level distributions. Do not globally delete quantity >= 10."],
      ["financial_interpretation","Unchanged","SALES_VALUE remains retailer receipts, not customer paid price or contribution profit. Costs remain unavailable."],
    ]
    pd.DataFrame(decisions,columns=["issue","status","decision"]).to_csv(out/"phase2d_decision_log.csv",index=False)
    summary={
      "phase":"2D","scope":"Source-level investigation of conflicting causal-panel keys and transaction quantity semantics",
      "source_files_unchanged":True,"causal_panel":causal_summary,
      "transaction_profile":{"taxonomy_groups":int(len(tx_profile)),"gasoline_taxonomy_products":int(len(gas)),
        "top_anomaly_products_reported":int(len(top_anomaly))},
      "outputs":["causal_conflict_key_context.csv","causal_conflict_display_code_distribution.csv",
        "causal_conflict_product_distribution.csv","transaction_quantity_profile_by_taxonomy.csv",
        "transaction_gasoline_product_diagnostics.csv","transaction_anomaly_product_diagnostics.csv",
        "phase2d_decision_log.csv"],
      "limitations":[
        "Public documentation describes one promotional placement record per product/store/week; the observed source file contains conflicting display states for repeated keys.",
        "No external authoritative source located establishes how to resolve conflicting records in this extract.",
        "Transaction quantity units for gasoline-like and miscellaneous sales products are not established by the available source schema.",
        "Quantity percentiles and sales-per-quantity ratios are descriptive; they do not prove a unit conversion.",
        "No records are deleted, corrected, or automatically excluded."
      ]}
    (out/"phase2d_investigation_summary.json").write_text(json.dumps(summary,indent=2,default=str))
    print(json.dumps(summary,indent=2))
    con.close()

if __name__=="__main__": main()
