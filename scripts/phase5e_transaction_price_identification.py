from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import duckdb

VERSION = "1.1.0"


def sql_path(path: Path) -> str:
    return "'" + str(path.resolve()).replace("'", "''") + "'"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def record(connection, query: str, parameters=None) -> dict:
    cursor = connection.execute(query, parameters or [])
    names = [item[0] for item in cursor.description]
    values = cursor.fetchone()
    result = {}
    for name, value in zip(names, values):
        if isinstance(value, float) and not math.isfinite(value):
            value = None
        result[name] = value
    return result


def read_phase5d(path: Path) -> dict:
    if not path.is_file() or not path.stat().st_size:
        raise ValueError("Phase 5D reference summary is missing")
    result = json.loads(path.read_text(encoding="utf-8"))
    chronology = result.get("chronology", {})
    if result.get("phase") != "5D" or chronology.get("final_holdout_rows_materialized") is not False or chronology.get("final_holdout_rows_scored") is not False:
        raise ValueError("Phase 5D reference is invalid or does not certify a sealed holdout")
    return result


def run(source: Path, product_source: Path, reference_path: Path, out: Path, memory_limit: str = "4GB", threads: int = 2) -> dict:
    if not source.is_file() or not source.stat().st_size:
        raise ValueError("Raw transaction_data.csv is missing or empty")
    if not product_source.is_file() or not product_source.stat().st_size:
        raise ValueError("Raw product.csv is missing or empty")
    reference = read_phase5d(reference_path)
    out.mkdir(parents=True, exist_ok=True)
    temp = out / "duckdb_tmp"
    temp.mkdir(exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET memory_limit='{memory_limit}'")
    con.execute(f"SET threads={int(threads)}")
    con.execute("SET preserve_insertion_order=false")
    con.execute(f"SET temp_directory={sql_path(temp)}")
    con.execute(f"CREATE VIEW raw AS SELECT * FROM read_csv_auto({sql_path(source)},header=true,sample_size=-1)")
    con.execute(f"CREATE VIEW products AS SELECT * FROM read_csv_auto({sql_path(product_source)},header=true,sample_size=-1)")
    columns = {row[0] for row in con.execute("DESCRIBE raw").fetchall()}
    product_columns = {row[0] for row in con.execute("DESCRIBE products").fetchall()}
    required = {"household_key", "BASKET_ID", "DAY", "PRODUCT_ID", "QUANTITY", "SALES_VALUE", "STORE_ID", "RETAIL_DISC", "COUPON_MATCH_DISC"}
    product_required = {"PRODUCT_ID", "DEPARTMENT", "COMMODITY_DESC", "SUB_COMMODITY_DESC"}
    if required - columns:
        raise ValueError("Missing transaction fields: " + ", ".join(sorted(required - columns)))
    if product_required - product_columns:
        raise ValueError("Missing product taxonomy fields: " + ", ".join(sorted(product_required - product_columns)))
    con.execute("""CREATE TABLE ranked_days AS
      SELECT day_index,row_number() OVER(ORDER BY day_index) day_rank
      FROM (SELECT DISTINCT try_cast(DAY AS BIGINT) day_index FROM raw
            WHERE try_cast(DAY AS BIGINT) IS NOT NULL) d""")
    day_count = int(con.execute("SELECT count(*) FROM ranked_days").fetchone()[0])
    if day_count < 40:
        raise ValueError("Fewer than 40 distinct DAY indices")
    end_rank = int(math.floor(day_count * .85))
    end_day = int(con.execute("SELECT day_index FROM ranked_days WHERE day_rank=?", [end_rank]).fetchone()[0])
    old = reference["chronology"]
    if (int(old.get("distinct_day_indices", -1)), int(old.get("analysis_end_rank", -1)), int(old.get("analysis_end_day_index", -1))) != (day_count, end_rank, end_day):
        raise ValueError("Phase 5D and raw transaction chronology/cutoff do not match")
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
    con.execute("""CREATE TABLE line_prices AS
      SELECT r.household_key,r.BASKET_ID basket_id,try_cast(r.DAY AS BIGINT) day_index,
        r.PRODUCT_ID product_id,r.STORE_ID store_id,p.product_analytical_class,
        try_cast(r.QUANTITY AS DOUBLE) quantity,
        try_cast(r.SALES_VALUE AS DOUBLE) sales_value,try_cast(r.RETAIL_DISC AS DOUBLE) retail_disc,
        try_cast(r.COUPON_MATCH_DISC AS DOUBLE) coupon_match_disc,
        CASE WHEN try_cast(r.SALES_VALUE AS DOUBLE)>0 AND try_cast(r.RETAIL_DISC AS DOUBLE) IS NOT NULL
          AND try_cast(r.COUPON_MATCH_DISC AS DOUBLE) IS NOT NULL
          THEN (try_cast(r.SALES_VALUE AS DOUBLE)-(try_cast(r.RETAIL_DISC AS DOUBLE)+try_cast(r.COUPON_MATCH_DISC AS DOUBLE))) / try_cast(r.QUANTITY AS DOUBLE) END regular_price,
        CASE WHEN try_cast(r.SALES_VALUE AS DOUBLE)>0 AND try_cast(r.COUPON_MATCH_DISC AS DOUBLE) IS NOT NULL
          THEN (try_cast(r.SALES_VALUE AS DOUBLE)-try_cast(r.COUPON_MATCH_DISC AS DOUBLE)) / try_cast(r.QUANTITY AS DOUBLE) END discounted_price
      FROM raw r
      JOIN ranked_days d ON try_cast(r.DAY AS BIGINT)=d.day_index
      LEFT JOIN product_classified p ON CAST(r.PRODUCT_ID AS VARCHAR)=CAST(p.PRODUCT_ID AS VARCHAR)
      WHERE d.day_rank<=? AND try_cast(r.QUANTITY AS DOUBLE)>0
        AND r.PRODUCT_ID IS NOT NULL AND r.STORE_ID IS NOT NULL
        AND p.product_analytical_class='classified_merchandise'""", [end_rank])
    base = record(con, """SELECT count(*) transaction_lines,count(DISTINCT product_id) products,
      count(DISTINCT store_id) stores,count(DISTINCT day_index) day_indices,
      count(DISTINCT CAST(product_id AS VARCHAR)||'|'||CAST(store_id AS VARCHAR)) product_store_pairs,
      count(*) FILTER(WHERE retail_disc<0) negative_retail_disc_rows,
      count(*) FILTER(WHERE retail_disc=0) zero_retail_disc_rows,
      count(*) FILTER(WHERE retail_disc>0) positive_retail_disc_rows,
      count(*) FILTER(WHERE regular_price>0) positive_regular_candidate_rows,
      count(*) FILTER(WHERE discounted_price>0) positive_discounted_candidate_rows,
      count(*) FILTER(WHERE regular_price>0 AND discounted_price>0 AND abs(regular_price-discounted_price)>1e-9) candidate_disagreement_rows,
      count(*) FILTER(WHERE regular_price IS NOT NULL AND discounted_price IS NOT NULL AND abs(regular_price-discounted_price+retail_disc/quantity)>1e-9) price_identity_exception_rows
      FROM line_prices""")
    con.execute("""CREATE TABLE day_support AS
      SELECT product_id,store_id,day_index,count(*) line_count,count(DISTINCT basket_id) baskets,
        count(*) FILTER(WHERE regular_price>0) regular_rows,
        count(DISTINCT round(regular_price,4)) FILTER(WHERE regular_price>0) regular_levels,
        min(regular_price) FILTER(WHERE regular_price>0) regular_min,
        max(regular_price) FILTER(WHERE regular_price>0) regular_max,
        count(*) FILTER(WHERE discounted_price>0) discounted_rows,
        count(DISTINCT round(discounted_price,4)) FILTER(WHERE discounted_price>0) discounted_levels,
        min(discounted_price) FILTER(WHERE discounted_price>0) discounted_min,
        max(discounted_price) FILTER(WHERE discounted_price>0) discounted_max,
        count(*) FILTER(WHERE retail_disc<0) negative_discount_rows,
        count(*) FILTER(WHERE retail_disc=0) zero_discount_rows,
        count(*) FILTER(WHERE retail_disc>0) positive_discount_rows
      FROM line_prices GROUP BY product_id,store_id,day_index""")
    intraday = record(con, """SELECT count(*) product_store_days,
      count(*) FILTER(WHERE regular_levels>1) regular_multi_price_days,
      count(*) FILTER(WHERE discounted_levels>1) discounted_multi_price_days,
      median(regular_max-regular_min) FILTER(WHERE regular_levels>1) median_regular_intraday_range,
      quantile_cont(regular_max-regular_min,.9) FILTER(WHERE regular_levels>1) p90_regular_intraday_range,
      median(discounted_max-discounted_min) FILTER(WHERE discounted_levels>1) median_discounted_intraday_range,
      quantile_cont(discounted_max-discounted_min,.9) FILTER(WHERE discounted_levels>1) p90_discounted_intraday_range
      FROM day_support""")
    con.execute("""CREATE TABLE pair_days AS
      SELECT product_id,store_id,count(*) observed_purchase_days,sum(line_count) transaction_lines,
        sum(baskets) basket_day_count,count(*) FILTER(WHERE regular_levels>1) regular_multi_price_days,
        count(*) FILTER(WHERE discounted_levels>1) discounted_multi_price_days,
        max(regular_levels) max_regular_levels_within_day,max(discounted_levels) max_discounted_levels_within_day,
        median(regular_max-regular_min) FILTER(WHERE regular_levels>1) median_regular_intraday_range,
        median(discounted_max-discounted_min) FILTER(WHERE discounted_levels>1) median_discounted_intraday_range,
        sum(negative_discount_rows) negative_retail_disc_lines,sum(zero_discount_rows) zero_retail_disc_lines,
        sum(positive_discount_rows) positive_retail_disc_lines
      FROM day_support GROUP BY product_id,store_id""")
    con.execute("""CREATE TABLE pair_lines AS
      SELECT product_id,store_id,
        count(DISTINCT round(regular_price,4)) FILTER(WHERE regular_price>0) regular_price_levels_across_lines,
        min(regular_price) FILTER(WHERE regular_price>0) regular_price_min_across_lines,
        max(regular_price) FILTER(WHERE regular_price>0) regular_price_max_across_lines,
        count(DISTINCT round(discounted_price,4)) FILTER(WHERE discounted_price>0) discounted_price_levels_across_lines,
        min(discounted_price) FILTER(WHERE discounted_price>0) discounted_price_min_across_lines,
        max(discounted_price) FILTER(WHERE discounted_price>0) discounted_price_max_across_lines
      FROM line_prices GROUP BY product_id,store_id""")
    support_file = out / "phase5e_product_store_transaction_price_support.csv"
    con.execute(f"""COPY(SELECT d.*,l.regular_price_levels_across_lines,l.regular_price_min_across_lines,
      l.regular_price_max_across_lines,l.discounted_price_levels_across_lines,
      l.discounted_price_min_across_lines,l.discounted_price_max_across_lines
      FROM pair_days d JOIN pair_lines l USING(product_id,store_id)
      ORDER BY product_id,store_id) TO {sql_path(support_file)} (HEADER,DELIMITER ',')""")
    pairs = record(con, """SELECT count(*) product_store_pairs,
      count(*) FILTER(WHERE observed_purchase_days>=2) pairs_2plus_days,
      count(*) FILTER(WHERE observed_purchase_days>=10) pairs_10plus_days,
      count(*) FILTER(WHERE observed_purchase_days>=30) pairs_30plus_days,
      median(observed_purchase_days) median_observed_purchase_days,
      quantile_cont(observed_purchase_days,.9) p90_observed_purchase_days,
      count(*) FILTER(WHERE regular_multi_price_days>0) pairs_with_regular_intraday_dispersion,
      count(*) FILTER(WHERE discounted_multi_price_days>0) pairs_with_discounted_intraday_dispersion
      FROM pair_days""")
    con.close()
    if base["transaction_lines"] == 0 or intraday["product_store_days"] == 0:
        raise ValueError("No positive-quantity classified-merchandise transaction lines are available before the cutoff")
    phase5d_pairs = int(reference.get("panel", {}).get("product_store_pairs", reference.get("price_support", {}).get("pairs", -1)))
    if int(pairs["product_store_pairs"]) != phase5d_pairs:
        raise ValueError(f"Classified-merchandise product-store pairs do not reconcile with Phase 5D: {pairs['product_store_pairs']} versus {phase5d_pairs}")
    sources = [
      {"name":"Dominick's Scanner","url":"https://kiltsdata.chicagobooth.edu/docs/datasets/dominicks-scanner/","capability":"Weekly store-UPC units, prices, profit measures and promotions; source documents randomized experiments in 25+ categories during 1989–1994.","access":"No-cost for academic researchers; academic research only.","decision":"Best separate price/promotion experimental-replication candidate, conditional on verifying category-level assignment files, randomization unit and treatment timing. Not a direct Complete Journey merge; no verified crosswalk or item-level stockout field."},
      {"name":"NIQ RMS Scanner","url":"https://kiltsdata.chicagobooth.edu/docs/datasets/niq-rms-scanner/","capability":"Weekly store-UPC units, dollar sales, prices, feature/display and price-reduction/coupon measures.","access":"University of Chicago subscriber access.","decision":"Potential richer observational panel, but no documented random price assignment, instrument or item-level availability field. Separate design required."},
      {"name":"FreshRetailNet-50K","url":"https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-50K","capability":"Hourly sales, stock-status annotations, discounts and weather/activity fields; 50,000 store-product 90-day series, 865 SKUs, 898 stores, 18 cities.","access":"Public CC BY 4.0 dataset card.","decision":"Best open availability/stockout benchmark, not price assignment or causal elasticity. No verified Complete Journey product/store crosswalk."}
    ]
    result = {
      "phase":"5E","version":VERSION,
      "input":{"transaction_file":source.name,"transaction_sha256":sha256(source),"product_file":product_source.name,"product_sha256":sha256(product_source),"source":"Kaggle dataset frtgnn/dunnhumby-the-complete-journey; exact CSV file hashes recorded"},
      "population":{"eligibility":"positive numeric quantity, non-null PRODUCT_ID and STORE_ID, and product_analytical_class=classified_merchandise using the exact Phase 2E taxonomy rule",
        "blocked_classes":["gasoline_or_fuel","miscellaneous_sales","unknown_taxonomy","unknown_product_id"],
        "parity_check":"Phase 5E classified-merchandise product-store pair count must equal the Phase 5D approved panel at the same chronological cutoff."},
      "chronology":{"distinct_day_indices":day_count,"analysis_end_rank":end_rank,"analysis_end_day_index":end_day,
        "final_holdout_start_rank_exclusive":end_rank,"final_holdout_rows_materialized":False,"final_holdout_rows_scored":False,
        "day_index_note":"DAY is a sequential index, not a calendar date. Distinct DAY indices set the cutoff; later transaction lines were excluded from aggregates."},
      "transaction_price_reconstruction":{"grain":"raw transaction line; PRODUCT_ID x STORE_ID x DAY; PRODUCT_ID x STORE_ID support summary",
        "positive_quantity_classified_merchandise_transaction_lines":base,"intraday_price_support":intraday,"product_store_support":pairs,
        "price_candidates":{"regular_price_candidate":"(SALES_VALUE - (RETAIL_DISC + COUPON_MATCH_DISC)) / QUANTITY",
          "discounted_price_candidate":"(SALES_VALUE - COUPON_MATCH_DISC) / QUANTITY","candidate_input_rule":"positive SALES_VALUE and required source discount fields available; positive quantity and classified-merchandise taxonomy required",
          "source_discount_signs_preserved":True,"price_levels_rounded_for_counting":4,
          "interpretation":"Within-day dispersion shows that a daily weighted average may conceal transaction-line price differences. Differences may reflect transaction-level discounts, coupons, household/offer mix or measurement semantics; they do not prove posted-price changes or exogenous price assignment."},
        "phase5d_comparison":{"phase5d_price_support":reference.get("price_support",{}),"phase5d_panel_product_store_pairs":phase5d_pairs,
          "phase5e_panel_product_store_pairs":int(pairs["product_store_pairs"]),"product_store_pair_count_reconciled":True,"same_cutoff_verified":True}},
      "external_data_inventory":sources,
      "identification_strategy_assessment":{"current_complete_journey":"Transaction-line reconstruction improves observed price support but does not resolve price setting, promotion assignment, availability, supply shocks or selection into purchase.",
        "best_external_price_design_candidate":"Dominick's, only after verifying the exact experiment assignment data and academic-use access.",
        "best_open_availability_benchmark":"FreshRetailNet-50K, as a separate stockout-aware demand benchmark.",
        "observational_price_panel_candidate":"NIQ RMS, if authorized subscriber access is available; observational variation does not identify elasticity by itself.",
        "minimum_evidence_before_causal_estimation":["Documented price assignment or plausibly exogenous shock with known unit and timing.","Treatment/control or instrument definition with relevance, exclusion and no post-treatment conditioning.","Product-store-time assortment and availability/stockout data or a defensible censoring design.","Promotion timing, depth and overlapping campaign controls at matching grain.","Cost/supply or competitor controls where required by the proposed identification design.","Stable keys, licensing, overlap diagnostics and pre-registered validation/falsification plan."],
        "direct_external_merge_approved":False},
      "decision":"Transaction-line reconstruction is approved for descriptive price-support analysis only. External sources offer separate research paths, but no direct merge or Complete Journey causal design is approved.",
      "modeling_gates":{"price_elasticity_estimation_approved":False,"zero_demand_forecasting_approved":False,"promotion_join_approved":False},
      "price_semantics":{"formula_selected":False,"loyalty_status_inferred":False,"causal_elasticity_estimated":False},
      "models_fitted":[],"contribution_profit_estimated":False,
      "outputs":["phase5e_transaction_price_identification.json","phase5e_product_store_transaction_price_support.csv"]}
    (out/"phase5e_transaction_price_identification.json").write_text(json.dumps(result,indent=2,allow_nan=False),encoding="utf-8")
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--input",default="data/phase5e/transaction_data.csv")
    parser.add_argument("--products",default="data/phase5e/product.csv")
    parser.add_argument("--phase5d-summary",default="data/phase5e/phase5d_price_response_feasibility.json")
    parser.add_argument("--output-dir",default="reports/phase5e")
    parser.add_argument("--memory-limit",default="4GB")
    parser.add_argument("--threads",type=int,default=2)
    args=parser.parse_args()
    print(json.dumps(run(Path(args.input),Path(args.products),Path(args.phase5d_summary),Path(args.output_dir),args.memory_limit,args.threads),indent=2,allow_nan=False))


if __name__=="__main__":
    main()