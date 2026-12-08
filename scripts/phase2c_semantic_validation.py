#!/usr/bin/env python3
"""Phase 2C: semantic validation of Phase 2B integrity findings.

Read-only investigation. It classifies duplicate exposure rows, adds product/basket
context to transaction anomaly records, audits coupon mapping repetitions, and
records the source-documented financial semantics. No source rows are modified.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb
import pandas as pd


def sql_path(path: Path) -> str:
    return "'" + str(path.resolve()).replace("'", "''") + "'"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="data/raw")
    parser.add_argument("--phase2b-dir", default="reports/phase2b")
    parser.add_argument("--output-dir", default="reports/phase2c")
    parser.add_argument("--memory-limit", default="4GB")
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()

    data, prior, out = Path(args.data_dir), Path(args.phase2b_dir), Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    required = ["causal_data.csv", "transaction_data.csv", "product.csv", "coupon.csv"]
    missing = [name for name in required if not (data / name).is_file()]
    if missing:
        raise SystemExit("Missing required source files: " + ", ".join(missing))
    prior_required = [
        "causal_panel_duplicate_product_store_week.csv",
        "transaction_anomaly_records.csv",
        "coupon_duplicate_mapping_groups.csv",
        "coupon_upc_product_multi_campaign.csv",
        "phase2b_integrity_summary.json",
    ]
    missing_prior = [name for name in prior_required if not (prior / name).is_file()]
    if missing_prior:
        raise SystemExit("Missing Phase 2B reports: " + ", ".join(missing_prior))

    con = duckdb.connect()
    temp_dir = out / "duckdb_tmp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    con.execute(f"SET memory_limit='{args.memory_limit}'")
    con.execute(f"SET threads={int(args.threads)}")
    con.execute("SET preserve_insertion_order=false")
    con.execute(f"SET temp_directory={sql_path(temp_dir)}")

    causal = sql_path(data / "causal_data.csv")
    tx = sql_path(data / "transaction_data.csv")
    product = sql_path(data / "product.csv")
    coupon = sql_path(data / "coupon.csv")
    dup_keys = sql_path(prior / "causal_panel_duplicate_product_store_week.csv")
    anomalies = sql_path(prior / "transaction_anomaly_records.csv")
    coupon_dups = sql_path(prior / "coupon_duplicate_mapping_groups.csv")
    coupon_multi = sql_path(prior / "coupon_upc_product_multi_campaign.csv")

    con.execute(f"CREATE VIEW causal AS SELECT * FROM read_csv({causal}, header=true, all_varchar=true)")
    con.execute(f"CREATE VIEW duplicate_keys AS SELECT * FROM read_csv({dup_keys}, header=true, all_varchar=true)")
    con.execute(f"CREATE VIEW duplicate_rows AS SELECT c.* FROM causal c INNER JOIN duplicate_keys d USING(PRODUCT_ID,STORE_ID,WEEK_NO)")

    # For each repeated key, distinguish exact repeated rows from conflicting
    # promotion-state assignments. display/mailer are nominal codes.
    classification = con.execute("""
      SELECT PRODUCT_ID, STORE_ID, WEEK_NO,
             count(*) AS row_count,
             count(DISTINCT coalesce(display, '<NULL>')) AS distinct_display_codes,
             count(DISTINCT coalesce(mailer, '<NULL>')) AS distinct_mailer_codes,
             count(DISTINCT coalesce(display, '<NULL>') || '|' || coalesce(mailer, '<NULL>')) AS distinct_exposure_pairs,
             CASE
               WHEN count(DISTINCT coalesce(display, '<NULL>') || '|' || coalesce(mailer, '<NULL>')) = 1
                 THEN 'repeated_identical_exposure'
               ELSE 'conflicting_exposure_assignments'
             END AS classification,
             string_agg(DISTINCT coalesce(display, '<NULL>'), ';' ORDER BY coalesce(display, '<NULL>')) AS display_codes,
             string_agg(DISTINCT coalesce(mailer, '<NULL>'), ';' ORDER BY coalesce(mailer, '<NULL>')) AS mailer_codes
      FROM duplicate_rows
      GROUP BY PRODUCT_ID, STORE_ID, WEEK_NO
      ORDER BY classification, PRODUCT_ID, STORE_ID, WEEK_NO
    """).fetchdf()
    classification.to_csv(out / "causal_duplicate_key_classification.csv", index=False)
    con.execute(f"""
      COPY (
        SELECT c.*
        FROM duplicate_rows c
        ORDER BY PRODUCT_ID, STORE_ID, WEEK_NO, display, mailer
      ) TO {sql_path(out / "causal_duplicate_records.csv")} (HEADER, DELIMITER ',')
    """)
    causal_counts = {
        "duplicate_key_groups": int(len(classification)),
        "duplicate_rows": int(classification.row_count.sum()) if len(classification) else 0,
        "groups_with_identical_exposure": int((classification.classification == "repeated_identical_exposure").sum()),
        "groups_with_conflicting_exposure": int((classification.classification == "conflicting_exposure_assignments").sum()),
        "extra_rows_beyond_one_per_key": int((classification.row_count - 1).sum()) if len(classification) else 0,
    }

    # Add product taxonomy and basket-level context to anomalous transaction rows.
    con.execute(f"CREATE VIEW anomaly AS SELECT * FROM read_csv({anomalies}, header=true, all_varchar=true)")
    con.execute(f"CREATE VIEW products AS SELECT * FROM read_csv({product}, header=true, all_varchar=true)")
    con.execute(f"CREATE VIEW transactions AS SELECT * FROM read_csv({tx}, header=true, all_varchar=true)")
    con.execute("""
      CREATE VIEW basket_context AS
      SELECT household_key, BASKET_ID, DAY, STORE_ID,
             count(*) AS basket_line_count,
             sum(try_cast(QUANTITY AS DOUBLE)) AS basket_quantity_sum,
             sum(try_cast(SALES_VALUE AS DOUBLE)) AS basket_sales_value_sum
      FROM transactions
      GROUP BY household_key, BASKET_ID, DAY, STORE_ID
    """)
    con.execute(f"""
      COPY (
        SELECT a.*, p.DEPARTMENT, p.BRAND, p.COMMODITY_DESC, p.SUB_COMMODITY_DESC,
               b.basket_line_count, b.basket_quantity_sum, b.basket_sales_value_sum
        FROM anomaly a
        LEFT JOIN products p USING(PRODUCT_ID)
        LEFT JOIN basket_context b USING(household_key, BASKET_ID, DAY, STORE_ID)
        ORDER BY try_cast(a.QUANTITY AS DOUBLE) DESC, try_cast(a.SALES_VALUE AS DOUBLE), a.household_key
      ) TO {sql_path(out / "transaction_anomalies_with_context.csv")} (HEADER, DELIMITER ',')
    """)
    anomaly_summary = con.execute("""
      SELECT
        count(*) AS anomaly_rows,
        count(*) FILTER (WHERE flag_zero_quantity='1') AS zero_quantity_rows,
        count(*) FILTER (WHERE flag_extreme_quantity='1') AS extreme_quantity_rows,
        count(*) FILTER (WHERE flag_zero_sales='1') AS zero_sales_rows,
        count(*) FILTER (WHERE flag_negative_quantity='1') AS negative_quantity_rows,
        count(*) FILTER (WHERE flag_negative_sales='1') AS negative_sales_rows,
        count(DISTINCT household_key) AS affected_households,
        count(DISTINCT BASKET_ID) AS affected_baskets,
        count(DISTINCT PRODUCT_ID) AS affected_products
      FROM anomaly
    """).fetchdf().iloc[0].to_dict()
    anomaly_summary = {k: int(v) for k, v in anomaly_summary.items()}

    product_anomalies = con.execute("""
      SELECT a.PRODUCT_ID, p.DEPARTMENT, p.BRAND, p.COMMODITY_DESC, p.SUB_COMMODITY_DESC,
             count(*) AS flagged_rows,
             sum(try_cast(a.QUANTITY AS DOUBLE)) AS flagged_quantity_sum,
             sum(try_cast(a.SALES_VALUE AS DOUBLE)) AS flagged_sales_value_sum,
             count(*) FILTER (WHERE a.flag_zero_quantity='1') AS zero_quantity_rows,
             count(*) FILTER (WHERE a.flag_extreme_quantity='1') AS extreme_quantity_rows,
             count(*) FILTER (WHERE a.flag_zero_sales='1') AS zero_sales_rows
      FROM anomaly a LEFT JOIN products p USING(PRODUCT_ID)
      GROUP BY ALL
      ORDER BY flagged_rows DESC, a.PRODUCT_ID
      LIMIT 500
    """).fetchdf()
    product_anomalies.to_csv(out / "transaction_anomaly_product_context_top500.csv", index=False)

    # Coupon.csv has only three fields. Repeated identical tuples are exact
    # duplicate rows in the observed file, while UPC/product across campaigns
    # is a separate many-campaign mapping question.
    coupon_dup_df = pd.read_csv(prior / "coupon_duplicate_mapping_groups.csv")
    coupon_multi_df = pd.read_csv(prior / "coupon_upc_product_multi_campaign.csv")
    coupon_summary = {
        "observed_columns": ["COUPON_UPC", "PRODUCT_ID", "CAMPAIGN"],
        "duplicate_tuple_groups": int(len(coupon_dup_df)),
        "rows_in_duplicate_groups": int(coupon_dup_df.row_count.sum()) if len(coupon_dup_df) else 0,
        "excess_identical_tuple_rows": int((coupon_dup_df.row_count - 1).sum()) if len(coupon_dup_df) else 0,
        "upc_product_pairs_linked_to_multiple_campaigns": int(len(coupon_multi_df)),
        "decision": "Exact repeated observed tuples can be flagged as redundant records for an analysis view, but preserve the raw file. Multiple campaigns per UPC-product pair are not deduplicated; campaign is part of the observed mapping tuple.",
    }

    # Financial semantics are taken from the original Complete Journey user
    # guide. Keep retailer receipts distinct from customer out-of-pocket price.
    financial = {
        "source_document": "The Complete Journey User Guide (dunnhumby, 2014), transaction_data section, page 4",
        "source_url": "https://raw.githubusercontent.com/Lanbig/CSC465-visualization-project/master/Dataset/dunnhumby%20-%20The%20Complete%20Journey%20User%20Guide.pdf#page=4",
        "documented_sales_value": "Amount received by the retailer on the product sale, accounting for coupon match and loyalty-card discount; it is not the actual amount paid by the customer.",
        "documented_loyalty_card_price_per_unit": "(SALES_VALUE - (RETAIL_DISC + COUPON_MATCH_DISC)) / QUANTITY",
        "documented_non_loyalty_card_price_per_unit": "(SALES_VALUE - COUPON_MATCH_DISC) / QUANTITY",
        "important_interpretation": "COUPON_DISC is a manufacturer-funded below-the-line coupon amount and must not automatically be added to retailer revenue. SALES_VALUE is retailer receipt, not contribution profit. The dataset does not supply full COGS or operating costs.",
        "approved_measure_for_project": "Use SALES_VALUE as observed retailer sales receipts, with the guide's caveat. Keep customer out-of-pocket price as a separate derived measure only when quantity > 0 and required fields are present. Do not call either measure contribution profit.",
        "gross_shelf_price_formula": "The guide's loyalty-card shelf-price reconstruction is based on SALES_VALUE, RETAIL_DISC and COUPON_MATCH_DISC; do not add COUPON_DISC to retailer receipts.",
        "status": "Documented definition accepted for analysis; contribution profit remains scenario-based only.",
    }

    decisions = [
        ["causal_panel_candidate_grain", "Partially resolved", "Classify every repeated product-store-week key by display/mailer agreement; retain all raw rows and do not choose an aggregation rule until conflicting groups are reviewed."],
        ["causal_panel_identical_repeats", "Review output generated", "Exact repeated exposure states are candidates for redundant-row handling in a derived analysis view only; raw source remains immutable."],
        ["causal_panel_conflicting_exposures", "Review required", "If duplicate keys carry different display/mailer codes, investigate source semantics; do not collapse to MAX, MIN or arbitrary first row."],
        ["transaction_zero_quantity", "Investigate with context", "Product, basket, household and discount context exported; exclude from per-unit price calculations where quantity is zero, but retain in raw receipts analysis until semantics are established."],
        ["transaction_extreme_quantity", "Investigate with context", "Product and basket context exported; quantity >= 10 remains a review flag, not an exclusion rule."],
        ["transaction_zero_sales", "Investigate with context", "Product and basket context exported; zero sales may represent promotions or adjustments and are not automatically invalid."],
        ["coupon_duplicate_mapping", "Exact tuple redundancy identified", "Observed tuple is COUPON_UPC + PRODUCT_ID + CAMPAIGN; preserve source and deduplicate only in a documented derived mapping view if needed."],
        ["coupon_upc_product_multi_campaign", "Not a duplicate by observed tuple", "Multiple campaigns per UPC-product pair are retained because campaign is part of the observed mapping tuple."],
        ["financial_measure_definition", "Documented", "Use SALES_VALUE as retailer receipts per the Complete Journey User Guide; it is not customer-paid amount or contribution profit. Keep manufacturer coupon amount distinct."],
    ]
    pd.DataFrame(decisions, columns=["issue", "status", "decision_or_next_check"]).to_csv(out / "phase2c_decision_log.csv", index=False)

    summary = {
        "phase": "2C",
        "scope": "Semantic validation and contextual investigation of Phase 2B findings",
        "source_files_unchanged": True,
        "causal_panel": causal_counts,
        "transaction_anomalies": anomaly_summary,
        "coupon_mapping": coupon_summary,
        "financial_semantics": financial,
        "outputs": [
            "causal_duplicate_key_classification.csv",
            "causal_duplicate_records.csv",
            "transaction_anomalies_with_context.csv",
            "transaction_anomaly_product_context_top500.csv",
            "phase2c_decision_log.csv",
        ],
        "limitations": [
            "The user guide documents the financial meaning of SALES_VALUE and the customer price formulas; it does not provide COGS or full contribution-profit inputs.",
            "Causal panel repeated keys with conflicting exposure states require source-level explanation; no arbitrary resolution is applied.",
            "Transaction quantity threshold 10 remains a review threshold inherited from Phase 2B, not a statistical invalidity rule.",
            "Coupon table contains only three observed columns; semantic uniqueness cannot be proven beyond the observed tuple.",
            "No source rows are deleted, modified or automatically excluded.",
        ],
    }
    (out / "phase2c_semantic_summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(json.dumps({
        "causal_duplicate_groups": causal_counts,
        "anomaly_context": anomaly_summary,
        "coupon": coupon_summary,
        "output_files": len(list(out.glob("*.csv"))) + 1,
    }, indent=2))
    con.close()


if __name__ == "__main__":
    main()
