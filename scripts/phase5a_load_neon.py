from __future__ import annotations
import json
import os
from pathlib import Path
import argparse
import psycopg
from psycopg import sql
import pyarrow.parquet as pq

TABLES = {
    "household_product_store_day_panel": {
        "path": "household_product_store_day_panel.parquet",
        "columns": [
            ("household_key", "TEXT"), ("product_id", "TEXT"), ("store_id", "TEXT"), ("day_index", "BIGINT"),
            ("source_transaction_rows", "BIGINT"), ("quantity_units_within_product", "DOUBLE PRECISION"),
            ("retailer_receipts", "DOUBLE PRECISION"), ("eligible_quantity_units", "DOUBLE PRECISION"),
            ("price_candidate_quantity", "DOUBLE PRECISION"), ("loyalty_card_price_candidate_weighted", "DOUBLE PRECISION"),
            ("non_loyalty_card_price_candidate_weighted", "DOUBLE PRECISION"), ("price_candidate_rows", "BIGINT"),
            ("negative_price_rows", "BIGINT"), ("zero_price_rows", "BIGINT"),
            ("price_semantics_status", "TEXT"), ("within_product_only", "BOOLEAN"),
            ("promotion_exposure_join_approved", "BOOLEAN")
        ],
        "keys": ["household_key", "product_id", "store_id", "day_index"]
    },
    "product_store_day_panel": {
        "path": "product_store_day_panel.parquet",
        "columns": [
            ("product_id", "TEXT"), ("store_id", "TEXT"), ("day_index", "BIGINT"),
            ("source_transaction_rows", "BIGINT"), ("purchasing_households", "BIGINT"),
            ("quantity_units_within_product", "DOUBLE PRECISION"), ("retailer_receipts", "DOUBLE PRECISION"),
            ("loyalty_card_price_candidate_weighted", "DOUBLE PRECISION"),
            ("non_loyalty_card_price_candidate_weighted", "DOUBLE PRECISION"),
            ("price_semantics_status", "TEXT"), ("promotion_exposure_join_approved", "BOOLEAN")
        ],
        "keys": ["product_id", "store_id", "day_index"]
    }
}

def create_schema(conn):
    with conn.cursor() as cur:
        cur.execute("CREATE SCHEMA IF NOT EXISTS profitmath")
        for table, spec in TABLES.items():
            defs = [sql.SQL("{} {}").format(sql.Identifier(name), sql.SQL(dtype)) for name, dtype in spec["columns"]]
            defs.append(sql.SQL("PRIMARY KEY ({})").format(sql.SQL(", ").join(map(sql.Identifier, spec["keys"]))))
            cur.execute(sql.SQL("CREATE TABLE IF NOT EXISTS profitmath.{} ({})").format(
                sql.Identifier(table), sql.SQL(", ").join(defs)))
        cur.execute("""CREATE TABLE IF NOT EXISTS profitmath.phase_run_metadata (
            phase TEXT NOT NULL,
            github_run_id TEXT NOT NULL,
            github_run_number TEXT,
            git_commit_sha TEXT,
            contract_version TEXT,
            validation_status TEXT NOT NULL,
            source_input_sha256 TEXT,
            audit_summary JSONB NOT NULL,
            panel_row_counts JSONB NOT NULL,
            completed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (phase, github_run_id)
        )""")

