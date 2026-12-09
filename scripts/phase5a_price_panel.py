from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import duckdb
import pandas as pd

VERSION = "1.0.0"

def q(path: Path) -> str:
    return "'" + str(path.resolve()).replace("'", "''") + "'"

def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def run(input_path: Path, output_dir: Path, memory_limit: str = "4GB", threads: int = 2) -> dict:
    if not input_path.is_file() or input_path.stat().st_size == 0:
        raise ValueError("Phase 2E Parquet input is missing or empty")
    output_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    temp = output_dir / "duckdb_tmp"
    temp.mkdir(exist_ok=True)
    con.execute(f"SET memory_limit='{memory_limit}'")
    con.execute(f"SET threads={int(threads)}")
    con.execute("SET preserve_insertion_order=false")
    con.execute(f"SET temp_directory={q(temp)}")
    con.execute(f"CREATE VIEW tx AS SELECT * FROM read_parquet({q(input_path)})")
    cols = {r[0] for r in con.execute("DESCRIBE tx").fetchall()}
    required = {"household_key", "PRODUCT_ID", "STORE_ID", "DAY", "QUANTITY", "SALES_VALUE",
                "quantity_numeric", "sales_value_numeric", "product_analytical_class",
                "within_product_unit_demand_eligible", "loyalty_card_price_formula_candidate",
                "non_loyalty_card_price_formula_candidate"}
    missing = required - cols
    if missing:
        raise ValueError("Phase 2E schema missing required fields: " + ", ".join(sorted(missing)))
    con.execute("""CREATE VIEW audited AS
        SELECT *,
          try_cast(loyalty_card_price_formula_candidate AS DOUBLE) AS loyalty_price,
          try_cast(non_loyalty_card_price_formula_candidate AS DOUBLE) AS nonloyalty_price,
          CASE WHEN try_cast(loyalty_card_price_formula_candidate AS DOUBLE) IS NOT NULL
                 AND try_cast(non_loyalty_card_price_formula_candidate AS DOUBLE) IS NOT NULL
               THEN true ELSE false END AS both_price_candidates_available,
          CASE WHEN try_cast(loyalty_card_price_formula_candidate AS DOUBLE) < 0
                 OR try_cast(non_loyalty_card_price_formula_candidate AS DOUBLE) < 0
               THEN true ELSE false END AS negative_price_candidate,
          CASE WHEN try_cast(loyalty_card_price_formula_candidate AS DOUBLE) = 0
                 OR try_cast(non_loyalty_card_price_formula_candidate AS DOUBLE) = 0
               THEN true ELSE false END AS zero_price_candidate
        FROM tx""")
    audit = con.execute("""SELECT
        count(*) AS transaction_rows,
        count(*) FILTER (WHERE product_analytical_class='classified_merchandise') AS classified_merchandise_rows,
        count(*) FILTER (WHERE within_product_unit_demand_eligible) AS unit_demand_eligible_rows,
        count(*) FILTER (WHERE both_price_candidates_available) AS both_price_candidates_available_rows,
        count(*) FILTER (WHERE loyalty_price IS NOT NULL) AS loyalty_candidate_rows,
        count(*) FILTER (WHERE nonloyalty_price IS NOT NULL) AS nonloyalty_candidate_rows,
        count(*) FILTER (WHERE negative_price_candidate) AS rows_with_negative_candidate,
        count(*) FILTER (WHERE zero_price_candidate) AS rows_with_zero_candidate,
        count(*) FILTER (WHERE loyalty_price IS NOT NULL AND nonloyalty_price IS NOT NULL
                          AND abs(loyalty_price-nonloyalty_price)>1e-9) AS rows_where_candidates_differ,
        count(*) FILTER (WHERE quantity_numeric<=0 OR quantity_numeric IS NULL) AS nonpositive_or_missing_quantity_rows,
        count(*) FILTER (WHERE product_analytical_class IN
                          ('gasoline_or_fuel','miscellaneous_sales','unknown_taxonomy','unknown_product_id')) AS blocked_taxonomy_rows
        FROM audited""").fetchdf().iloc[0].to_dict()
    audit = {k: int(v) for k, v in audit.items()}
    con.execute(f"""COPY (
        SELECT household_key, PRODUCT_ID, STORE_ID, try_cast(DAY AS BIGINT) AS day_index,
          count(*) AS source_transaction_rows,
          sum(quantity_numeric) AS quantity_units_within_product,
          sum(sales_value_numeric) FILTER (WHERE sales_value_numeric>0) AS retailer_receipts,
          sum(quantity_numeric) FILTER (WHERE within_product_unit_demand_eligible) AS eligible_quantity_units,
          sum(quantity_numeric) FILTER (WHERE both_price_candidates_available) AS price_candidate_quantity,
          sum(loyalty_price * quantity_numeric) FILTER (WHERE both_price_candidates_available)
            / nullif(sum(quantity_numeric) FILTER (WHERE both_price_candidates_available),0) AS loyalty_card_price_candidate_weighted,
          sum(nonloyalty_price * quantity_numeric) FILTER (WHERE both_price_candidates_available)
            / nullif(sum(quantity_numeric) FILTER (WHERE both_price_candidates_available),0) AS non_loyalty_card_price_candidate_weighted,
          count(*) FILTER (WHERE both_price_candidates_available) AS price_candidate_rows,
          count(*) FILTER (WHERE negative_price_candidate) AS negative_price_rows,
          count(*) FILTER (WHERE zero_price_candidate) AS zero_price_rows,
          'candidate_only_loyalty_status_unresolved' AS price_semantics_status,
          true AS within_product_only,
          false AS promotion_exposure_join_approved
        FROM audited
        WHERE within_product_unit_demand_eligible
          AND nullif(trim(household_key),'') IS NOT NULL
          AND nullif(trim(PRODUCT_ID),'') IS NOT NULL
          AND nullif(trim(STORE_ID),'') IS NOT NULL
          AND try_cast(DAY AS BIGINT) IS NOT NULL
        GROUP BY household_key, PRODUCT_ID, STORE_ID, try_cast(DAY AS BIGINT)
        ORDER BY household_key, PRODUCT_ID, STORE_ID, day_index
    ) TO {q(output_dir / 'household_product_store_day_panel.parquet')} (FORMAT PARQUET, COMPRESSION ZSTD)""")
    panel_stats = con.execute(f"""SELECT count(*) panel_rows,
        count(DISTINCT household_key) households,
        count(DISTINCT PRODUCT_ID) products,
        count(DISTINCT STORE_ID) stores,
        count(DISTINCT day_index) day_indices,
        count(*) FILTER (WHERE loyalty_card_price_candidate_weighted IS NOT NULL) loyalty_price_panel_rows,
        count(*) FILTER (WHERE non_loyalty_card_price_candidate_weighted IS NOT NULL) nonloyalty_price_panel_rows
        FROM read_parquet({q(output_dir / 'household_product_store_day_panel.parquet')})""").fetchdf().iloc[0].to_dict()
    panel_stats = {k: int(v) for k, v in panel_stats.items()}
    con.execute(f"""COPY (
        SELECT PRODUCT_ID, STORE_ID, try_cast(DAY AS BIGINT) AS day_index,
          count(*) AS source_transaction_rows,
          count(DISTINCT household_key) AS purchasing_households,
          sum(quantity_numeric) AS quantity_units_within_product,
          sum(sales_value_numeric) FILTER (WHERE sales_value_numeric>0) AS retailer_receipts,
          sum(loyalty_price * quantity_numeric) FILTER (WHERE both_price_candidates_available)
            / nullif(sum(quantity_numeric) FILTER (WHERE both_price_candidates_available),0) AS loyalty_card_price_candidate_weighted,
          sum(nonloyalty_price * quantity_numeric) FILTER (WHERE both_price_candidates_available)
            / nullif(sum(quantity_numeric) FILTER (WHERE both_price_candidates_available),0) AS non_loyalty_card_price_candidate_weighted,
          'candidate_only_loyalty_status_unresolved' AS price_semantics_status,
          false AS promotion_exposure_join_approved
        FROM audited
        WHERE within_product_unit_demand_eligible
          AND nullif(trim(PRODUCT_ID),'') IS NOT NULL
          AND nullif(trim(STORE_ID),'') IS NOT NULL
          AND try_cast(DAY AS BIGINT) IS NOT NULL
        GROUP BY PRODUCT_ID, STORE_ID, try_cast(DAY AS BIGINT)
        ORDER BY PRODUCT_ID, STORE_ID, day_index
    ) TO {q(output_dir / 'product_store_day_panel.parquet')} (FORMAT PARQUET, COMPRESSION ZSTD)""")
    audit["price_formula_semantics_selected"] = False
    audit["loyalty_status_inferred"] = False
    audit["promotion_exposure_join_approved"] = False
    summary = {
        "phase": "5A",
        "contract_version": VERSION,
        "input_file": input_path.name,
        "input_sha256": digest(input_path),
        "price_semantics_audit": audit,
        "eligible_household_product_store_day_panel": panel_stats,
        "eligibility": {
            "grain": ["household_key", "PRODUCT_ID", "STORE_ID", "DAY"],
            "requires": ["positive quantity", "classified_merchandise taxonomy", "non-null household, product, store and numeric DAY"],
            "quantity_comparability": "within PRODUCT_ID only; no cross-product quantity aggregation",
            "price": "Both Phase 2E guide-derived candidates remain separate; no loyalty status inference or formula selection",
            "promotion": "No causal exposure join; conflicting product-store-week keys and DAY-to-WEEK_NO mapping remain unresolved",
            "receipts": "SALES_VALUE is retailer receipts, not verified customer-paid spend, margin or contribution profit"
        },
        "panel": panel_stats,
        "outputs": ["phase5a_price_semantics_audit.json", "household_product_store_day_panel.parquet", "product_store_day_panel.parquet"],
        "models_fitted": False
    }
    (output_dir / "phase5a_price_semantics_audit.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    con.close()
    return summary

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/phase2e/transaction_analytics_contract.parquet")
    parser.add_argument("--output-dir", default="reports/phase5a")
    parser.add_argument("--memory-limit", default="4GB")
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()
    result = run(Path(args.input), Path(args.output_dir), args.memory_limit, args.threads)
    print(json.dumps(result, indent=2, allow_nan=False))

if __name__ == "__main__":
    main()
