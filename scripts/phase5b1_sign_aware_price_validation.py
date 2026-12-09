from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import duckdb

VERSION = "1.0.0"

def q(path: Path) -> str:
    return "'" + str(path.resolve()).replace("'", "''") + "'"

def worked_example_checks() -> dict:
    rows = [
        {"line": 1, "quantity": 1.0, "sales_value": 1.39, "retail_disc": 0.0, "coupon_match_disc": 0.0,
         "expected_regular_shelf_price": 1.39, "expected_loyalty_price": 1.39},
        {"line": 2, "quantity": 2.0, "sales_value": 2.0, "retail_disc": -1.34, "coupon_match_disc": 0.0,
         "expected_regular_shelf_price": 1.67, "expected_loyalty_price": 1.0},
        {"line": 3, "quantity": 2.0, "sales_value": 2.89, "retail_disc": 0.0, "coupon_match_disc": -0.45,
         "expected_regular_shelf_price": 1.67, "expected_loyalty_price": 1.67},
    ]
    checks = []
    for row in rows:
        qn, sales = row["quantity"], row["sales_value"]
        retail, match = row["retail_disc"], row["coupon_match_disc"]
        regular = (sales - (retail + match)) / qn
        loyalty = (sales - match) / qn
        checks.append({
            "line": row["line"],
            "regular_shelf_price_from_guide_formula": regular,
            "discounted_shelf_price_from_guide_formula": loyalty,
            "expected_regular_shelf_price": row["expected_regular_shelf_price"],
            "expected_loyalty_price": row["expected_loyalty_price"],
            "regular_price_matches": abs(regular-row["expected_regular_shelf_price"]) < 1e-9,
            "discounted_price_matches": abs(loyalty-row["expected_loyalty_price"]) < 1e-9
        })
    return {"checks": checks, "all_passed": all(x["regular_price_matches"] and x["discounted_price_matches"] for x in checks),
            "sign_convention": "Worked-example discounts are represented as positive magnitudes in prose; raw transaction discount fields are negative-signed. The published formula subtracts the signed field, so a negative RETAIL_DISC is added back to SALES_VALUE."}

