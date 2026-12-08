#!/usr/bin/env python3
"""Phase 2E: versioned analytical eligibility contract.

Creates derived, flagged analytics views. Never edits source data and never
silently drops rows. Eligibility flags are explicit and purpose-specific.
"""
from __future__ import annotations
import argparse, hashlib, json, re
from pathlib import Path
import duckdb
import pandas as pd

CONTRACT_VERSION = "1.0.0"

def sqlq(path: Path) -> str:
    return "'" + str(path.resolve()).replace("'", "''") + "'"

def sha256(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(8*1024*1024),b""): h.update(chunk)
    return h.hexdigest()

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--data-dir",default="data/raw")
    ap.add_argument("--phase2d-dir",default="reports/phase2d")
    ap.add_argument("--output-dir",default="reports/phase2e")
    ap.add_argument("--memory-limit",default="4GB")
    ap.add_argument("--threads",type=int,default=2)
    a=ap.parse_args()
    data, prior, out=Path(a.data_dir),Path(a.phase2d_dir),Path(a.output_dir)
    out.mkdir(parents=True,exist_ok=True)
    required=["transaction_data.csv","product.csv","causal_data.csv"]
    missing=[n for n in required if not (data/n).is_file()]
    if missing: raise SystemExit("Missing source files: "+", ".join(missing))
    prior_required=["causal_conflict_key_context.csv","transaction_quantity_profile_by_taxonomy.csv","phase2d_investigation_summary.json"]
    missing=[n for n in prior_required if not (prior/n).is_file()]
    if missing: raise SystemExit("Missing Phase 2D reports: "+", ".join(missing))

    tx_path=data/"transaction_data.csv"; product_path=data/"product.csv"; causal_path=data/"causal_data.csv"
    for p in [tx_path,product_path,causal_path]:
        if p.stat().st_size==0: raise SystemExit("Empty source file: "+str(p))

    con=duckdb.connect()
    tmp=out/"duckdb_tmp"; tmp.mkdir(exist_ok=True)
    con.execute(f"SET memory_limit='{a.memory_limit}'")
    con.execute(f"SET threads={int(a.threads)}")
    con.execute("SET preserve_insertion_order=false")
    con.execute(f"SET temp_directory={sqlq(tmp)}")
    con.execute(f"CREATE VIEW tx AS SELECT * FROM read_csv({sqlq(tx_path)},header=true,all_varchar=true)")
    con.execute(f"CREATE VIEW products AS SELECT * FROM read_csv({sqlq(product_path)},header=true,all_varchar=true)")
    con.execute(f"CREATE VIEW causal AS SELECT * FROM read_csv({sqlq(causal_path)},header=true,all_varchar=true)")

    # Fail closed on schema drift rather than silently building wrong flags.
    tx_cols={r[0] for r in con.execute("DESCRIBE tx").fetchall()}
    product_cols={r[0] for r in con.execute("DESCRIBE products").fetchall()}
    tx_required={"household_key","BASKET_ID","DAY","PRODUCT_ID","QUANTITY","SALES_VALUE","STORE_ID","RETAIL_DISC","COUPON_MATCH_DISC"}
    prod_required={"PRODUCT_ID","DEPARTMENT","COMMODITY_DESC","SUB_COMMODITY_DESC"}
    if tx_required-tx_cols: raise SystemExit("Transaction schema missing: "+", ".join(sorted(tx_required-tx_cols)))
    if prod_required-product_cols: raise SystemExit("Product schema missing: "+", ".join(sorted(prod_required-product_cols)))

    # Conservative taxonomy rules: explicit gasoline/misc-sales labels are
    # isolated. Unknown/null taxonomy is not assumed to be ordinary merchandise.
    con.execute("""CREATE VIEW product_classified AS
      SELECT *,
        CASE
          WHEN upper(coalesce(COMMODITY_DESC,'')) LIKE '%GASOLINE%'
            OR upper(coalesce(SUB_COMMODITY_DESC,'')) LIKE '%GASOLINE%'
            OR upper(coalesce(DEPARTMENT,'')) LIKE '%GASOLINE%'
            OR upper(coalesce(DEPARTMENT,''))='GAS' THEN 'gasoline_or_fuel'
          WHEN upper(coalesce(COMMODITY_DESC,'')) LIKE '%MISCELLANEOUS%'
            OR upper(coalesce(SUB_COMMODITY_DESC,'')) LIKE '%MISCELLANEOUS%'
            OR upper(coalesce(DEPARTMENT,'')) LIKE '%MISCELLANEOUS%'
            OR upper(coalesce(COMMODITY_DESC,'')) LIKE '%MISC SALES%'
            OR upper(coalesce(SUB_COMMODITY_DESC,'')) LIKE '%MISC SALES%' THEN 'miscellaneous_sales'
          WHEN nullif(trim(coalesce(DEPARTMENT,'')),'') IS NULL
            OR nullif(trim(coalesce(COMMODITY_DESC,'')),'') IS NULL
            OR nullif(trim(coalesce(SUB_COMMODITY_DESC,'')),'') IS NULL THEN 'unknown_taxonomy'
          ELSE 'classified_merchandise'
        END AS product_analytical_class
      FROM products""")
    con.execute("""CREATE VIEW tx_contract AS
      SELECT
        t.*,
        p.DEPARTMENT, p.BRAND, p.COMMODITY_DESC, p.SUB_COMMODITY_DESC,
        coalesce(p.product_analytical_class,'unknown_product_id') AS product_analytical_class,
        try_cast(t.QUANTITY AS DOUBLE) AS quantity_numeric,
        try_cast(t.SALES_VALUE AS DOUBLE) AS sales_value_numeric,
        try_cast(t.RETAIL_DISC AS DOUBLE) AS retail_disc_numeric,
        try_cast(t.COUPON_MATCH_DISC AS DOUBLE) AS coupon_match_disc_numeric,
        CASE WHEN nullif(trim(t.household_key),'') IS NOT NULL
               AND try_cast(t.SALES_VALUE AS DOUBLE)>0
          THEN true ELSE false END AS customer_receipt_value_eligible,
        CASE WHEN try_cast(t.SALES_VALUE AS DOUBLE)>0
          THEN true ELSE false END AS positive_retail_receipt_eligible,
        CASE WHEN try_cast(t.QUANTITY AS DOUBLE)>0
               AND coalesce(p.product_analytical_class,'unknown_product_id')='classified_merchandise'
          THEN true ELSE false END AS within_product_unit_demand_eligible,
        CASE WHEN try_cast(t.QUANTITY AS DOUBLE)>0
               AND coalesce(p.product_analytical_class,'unknown_product_id')='classified_merchandise'
               AND try_cast(t.SALES_VALUE AS DOUBLE)>0
               AND try_cast(t.RETAIL_DISC AS DOUBLE) IS NOT NULL
               AND try_cast(t.COUPON_MATCH_DISC AS DOUBLE) IS NOT NULL
          THEN true ELSE false END AS documented_price_formula_inputs_available,
        CASE WHEN try_cast(t.QUANTITY AS DOUBLE) IS NULL THEN 'missing_or_non_numeric_quantity'
             WHEN try_cast(t.QUANTITY AS DOUBLE)=0 THEN 'zero_quantity'
             WHEN try_cast(t.QUANTITY AS DOUBLE)<0 THEN 'negative_quantity'
             WHEN coalesce(p.product_analytical_class,'unknown_product_id')<>'classified_merchandise'
               THEN coalesce(p.product_analytical_class,'unknown_product_id')
             ELSE 'eligible_for_within_product_unit_analysis'
        END AS unit_analysis_status,
        CASE WHEN try_cast(t.QUANTITY AS DOUBLE)>0
               AND coalesce(p.product_analytical_class,'unknown_product_id')='classified_merchandise'
               AND try_cast(t.SALES_VALUE AS DOUBLE)>0
               AND try_cast(t.RETAIL_DISC AS DOUBLE) IS NOT NULL
               AND try_cast(t.COUPON_MATCH_DISC AS DOUBLE) IS NOT NULL
          THEN (try_cast(t.SALES_VALUE AS DOUBLE) -
                (try_cast(t.RETAIL_DISC AS DOUBLE)+try_cast(t.COUPON_MATCH_DISC AS DOUBLE))) /
                nullif(try_cast(t.QUANTITY AS DOUBLE),0)
          ELSE NULL END AS loyalty_card_price_formula_candidate,
        CASE WHEN try_cast(t.QUANTITY AS DOUBLE)>0
               AND coalesce(p.product_analytical_class,'unknown_product_id')='classified_merchandise'
               AND try_cast(t.SALES_VALUE AS DOUBLE)>0
               AND try_cast(t.COUPON_MATCH_DISC AS DOUBLE) IS NOT NULL
          THEN (try_cast(t.SALES_VALUE AS DOUBLE)-try_cast(t.COUPON_MATCH_DISC AS DOUBLE)) /
                nullif(try_cast(t.QUANTITY AS DOUBLE),0)
          ELSE NULL END AS non_loyalty_card_price_formula_candidate,
        CASE WHEN try_cast(t.SALES_VALUE AS DOUBLE)=0 THEN true ELSE false END AS zero_sales_value_flag
      FROM tx t LEFT JOIN product_classified p USING(PRODUCT_ID)""")

    # Full row-level derived Parquet: all source rows retained, with explicit
    # flags and separate documented price formula candidates (not selected).
    tx_out=out/"transaction_analytics_contract.parquet"
    con.execute(f"COPY (SELECT * FROM tx_contract) TO {sqlq(tx_out)} (FORMAT PARQUET, COMPRESSION ZSTD)")
    product_out=out/"product_eligibility_contract.csv"
    con.execute(f"""COPY (
      SELECT PRODUCT_ID,DEPARTMENT,BRAND,COMMODITY_DESC,SUB_COMMODITY_DESC,product_analytical_class,
        CASE WHEN product_analytical_class='classified_merchandise'
          THEN true ELSE false END AS unit_analysis_taxonomy_eligible,
        CASE WHEN product_analytical_class IN ('gasoline_or_fuel','miscellaneous_sales','unknown_taxonomy')
          THEN 'excluded_from_unit_demand_pending_semantics'
          ELSE 'eligible_for_within_product_unit_analysis' END AS unit_analysis_policy
      FROM product_classified
      ORDER BY PRODUCT_ID
    ) TO {sqlq(product_out)} (HEADER, DELIMITER ',')""")

    # Purpose-specific household summary: retailer receipts only, explicitly
    # not CLV/profit; excludes no transaction rows from the row-level Parquet.
    household_out=out/"household_receipts_candidate.parquet"
    con.execute(f"""COPY (
      SELECT household_key,
        count(*) FILTER(WHERE customer_receipt_value_eligible) AS positive_receipt_rows,
        count(DISTINCT BASKET_ID) FILTER(WHERE customer_receipt_value_eligible) AS positive_receipt_baskets,
        sum(sales_value_numeric) FILTER(WHERE customer_receipt_value_eligible) AS observed_retailer_receipts,
        min(try_cast(DAY AS BIGINT)) FILTER(WHERE customer_receipt_value_eligible) AS first_observed_day_index,
        max(try_cast(DAY AS BIGINT)) FILTER(WHERE customer_receipt_value_eligible) AS last_observed_day_index,
        count(*) FILTER(WHERE customer_receipt_value_eligible AND product_analytical_class='gasoline_or_fuel') AS gasoline_receipt_rows,
        count(*) FILTER(WHERE customer_receipt_value_eligible AND product_analytical_class='miscellaneous_sales') AS miscellaneous_receipt_rows
      FROM tx_contract
      WHERE nullif(trim(household_key),'') IS NOT NULL
      GROUP BY household_key
    ) TO {sqlq(household_out)} (FORMAT PARQUET, COMPRESSION ZSTD)""")

    # Causal exposure is deliberately gated: conflicting product-store-week
    # states exist, and transaction DAY -> causal WEEK_NO mapping is not approved.
    con.execute(f"CREATE VIEW conflict_keys AS SELECT * FROM read_csv({sqlq(prior/'causal_conflict_key_context.csv')},header=true,all_varchar=true)")
    conflict_csv=out/"promotion_conflict_quarantine.csv"
    con.execute(f"COPY (SELECT *, true AS promotion_exposure_blocked, 'conflicting_product_store_week_exposure' AS block_reason FROM conflict_keys ORDER BY PRODUCT_ID,STORE_ID,WEEK_NO) TO {sqlq(conflict_csv)} (HEADER, DELIMITER ',')")
    causal_stats=con.execute("""SELECT count(*) total_rows,
      count(DISTINCT PRODUCT_ID||'|'||STORE_ID||'|'||WEEK_NO) distinct_candidate_keys,
      count(*)-count(DISTINCT PRODUCT_ID||'|'||STORE_ID||'|'||WEEK_NO) excess_rows
      FROM causal""").fetchone()
    tx_stats=con.execute("""SELECT count(*) total_transaction_rows,
      count(*) FILTER(WHERE customer_receipt_value_eligible) customer_receipt_rows,
      count(*) FILTER(WHERE positive_retail_receipt_eligible) positive_receipt_rows,
      count(*) FILTER(WHERE within_product_unit_demand_eligible) unit_demand_eligible_rows,
      count(*) FILTER(WHERE NOT within_product_unit_demand_eligible) unit_demand_blocked_rows,
      count(*) FILTER(WHERE documented_price_formula_inputs_available) price_formula_input_rows,
      count(*) FILTER(WHERE product_analytical_class='gasoline_or_fuel') gasoline_rows,
      count(*) FILTER(WHERE product_analytical_class='miscellaneous_sales') miscellaneous_rows,
      count(*) FILTER(WHERE product_analytical_class IN ('unknown_taxonomy','unknown_product_id')) unknown_taxonomy_rows,
      count(*) FILTER(WHERE quantity_numeric=0) zero_quantity_rows,
      count(*) FILTER(WHERE sales_value_numeric=0) zero_sales_rows
      FROM tx_contract""").fetchdf().iloc[0].to_dict()
    tx_stats={k:int(v) for k,v in tx_stats.items()}

    class_counts=con.execute("""SELECT product_analytical_class,count(*) product_count
      FROM product_classified GROUP BY 1 ORDER BY 1""").fetchdf()
    class_counts.to_csv(out/"product_class_counts.csv",index=False)
    status_counts=con.execute("""SELECT unit_analysis_status,count(*) transaction_rows
      FROM tx_contract GROUP BY 1 ORDER BY transaction_rows DESC""").fetchdf()
    status_counts.to_csv(out/"transaction_eligibility_counts.csv",index=False)

    decisions=[
      ["customer_value","candidate_only","Household summaries use positive SALES_VALUE as observed retailer receipts. This is not customer spend, CLV, margin, or profit; use only as an observed-history input."],
      ["unit_demand","restricted","Only positive-quantity rows with classified merchandise taxonomy are eligible, and comparisons must remain within PRODUCT_ID because quantity units are not harmonized across products."],
      ["gasoline_or_fuel","blocked_for_unit_demand","Retain receipts in household receipt summaries, but block quantity-based unit demand and price modelling pending verified unit semantics."],
      ["miscellaneous_sales","blocked_for_unit_demand","Retain source rows and receipt amounts; block unit-demand/price modelling pending product semantics."],
      ["unknown_taxonomy","blocked_for_unit_demand","No taxonomy-based unit eligibility is inferred where required product descriptors are missing."],
      ["zero_quantity","blocked_for_division","Retain row; per-unit formula candidates are null when quantity is zero."],
      ["zero_sales_value","retained_separately","Retain row-level record; it is not counted as positive receipt value."],
      ["price_response","not_approved","Both guide-documented formula candidates are exported separately. The workflow does not infer loyalty status or select a formula for estimation."],
      ["promotion_exposure","blocked","No causal panel exposure may be joined to transactions until conflicting states and DAY-to-WEEK mapping are resolved."],
      ["contribution_profit","scenario_only","No complete COGS/operating-cost ledger exists; observed retailer receipts are not contribution profit."],
    ]
    pd.DataFrame(decisions,columns=["analysis_domain","status","contract_rule"]).to_csv(out/"phase2e_decision_log.csv",index=False)

    summary={
      "phase":"2E","contract_version":CONTRACT_VERSION,
      "scope":"Purpose-specific analytical eligibility flags and derived views; source data remains unchanged",
      "source_files_unchanged":True,
      "source_hashes_sha256":{"transaction_data.csv":sha256(tx_path),"product.csv":sha256(product_path),"causal_data.csv":sha256(causal_path)},
      "transaction_contract":tx_stats,
      "product_class_counts":class_counts.to_dict(orient="records"),
      "causal_panel":{"total_rows":int(causal_stats[0]),"distinct_candidate_keys":int(causal_stats[1]),"excess_rows":int(causal_stats[2]),
        "conflict_keys_quarantined":int(con.execute("SELECT count(*) FROM conflict_keys").fetchone()[0]),
        "transaction_join_approved":False,"promotion_exposure_approved_for_modelling":False},
      "outputs":["transaction_analytics_contract.parquet","household_receipts_candidate.parquet",
        "product_eligibility_contract.csv","product_class_counts.csv","transaction_eligibility_counts.csv",
        "promotion_conflict_quarantine.csv","phase2e_decision_log.csv"],
      "interpretation":{
        "customer_value":"Household receipts candidate is retailer SALES_VALUE sum, not customer-paid spend, CLV or profit.",
        "unit_demand":"Eligibility is within-product only; no cross-product unit aggregation is approved.",
        "price":"Both documented formula candidates are supplied, but no formula is selected without a validated loyalty-status rule.",
        "promotion":"All causal exposure use remains blocked pending source conflict resolution and a verified transaction DAY to panel WEEK_NO mapping.",
        "profit":"Contribution profit remains scenario-based because full costs are absent."},
      "limitations":[
        "The contract does not resolve conflicting causal exposure assignments.",
        "No authoritative quantity unit conversion for gasoline or miscellaneous sales has been established.",
        "Product taxonomy rules are deliberately conservative and are versioned; future evidence may require a new contract version.",
        "Positive SALES_VALUE is used only as an observed retailer-receipt filter, not proof of customer payment or profitability.",
        "No transaction records are deleted; flags and derived views retain the full transaction row population.",
        "No modelling, causal estimation, or forecast fitting is performed in Phase 2E."
      ]}
    (out/"phase2e_analytical_contract.json").write_text(json.dumps(summary,indent=2,default=str),encoding="utf-8")
    print(json.dumps({"phase":"2E","contract_version":CONTRACT_VERSION,"transaction":tx_stats,
      "causal_panel":summary["causal_panel"],"outputs":summary["outputs"]},indent=2))
    con.close()

if __name__=="__main__": main()
