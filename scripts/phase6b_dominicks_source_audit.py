from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
import requests

START_WEEK_DATE = date(1989, 9, 14)
ANALYSIS_START = date(1992, 1, 1)
ANALYSIS_END = date(1993, 12, 31)
CATEGORIES = {
    "ana": {
        "name": "Analgesics",
        "movement_url": "https://www.chicagobooth.edu/research/kilts/research-data/-/media/enterprise/centers/kilts/datasets/dominicks-dataset/movement_csv-files/wana_csv.zip",
        "upc_url": "https://www.chicagobooth.edu/research/kilts/research-data/-/media/enterprise/centers/kilts/datasets/dominicks-dataset/upc_csv-files/upcana.csv",
    },
    "cer": {
        "name": "Cereals",
        "movement_url": "https://www.chicagobooth.edu/research/kilts/research-data/-/media/enterprise/centers/kilts/datasets/dominicks-dataset/movement_csv-files/wcer.zip",
        "upc_url": "https://www.chicagobooth.edu/research/kilts/research-data/-/media/enterprise/centers/kilts/datasets/dominicks-dataset/upc_csv-files/upccer.csv",
    },
    "sna": {
        "name": "Snack Crackers",
        "movement_url": "https://www.chicagobooth.edu/research/kilts/research-data/-/media/enterprise/centers/kilts/datasets/dominicks-dataset/movement_csv-files/wsna.zip",
        "upc_url": "https://www.chicagobooth.edu/research/kilts/research-data/-/media/enterprise/centers/kilts/datasets/dominicks-dataset/upc_csv-files/upcsna.csv",
    },
    "sdr": {
        "name": "Soft Drinks",
        "movement_url": "https://www.chicagobooth.edu/research/kilts/research-data/-/media/enterprise/centers/kilts/datasets/dominicks-dataset/movement_csv-files/wsdr.zip",
        "upc_url": "https://www.chicagobooth.edu/research/kilts/research-data/-/media/enterprise/centers/kilts/datasets/dominicks-dataset/upc_csv-files/upcsdr.csv",
    },
    "tpa": {
        "name": "Toothpastes",
        "movement_url": "https://www.chicagobooth.edu/research/kilts/research-data/-/media/enterprise/centers/kilts/datasets/dominicks-dataset/movement_csv-files/wtpa.zip",
        "upc_url": "https://www.chicagobooth.edu/research/kilts/research-data/-/media/enterprise/centers/kilts/datasets/dominicks-dataset/upc_csv-files/upctpa.csv",
    },
}


def digest_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def download(url: str, target: Path) -> dict:
    response = requests.get(url, timeout=(30, 180), headers={"User-Agent": "PROFITMATH-AI research replication"})
    response.raise_for_status()
    payload = response.content
    if len(payload) < 100:
        raise ValueError(f"Download from {url} is unexpectedly small")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    return {"url": url, "bytes": len(payload), "sha256": digest_bytes(payload)}