def run(transaction_csv: Path, product_csv: Path, out: Path, memory_limit: str = "4GB", threads: int = 2) -> dict:
    for p in (transaction_csv, product_csv):
        if not p.is_file() or p.stat().st_size == 0:
            raise ValueError("Missing or empty raw source file: " + str(p))
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "duckdb_tmp"
    tmp.mkdir(exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET memory_limit='{memory_limit}'")
    con.execute(f"SET threads={int(threads)}")
    con.execute("SET preserve_insertion_order=false")
    con.execute(f"SET temp_directory={q(tmp)}")
    con.execute(f"CREATE VIEW tx AS SELECT * FROM read_csv({q(transaction_csv)}, header=true, all_varchar=true)")
    con.execute(f"CREATE VIEW products AS SELECT * FROM read_csv({q(product_csv)}, header=true, all_varchar=true)")
    tx_cols = {r[0] for r in con.execute("DESCRIBE tx").fetchall()}
    prod_cols = {r[0] for r in con.execute("DESCRIBE products").fetchall()}
    required_tx = {"household_key", "BASKET_ID", "DAY", "PRODUCT_ID", "QUANTITY", "SALES_VALUE", "STORE_ID", "RETAIL_DISC", "COUPON_MATCH_DISC"}
    required_product = {"PRODUCT_ID", "DEPARTMENT", "COMMODITY_DESC", "SUB_COMMODITY_DESC"}
    if required_tx - tx_cols:
        raise ValueError("Transaction schema missing: " + ", ".join(sorted(required_tx-tx_cols)))
    if required_product - prod_cols:
        raise ValueError("Product schema missing: " + ", ".join(sorted(required_product-prod_cols)))
    con.execute("""CREATE VIEW classified_products AS
        SELECT PRODUCT_ID,
        CASE
          WHEN upper(coalesce(DEPARTMENT,''))='GAS'
            OR upper(coalesce(DEPARTMENT,'')) LIKE '%GASOLINE%'
            OR upper(coalesce(COMMODITY_DESC,'')) LIKE '%GASOLINE%'
            OR upper(coalesce(SUB_COMMODITY_DESC,'')) LIKE '%GASOLINE%' THEN 'gasoline_or_fuel'
          WHEN upper(coalesce(DEPARTMENT,'')) LIKE '%MISCELLANEOUS%'
            OR upper(coalesce(COMMODITY_DESC,'')) LIKE '%MISCELLANEOUS%'
            OR upper(coalesce(SUB_COMMODITY_DESC,'')) LIKE '%MISCELLANEOUS%'
            OR upper(coalesce(COMMODITY_DESC,'')) LIKE '%MISC SALES%'
            OR upper(coalesce(SUB_COMMODITY_DESC,'')) LIKE '%MISC SALES%' THEN 'miscellaneous_sales'
          WHEN nullif(trim(coalesce(DEPARTMENT,'')),'') IS NULL
            OR nullif(trim(coalesce(COMMODITY_DESC,'')),'') IS NULL
            OR nullif(trim(coalesce(SUB_COMMODITY_DESC,'')),'') IS NULL THEN 'unknown_taxonomy'
          ELSE 'classified_merchandise'
        END AS product_class
        FROM products""")
    con.execute("""CREATE VIEW raw_audit AS
        SELECT t.*,
          try_cast(QUANTITY AS DOUBLE) quantity_n,
          try_cast(SALES_VALUE AS DOUBLE) sales_n,
          try_cast(RETAIL_DISC AS DOUBLE) retail_disc_n,
          try_cast(COUPON_MATCH_DISC AS DOUBLE) coupon_match_disc_n,
          coalesce(p.product_class,'unknown_product_id') product_class,
          CASE WHEN try_cast(QUANTITY AS DOUBLE)>0
                 AND try_cast(SALES_VALUE AS DOUBLE)>0
                 AND try_cast(RETAIL_DISC AS DOUBLE) IS NOT NULL
                 AND try_cast(COUPON_MATCH_DISC AS DOUBLE) IS NOT NULL
               THEN (try_cast(SALES_VALUE AS DOUBLE) -
                    (try_cast(RETAIL_DISC AS DOUBLE)+try_cast(COUPON_MATCH_DISC AS DOUBLE))) /
                    nullif(try_cast(QUANTITY AS DOUBLE),0) END regular_shelf_price_candidate,
          CASE WHEN try_cast(QUANTITY AS DOUBLE)>0
                 AND try_cast(SALES_VALUE AS DOUBLE)>0
                 AND try_cast(COUPON_MATCH_DISC AS DOUBLE) IS NOT NULL
               THEN (try_cast(SALES_VALUE AS DOUBLE)-try_cast(COUPON_MATCH_DISC AS DOUBLE)) /
                    nullif(try_cast(QUANTITY AS DOUBLE),0) END loyalty_discounted_price_candidate
        FROM tx t LEFT JOIN classified_products p USING(PRODUCT_ID)""")
    total = con.execute("""SELECT count(*) total_rows,
        count(*) FILTER(WHERE retail_disc_n>0) positive_retail_disc_rows,
        count(*) FILTER(WHERE retail_disc_n<0) negative_retail_disc_rows,
        count(*) FILTER(WHERE retail_disc_n=0) zero_retail_disc_rows,
        count(*) FILTER(WHERE retail_disc_n IS NULL) missing_or_non_numeric_retail_disc_rows
        FROM raw_audit""").fetchdf().iloc[0].to_dict()
    sign_rows = con.execute("""SELECT
        CASE WHEN retail_disc_n>0 THEN 'positive'
             WHEN retail_disc_n<0 THEN 'negative'
             WHEN retail_disc_n=0 THEN 'zero'
             ELSE 'missing_or_non_numeric' END retail_disc_sign,
        count(*) transaction_rows,
        count(*) FILTER(WHERE regular_shelf_price_candidate IS NOT NULL
                          AND loyalty_discounted_price_candidate IS NOT NULL) both_candidate_rows,
        count(*) FILTER(WHERE regular_shelf_price_candidate IS NOT NULL
                          AND loyalty_discounted_price_candidate IS NOT NULL
                          AND abs(regular_shelf_price_candidate-loyalty_discounted_price_candidate)>1e-9) disagreement_rows
        FROM raw_audit GROUP BY 1 ORDER BY 1""").fetchdf()
    sign_rows.to_csv(out/"retail_disc_sign_reconciliation.csv", index=False)
    eligible = con.execute("""SELECT count(*) total,
        count(*) FILTER(WHERE retail_disc_n<>0) nonzero_retail_disc_rows,
        count(*) FILTER(WHERE retail_disc_n=0) zero_retail_disc_rows,
        count(*) FILTER(WHERE abs(regular_shelf_price_candidate-loyalty_discounted_price_candidate)>1e-9) disagreement_rows,
        count(*) FILTER(WHERE retail_disc_n<>0 AND abs(regular_shelf_price_candidate-loyalty_discounted_price_candidate)>1e-9) nonzero_and_disagree_rows,
        count(*) FILTER(WHERE retail_disc_n=0 AND abs(regular_shelf_price_candidate-loyalty_discounted_price_candidate)<=1e-9) zero_and_agree_rows,
        count(*) FILTER(WHERE (retail_disc_n<>0) <>
            (abs(regular_shelf_price_candidate-loyalty_discounted_price_candidate)>1e-9)) mismatch_rows
        FROM raw_audit
        WHERE product_class='classified_merchandise'
          AND quantity_n>0 AND sales_n>0
          AND retail_disc_n IS NOT NULL AND coupon_match_disc_n IS NOT NULL
          AND regular_shelf_price_candidate IS NOT NULL
          AND loyalty_discounted_price_candidate IS NOT NULL""").fetchdf().iloc[0].to_dict()
    mismatch_path = out/"retail_disc_identity_mismatch_rows.csv"
    con.execute(f"""COPY (
        SELECT household_key, BASKET_ID, DAY, PRODUCT_ID, STORE_ID,
          quantity_n, sales_n, retail_disc_n, coupon_match_disc_n,
          regular_shelf_price_candidate, loyalty_discounted_price_candidate,
          abs(regular_shelf_price_candidate-loyalty_discounted_price_candidate) AS absolute_candidate_gap,
          abs(retail_disc_n/quantity_n) AS theoretical_gap
        FROM raw_audit
        WHERE product_class='classified_merchandise'
          AND quantity_n>0 AND sales_n>0
          AND retail_disc_n IS NOT NULL AND coupon_match_disc_n IS NOT NULL
          AND regular_shelf_price_candidate IS NOT NULL
          AND loyalty_discounted_price_candidate IS NOT NULL
          AND ((retail_disc_n<>0) <>
            (abs(regular_shelf_price_candidate-loyalty_discounted_price_candidate)>1e-9))
        ORDER BY abs(retail_disc_n/quantity_n), household_key, BASKET_ID
    ) TO {q(mismatch_path)} (HEADER, DELIMITER ',')""")
    history_path = out/"product_store_price_history.csv"
    con.execute(f"""COPY (
        SELECT PRODUCT_ID, STORE_ID,
          count(*) transaction_rows,
          count(DISTINCT try_cast(DAY AS BIGINT)) observed_day_indices,
          count(*) FILTER(WHERE retail_disc_n<0) negative_retail_disc_rows,
          count(*) FILTER(WHERE retail_disc_n>0) positive_retail_disc_rows,
          count(*) FILTER(WHERE retail_disc_n=0) zero_retail_disc_rows,
          count(*) FILTER(WHERE abs(regular_shelf_price_candidate-loyalty_discounted_price_candidate)>1e-9) disagreement_rows,
          count(DISTINCT round(regular_shelf_price_candidate,4)) FILTER(WHERE regular_shelf_price_candidate>0) distinct_regular_shelf_prices,
          count(DISTINCT round(loyalty_discounted_price_candidate,4)) FILTER(WHERE loyalty_discounted_price_candidate>0) distinct_discounted_prices,
          min(regular_shelf_price_candidate) FILTER(WHERE regular_shelf_price_candidate>0) regular_price_min,
          max(regular_shelf_price_candidate) FILTER(WHERE regular_shelf_price_candidate>0) regular_price_max,
          min(loyalty_discounted_price_candidate) FILTER(WHERE loyalty_discounted_price_candidate>0) discounted_price_min,
          max(loyalty_discounted_price_candidate) FILTER(WHERE loyalty_discounted_price_candidate>0) discounted_price_max,
          avg(regular_shelf_price_candidate-loyalty_discounted_price_candidate) mean_candidate_gap
        FROM raw_audit
        WHERE product_class='classified_merchandise'
          AND quantity_n>0 AND sales_n>0
          AND retail_disc_n IS NOT NULL AND coupon_match_disc_n IS NOT NULL
        GROUP BY PRODUCT_ID, STORE_ID
        ORDER BY PRODUCT_ID, STORE_ID
    ) TO {q(history_path)} (HEADER, DELIMITER ',')""")
    history = con.execute(f"""SELECT count(*) pairs,
        count(*) FILTER(WHERE observed_day_indices>=30) pairs_30plus_days,
        median(observed_day_indices) median_observed_days,
        quantile_cont(observed_day_indices,.9) p90_observed_days,
        count(*) FILTER(WHERE distinct_regular_shelf_prices>1) pairs_with_regular_price_variation,
        count(*) FILTER(WHERE distinct_discounted_prices>1) pairs_with_discounted_price_variation
        FROM read_csv_auto({q(history_path)})""").fetchdf().iloc[0].to_dict()
    checks = worked_example_checks()
    if not checks["all_passed"]:
        raise RuntimeError("Worked-example formula reconciliation failed")
    total = {k:int(v) for k,v in total.items()}
    eligible = {k:int(v) for k,v in eligible.items()}
    history = {k:(int(v) if k in ("pairs","pairs_30plus_days","pairs_with_regular_price_variation","pairs_with_discounted_price_variation") else float(v)) for k,v in history.items()}
    result = {
        "phase":"5B.1.1","version":VERSION,
        "source_files":{"transaction_data.csv_sha256":hashlib.sha256(transaction_csv.read_bytes()).hexdigest(),
                        "product.csv_sha256":hashlib.sha256(product_csv.read_bytes()).hexdigest()},
        "raw_transaction_discount_signs":total,
        "eligible_price_rows":eligible,
        "exact_disagreement_identity": {
            "tested_rows":eligible["total"],
            "mismatch_rows":eligible["mismatch_rows"],
            "disagreement_occurs_iff_retail_disc_nonzero":eligible["mismatch_rows"]==0,
            "interpretation":"For rows with both valid candidates, their algebraic difference is -RETAIL_DISC/QUANTITY. With positive quantity, disagreement is therefore equivalent to nonzero RETAIL_DISC, subject to the declared numeric tolerance."
        },
        "worked_example_reconciliation":checks,
        "product_store_history":history,
        "price_semantics":{
            "negative_retail_disc_interpretation":"Subtracting a negative raw RETAIL_DISC adds its absolute discount magnitude back to SALES_VALUE. Under the guide formulas, this yields the regular shelf-price candidate.",
            "zero_retail_disc_interpretation":"No loyalty-card discount amount is recorded on that line; this does not establish household non-membership.",
            "positive_retail_disc_interpretation":"Retained and reported separately; its sign is not silently normalized. Positive values produce the opposite candidate ordering and require source-row inspection.",
            "formula_selected":False,
            "household_loyalty_status_inferred":False,
            "sales_value_is_customer_paid_spend":False,
            "contribution_profit_estimated":False
        },
        "modeling_gates":{"price_elasticity_estimation_approved":False,"zero_demand_forecasting_approved":False,"promotion_join_approved":False},
        "outputs":["phase5b1_sign_aware_price_validation.json","retail_disc_sign_reconciliation.csv","retail_disc_identity_mismatch_rows.csv","product_store_price_history.csv"],
        "models_fitted":False
    }
    (out/"phase5b1_sign_aware_price_validation.json").write_text(json.dumps(result,indent=2,allow_nan=False),encoding="utf-8")
    con.close()
    return result

def main() -> None:
    parser=argparse.ArgumentParser()
    parser.add_argument("--transactions",default="data/raw/transaction_data.csv")
    parser.add_argument("--products",default="data/raw/product.csv")
    parser.add_argument("--output-dir",default="reports/phase5b1")
    parser.add_argument("--memory-limit",default="4GB")
    parser.add_argument("--threads",type=int,default=2)
    args=parser.parse_args()
    print(json.dumps(run(Path(args.transactions),Path(args.products),Path(args.output_dir),args.memory_limit,args.threads),indent=2))

if __name__=="__main__":
    main()