def load_panel(conn, table, spec, parquet_path):
    parquet = pq.ParquetFile(parquet_path)
    expected = [name for name, _ in spec["columns"]]
    actual = parquet.schema_arrow.names
    missing = sorted(set(expected) - set(actual))
    if missing:
        raise ValueError(f"{table} Parquet missing columns: {missing}")
    stage = "stage_" + table
    with conn.cursor() as cur:
        cur.execute(sql.SQL("CREATE TEMP TABLE {} (LIKE profitmath.{} INCLUDING DEFAULTS INCLUDING CONSTRAINTS) ON COMMIT DROP").format(
            sql.Identifier(stage), sql.Identifier(table)))
        copy_stmt = sql.SQL("COPY {} ({}) FROM STDIN").format(
            sql.Identifier(stage), sql.SQL(", ").join(map(sql.Identifier, expected)))
        with cur.copy(copy_stmt) as copy:
            for batch in parquet.iter_batches(batch_size=10000, columns=expected):
                for record in batch.to_pylist():
                    copy.write_row(tuple(record.get(name) for name in expected))
        staged_count = cur.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(stage))).fetchone()[0]
        duplicate_sql = sql.SQL("SELECT count(*) FROM (SELECT {} FROM {} GROUP BY {} HAVING count(*)>1) d").format(
            sql.SQL(", ").join(map(sql.Identifier, spec["keys"])), sql.Identifier(stage),
            sql.SQL(", ").join(map(sql.Identifier, spec["keys"])))
        duplicate_count = cur.execute(duplicate_sql).fetchone()[0]
        if duplicate_count:
            raise RuntimeError(f"{table} staging contains {duplicate_count} duplicate keys")
        cur.execute(sql.SQL("TRUNCATE TABLE profitmath.{}").format(sql.Identifier(table)))
        cur.execute(sql.SQL("INSERT INTO profitmath.{} SELECT * FROM {}").format(
            sql.Identifier(table), sql.Identifier(stage)))
        target_count = cur.execute(sql.SQL("SELECT count(*) FROM profitmath.{}").format(sql.Identifier(table))).fetchone()[0]
        if target_count != staged_count:
            raise RuntimeError(f"{table} row count mismatch: staged={staged_count}, target={target_count}")
        return {"rows": int(target_count), "duplicate_key_groups": int(duplicate_count), "columns": expected}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", default="reports/phase5a")
    parser.add_argument("--audit", default="reports/phase5a/phase5a_price_semantics_audit.json")
    args = parser.parse_args()
    dsn = os.environ.get("NEON_DATABASE_URL")
    if not dsn:
        raise SystemExit("NEON_DATABASE_URL secret is required")
    root = Path(args.input_dir)
    audit = json.loads(Path(args.audit).read_text(encoding="utf-8"))
    run_id = os.environ.get("GITHUB_RUN_ID", "local")
    row_counts = {}
    with psycopg.connect(dsn) as conn:
        create_schema(conn)
        for table, spec in TABLES.items():
            row_counts[table] = load_panel(conn, table, spec, root / spec["path"])
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO profitmath.phase_run_metadata
                (phase, github_run_id, github_run_number, git_commit_sha, contract_version,
                 validation_status, source_input_sha256, audit_summary, panel_row_counts)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb)
                ON CONFLICT (phase, github_run_id) DO UPDATE SET
                  github_run_number=EXCLUDED.github_run_number,
                  git_commit_sha=EXCLUDED.git_commit_sha,
                  contract_version=EXCLUDED.contract_version,
                  validation_status=EXCLUDED.validation_status,
                  source_input_sha256=EXCLUDED.source_input_sha256,
                  audit_summary=EXCLUDED.audit_summary,
                  panel_row_counts=EXCLUDED.panel_row_counts,
                  completed_at=now()""",
                ("5A", run_id, os.environ.get("GITHUB_RUN_NUMBER"), os.environ.get("GITHUB_SHA"),
                 audit.get("contract_version"), "passed", audit.get("input_sha256"),
                 json.dumps(audit, allow_nan=False), json.dumps(row_counts, allow_nan=False)))
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            for table, spec in TABLES.items():
                cur.execute(sql.SQL("SELECT count(*) FROM profitmath.{}").format(sql.Identifier(table)))
                actual = cur.fetchone()[0]
                if actual != row_counts[table]["rows"]:
                    raise RuntimeError(f"Independent verification failed for {table}")
                cur.execute(sql.SQL("SELECT count(*) FROM (SELECT {} FROM profitmath.{} GROUP BY {} HAVING count(*)>1) d").format(
                    sql.SQL(", ").join(map(sql.Identifier, spec["keys"])), sql.Identifier(table),
                    sql.SQL(", ").join(map(sql.Identifier, spec["keys"]))))
                if cur.fetchone()[0] != 0:
                    raise RuntimeError(f"Unique key verification failed for {table}")
            cur.execute("SELECT validation_status, github_run_id FROM profitmath.phase_run_metadata WHERE phase='5A' AND github_run_id=%s", (run_id,))
            metadata = cur.fetchone()
            if not metadata or metadata[0] != "passed":
                raise RuntimeError("Phase run metadata verification failed")
    print(json.dumps({"phase": "5A", "github_run_id": run_id, "validation_status": "passed",
                      "postgres_tables": row_counts, "metadata_verified": True}, indent=2))

if __name__ == "__main__":
    main()