def normalize_columns(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    result.columns = [str(name).strip().lower() for name in result.columns]
    aliases = {"qty": "qu", "quantity": "qu", "upc_code": "upc", "week_no": "week"}
    result = result.rename(columns={key: value for key, value in aliases.items() if key in result.columns and value not in result.columns})
    return result


def read_csv_archive(path: Path) -> pd.DataFrame:
    with ZipFile(path) as archive:
        candidates = [name for name in archive.namelist() if name.lower().endswith(".csv") and not name.endswith("/")]
        if len(candidates) != 1:
            raise ValueError(f"Expected exactly one CSV in {path.name}; found {candidates[:8]}")
        with archive.open(candidates[0]) as stream:
            header = pd.read_csv(stream, nrows=0).columns
        upc_column = next((name for name in header if str(name).strip().lower() == "upc"), None)
        if upc_column is None:
            raise ValueError(f"{path.name}: movement CSV has no UPC field")
        with archive.open(candidates[0]) as stream:
            return normalize_columns(pd.read_csv(stream, dtype={upc_column: "string"}, low_memory=False))


def read_upc_file(path: Path) -> tuple[pd.DataFrame, dict]:
    frame = None
    selected_encoding = None
    decode_errors = {}
    for encoding in ["utf-8-sig", "cp1252", "latin-1"]:
        try:
            frame = pd.read_csv(path, dtype="string", low_memory=False, encoding=encoding)
            selected_encoding = encoding
            break
        except UnicodeDecodeError as error:
            decode_errors[encoding] = str(error)
    if frame is None:
        raise UnicodeError(f"{path.name}: unable to decode UPC file with supported CSV encodings")
    frame = normalize_columns(frame)
    if "upc" not in frame.columns:
        raise ValueError(f"{path.name}: UPC file has no UPC field")
    frame["upc"] = frame["upc"].astype("string").str.strip().str.replace(r"\\.0$", "", regex=True)
    diagnostics = {
        "rows": int(len(frame)),
        "unique_upcs": int(frame["upc"].nunique()),
        "duplicate_upc_rows": int(frame["upc"].duplicated(keep=False).sum()),
        "columns": list(frame.columns),
        "encoding": selected_encoding,
        "utf8_decode_required_fallback": selected_encoding != "utf-8-sig",
        "decode_errors": decode_errors,
    }
    return frame, diagnostics


def load_store_zones(path: Path) -> pd.DataFrame:
    zones = pd.read_csv(path, dtype={"store": "string"})
    zones.columns = [str(name).strip().lower() for name in zones.columns]
    if not {"store", "zone"}.issubset(zones.columns):
        raise ValueError("Store-zone reference must contain store and zone columns")
    zones["store"] = pd.to_numeric(zones["store"], errors="coerce").astype("Int64")
    zones["zone"] = pd.to_numeric(zones["zone"], errors="coerce").astype("Int64")
    if zones["store"].isna().any() or zones["store"].duplicated().any():
        raise ValueError("Store-zone reference has missing or duplicated store identifiers")
    return zones


def require_fields(frame: pd.DataFrame, category: str) -> None:
    required = {"store", "upc", "week", "move", "price", "qu", "profit", "sale", "ok"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"{category}: missing movement fields {missing}")


def prepare_category(frame: pd.DataFrame, zones: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    require_fields(frame, "movement")
    data = frame.copy()
    for column in ["store", "week", "move", "price", "qu", "profit", "ok"]:
        data[column] = pd.to_numeric(data[column], errors="coerce")
    data["upc"] = data["upc"].astype("string").str.strip().str.replace(r"\\.0$", "", regex=True)
    data["week"] = data["week"].round().astype("Int64")
    data["week_start"] = data["week"].map(
        lambda value: START_WEEK_DATE + timedelta(days=7 * (int(value) - 1)) if pd.notna(value) else pd.NaT
    )
    data = data.loc[data["week_start"].between(ANALYSIS_START, ANALYSIS_END)].copy()
    period_rows = int(len(data))
    ok_counts = data["ok"].value_counts(dropna=False).to_dict()
    data = data.loc[data["ok"].eq(1)].copy()
    valid_ok_rows = int(len(data))
    data = data.merge(zones, on="store", how="left", validate="many_to_one")
    data["unit_price"] = data["price"] / data["qu"]
    data["valid_price"] = (
        data["unit_price"].notna()
        & np.isfinite(data["unit_price"])
        & data["unit_price"].gt(0)
        & data["qu"].gt(0)
    )
    data["valid_movement"] = data["move"].notna() & np.isfinite(data["move"]) & data["move"].ge(0)
    key_duplicates = int(data.duplicated(["store", "upc", "week"], keep=False).sum())
    activity = data.loc[data["valid_movement"] & data["zone"].notna(), ["zone", "store", "week", "move"]].copy()
    valid = data.loc[data["valid_price"] & data["valid_movement"] & data["zone"].notna()].copy()
    valid["log_unit_price"] = np.log(valid["unit_price"])
    valid["sales_dollars"] = valid["price"] * valid["move"] / valid["qu"]
    valid["gross_profit_dollars"] = valid["sales_dollars"] * valid["profit"] / 100.0
    diagnostics = {
        "period_rows_before_ok_filter": period_rows,
        "ok_flag_counts_including_missing": {str(key): int(value) for key, value in ok_counts.items()},
        "ok_valid_rows": valid_ok_rows,
        "ok_excluded_rows": period_rows - valid_ok_rows,
        "valid_price_movement_zone_rows": int(len(valid)),
        "stores_in_period": int(data["store"].nunique()),
        "stores_with_zone_mapping": int(data.loc[data["zone"].notna(), "store"].nunique()),
        "stores_without_zone_mapping": sorted(int(value) for value in data.loc[data["zone"].isna(), "store"].dropna().unique()),
        "zones_observed": sorted(int(value) for value in valid["zone"].dropna().unique()),
        "upcs": int(valid["upc"].nunique()),
        "weeks": int(valid["week"].nunique()),
        "first_week": int(valid["week"].min()) if len(valid) else None,
        "last_week": int(valid["week"].max()) if len(valid) else None,
        "duplicate_store_upc_week_rows": key_duplicates,
        "nonpositive_or_missing_unit_price_rows_after_ok": int((~data["valid_price"]).sum()),
        "negative_movement_rows_after_ok": int(data["move"].lt(0).sum()),
        "zero_movement_rows_after_ok": int(data["move"].eq(0).sum()),
        "missing_movement_rows_after_ok": int(data["move"].isna().sum()),
        "hex_price_field_present": "price_hex" in data.columns,
        "hex_profit_field_present": "profit_hex" in data.columns,
    }
    return valid, activity, diagnostics


def build_zone_diagnostics(valid: pd.DataFrame, activity: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    store_week = (
        activity.groupby(["zone", "store", "week"], observed=True)
        .agg(category_units=("move", "sum"), positive_movement_upcs=("move", lambda values: int(values.gt(0).sum())))
        .reset_index()
    )
    week_counts = activity.groupby("zone", observed=True)["week"].nunique().to_dict()
    active_store_weeks = store_week.loc[store_week["category_units"].gt(0)]
    store_activity = (
        active_store_weeks.groupby(["zone", "store"], observed=True)
        .agg(active_weeks=("week", "nunique"))
        .reset_index()
    )
    all_store_zones = activity[["zone", "store"]].drop_duplicates()
    store_activity = all_store_zones.merge(store_activity, on=["zone", "store"], how="left")
    store_activity["active_weeks"] = store_activity["active_weeks"].fillna(0).astype(int)
    store_activity["zone_weeks"] = store_activity["zone"].map(week_counts).astype(int)
    store_activity["inactive_share"] = 1.0 - store_activity["active_weeks"] / store_activity["zone_weeks"]
    store_activity["paper_activity_eligible"] = store_activity["inactive_share"].le(0.15)
    zone_sizes = store_activity.groupby("zone", observed=True)["store"].nunique()
    store_activity["paper_zone_eligible"] = store_activity["zone"].map(zone_sizes).gt(3)
    store_activity["mixture_store_eligible"] = store_activity["paper_activity_eligible"] & store_activity["paper_zone_eligible"]
    price_support = (
        valid.groupby(["zone", "week", "upc"], observed=True)
        .agg(
            stores_with_price=("store", "nunique"),
            min_unit_price=("unit_price", "min"),
            max_unit_price=("unit_price", "max"),
        )
        .reset_index()
    )
    price_support["between_store_price_spread"] = (
        price_support["max_unit_price"] / price_support["min_unit_price"] - 1.0
    )
    eligible_zones = set(int(value) for value in zone_sizes.index[zone_sizes.gt(3)])
    price_support = price_support.loc[price_support["zone"].isin(eligible_zones)].copy()
    price_support["paper_price_variation_eligible"] = (
        price_support["stores_with_price"].ge(2)
        & price_support["between_store_price_spread"].gt(0.03)
    )
    eligible_upcs = (
        price_support.loc[price_support["paper_price_variation_eligible"]]
        .groupby(["zone", "upc"], observed=True)
        .size()
        .rename("qualifying_zone_weeks")
        .reset_index()
    )
    eligible_store_weeks = store_week.merge(
        store_activity.loc[store_activity["mixture_store_eligible"], ["zone", "store"]],
        on=["zone", "store"],
        how="inner",
        validate="many_to_one",
    )
    zone_upc_counts = eligible_upcs.groupby("zone", observed=True)["upc"].nunique()
    eligible_store_weeks["eligible_upcs_in_zone"] = eligible_store_weeks["zone"].map(zone_upc_counts).fillna(0).astype(int)
    expected_cells = int(eligible_store_weeks["eligible_upcs_in_zone"].sum())
    eligible_keys = eligible_store_weeks[["zone", "store", "week"]].drop_duplicates()
    observed_cells_frame = valid.merge(
        eligible_upcs[["zone", "upc"]],
        on=["zone", "upc"],
        how="inner",
        validate="many_to_many",
    ).merge(eligible_keys, on=["zone", "store", "week"], how="inner", validate="many_to_one")
    observed_cells_frame = observed_cells_frame.drop_duplicates(["zone", "store", "week", "upc"])
    cell_counts = (
        observed_cells_frame.groupby(["zone", "store", "week"], observed=True)["upc"]
        .nunique()
        .rename("observed_price_coordinates")
        .reset_index()
    )
    cell_counts["expected_price_coordinates"] = cell_counts["zone"].map(zone_upc_counts).fillna(0).astype(int)
    cell_counts["complete_store_week"] = cell_counts["observed_price_coordinates"].eq(cell_counts["expected_price_coordinates"])
    zone_expected = eligible_store_weeks.groupby("zone", observed=True).agg(
        eligible_store_weeks=("week", "size"),
        eligible_upcs=("eligible_upcs_in_zone", "first"),
    ).reset_index()
    zone_observed = observed_cells_frame.groupby("zone", observed=True).size().rename("observed_cells").reset_index()
    zone_complete = cell_counts.groupby("zone", observed=True).agg(
        complete_store_weeks=("complete_store_week", "sum"),
    ).reset_index()
    matrix_support = zone_expected.merge(zone_observed, on="zone", how="left").merge(zone_complete, on="zone", how="left")
    matrix_support["observed_cells"] = matrix_support["observed_cells"].fillna(0).astype(int)
    matrix_support["expected_cells"] = matrix_support["eligible_store_weeks"] * matrix_support["eligible_upcs"]
    share = np.where(
        matrix_support["expected_cells"].gt(0),
        matrix_support["observed_cells"] / matrix_support["expected_cells"],
        None,
    )
    matrix_support["observed_cell_share"] = pd.Series(share, dtype="object")
    matrix_support["complete_store_weeks"] = matrix_support["complete_store_weeks"].fillna(0).astype(int)
    return store_activity, eligible_upcs, matrix_support


def run(raw_dir: Path, reference_path: Path, output_dir: Path) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    zones = load_store_zones(reference_path)
    category_reports = {}
    zone_rows = []
    upc_rows = []
    raw_uploads = []
    for code, metadata in CATEGORIES.items():
        movement_zip = raw_dir / f"w{code}.zip"
        upc_csv = raw_dir / f"upc{code}.csv"
        movement_download = download(metadata["movement_url"], movement_zip)
        upc_download = download(metadata["upc_url"], upc_csv)
        movement = read_csv_archive(movement_zip)
        upc_master, upc_diagnostics = read_upc_file(upc_csv)
        movement, activity, diagnostics = prepare_category(movement, zones)
        movement_upcs = set(movement["upc"].dropna().astype(str))
        master_upcs = set(upc_master["upc"].dropna().astype(str))
        diagnostics["upc_master_unmatched_movement_upcs"] = int(len(movement_upcs - master_upcs))
        diagnostics["upc_master_movement_upc_coverage"] = (
            float(len(movement_upcs & master_upcs) / len(movement_upcs)) if movement_upcs else None
        )
        store_activity, eligible_upcs, matrix_support = build_zone_diagnostics(movement, activity)
        category_name = metadata["name"]
        zone_rows.append(
            store_activity.assign(category=code).groupby(["category", "zone"], observed=True)
            .agg(
                stores_observed=("store", "nunique"),
                eligible_stores=("mixture_store_eligible", "sum"),
                median_inactive_share=("inactive_share", "median"),
                zone_weeks=("zone_weeks", "max"),
            )
            .reset_index()
        )
        upc_rows.append(eligible_upcs.assign(category=code))
        category_reports[code] = {
            "name": category_name,
            "movement_download": movement_download,
            "upc_download": upc_download,
            "movement_file": diagnostics,
            "upc_master_file": upc_diagnostics,
            "store_activity": {
                "stores_evaluated": int(len(store_activity)),
                "stores_meeting_15pct_activity_rule": int(store_activity["paper_activity_eligible"].sum()),
                "stores_in_zones_with_more_than_three_stores": int(store_activity["paper_zone_eligible"].sum()),
                "stores_eligible_after_both_rules": int(store_activity["mixture_store_eligible"].sum()),
            },
            "price_support": {
                "zone_upc_pairs_with_more_than_3pct_spread_in_any_week": int(len(eligible_upcs)),
                "zones_with_eligible_upcs": sorted(int(value) for value in eligible_upcs["zone"].unique()),
                "store_week_matrix_support": matrix_support.to_dict(orient="records"),
            },
        }
        raw_uploads.extend(
            [
                {"file": movement_zip.name, "path": str(movement_zip), "sha256": movement_download["sha256"], "bytes": movement_download["bytes"]},
                {"file": upc_csv.name, "path": str(upc_csv), "sha256": upc_download["sha256"], "bytes": upc_download["bytes"]},
            ]
        )
        del movement, activity, upc_master, store_activity, eligible_upcs, matrix_support
    zone_summary = pd.concat(zone_rows, ignore_index=True) if zone_rows else pd.DataFrame()
    upc_summary = pd.concat(upc_rows, ignore_index=True) if upc_rows else pd.DataFrame()
    zone_summary.to_csv(output_dir / "phase6b_zone_activity_summary.csv", index=False)
    upc_summary.to_csv(output_dir / "phase6b_eligible_upc_zone_support.csv", index=False)
    summary = {
        "phase": "6B",
        "version": "1.0.0",
        "status": "source_acquisition_and_support_audit",
        "time_window": {
            "start_date": ANALYSIS_START.isoformat(),
            "end_date": ANALYSIS_END.isoformat(),
            "week_one_start_date": START_WEEK_DATE.isoformat(),
            "week_number_rule": "week_start = 1989-09-14 + 7 * (WEEK - 1) days",
        },
        "method_reference": "Abrams, Gui and Hortaçsu (2018), arXiv:1704.07787, Dominick's Study 1 recovery",
        "store_zone_reference": {
            "path": str(reference_path),
            "mapped_stores": int(zones["zone"].notna().sum()),
            "stores_with_unknown_zone": sorted(int(value) for value in zones.loc[zones["zone"].isna(), "store"].dropna().unique()),
            "zone_count": int(zones["zone"].nunique()),
        },
        "categories": category_reports,
        "derived_audit_files": {
            "zone_activity_summary": "phase6b_zone_activity_summary.csv",
            "eligible_upc_zone_support": "phase6b_eligible_upc_zone_support.csv",
        },
        "raw_inputs": [
            {key: value for key, value in item.items() if key != "path"}
            for item in raw_uploads
        ],
        "assignment_recovery": {
            "original_assignment_file_found": False,
            "mixture_reconstruction_started": False,
            "causal_price_effect_estimation_approved": False,
            "interpretation": "Phase 6B verifies acquisition, schema, price support and eligibility only. No treatment labels or causal estimates are produced.",
        },
        "data_handling": {
            "raw_files_committed_to_repository": False,
            "raw_files_for_public_artifact": False,
            "raw_files_to_be_stored_in_private_b2": True,
        },
    }
    target = output_dir / "phase6b_dominicks_source_audit.json"
    target.write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw/phase6b"))
    parser.add_argument("--store-zones", type=Path, default=Path("data/reference/dominicks_store_zones.csv"))
    parser.add_argument("--output-dir", type=Path, default=Path("reports/phase6b"))
    args = parser.parse_args()
    result = run(args.raw_dir, args.store_zones, args.output_dir)
    print(json.dumps({
        "phase": result["phase"],
        "version": result["version"],
        "categories": {
            code: {
                "rows": item["movement_file"]["valid_price_movement_zone_rows"],
                "stores": item["movement_file"]["stores_with_zone_mapping"],
                "weeks": item["movement_file"]["weeks"],
                "upcs": item["movement_file"]["upcs"],
                "eligible_stores": item["store_activity"]["stores_eligible_after_both_rules"],
                "eligible_upc_zone_pairs": item["price_support"]["zone_upc_pairs_with_more_than_3pct_spread_in_any_week"],
            }
            for code, item in result["categories"].items()
        },
        "assignment_recovery_started": False,
        "causal_effect_estimated": False,
    }, indent=2))


if __name__ == "__main__":
    main()
