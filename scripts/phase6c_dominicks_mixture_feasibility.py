from __future__ import annotations
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
from scripts.phase6b_dominicks_source_audit import (
    CATEGORIES, download, read_csv_archive, load_store_zones,
    prepare_category, build_zone_diagnostics,
)

CORE_CATEGORIES = ("ana", "cer", "sna", "sdr")
TOP_K = (4, 6, 8, 10, 12, 16, 20)
MINIMUM_COMPLETE_ROWS_SCREEN = 200


def movement_price_missingness(frame: pd.DataFrame) -> dict:
    required = {"week", "move", "price", "qu", "ok"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError("Missing movement fields for price-missingness audit: " + ", ".join(sorted(missing)))
    data = frame.copy()
    for column in required:
        data[column] = pd.to_numeric(data[column], errors="coerce")
    data = data.loc[data["week"].between(121, 224) & data["ok"].eq(1)].copy()
    valid_price = data["price"].notna() & data["qu"].gt(0) & (data["price"] / data["qu"]).gt(0)
    valid_price &= np.isfinite(data["price"]) & np.isfinite(data["qu"])
    zero_move = data["move"].eq(0)
    positive_move = data["move"].gt(0)
    invalid_zero = int((zero_move & ~valid_price).sum())
    zero_count = int(zero_move.sum())
    invalid_positive = int((positive_move & ~valid_price).sum())
    positive_count = int(positive_move.sum())
    return {
        "ok_rows_in_study_window": int(len(data)),
        "zero_movement_rows": zero_count,
        "zero_movement_rows_with_valid_price": int((zero_move & valid_price).sum()),
        "zero_movement_rows_without_valid_price": invalid_zero,
        "zero_movement_without_price_share": float(invalid_zero / zero_count) if zero_count else None,
        "positive_movement_rows": positive_count,
        "positive_movement_rows_with_valid_price": int((positive_move & valid_price).sum()),
        "positive_movement_rows_without_valid_price": invalid_positive,
        "positive_movement_without_price_share": float(invalid_positive / positive_count) if positive_count else None,
        "missing_or_invalid_price_rows_equal_zero_movement_rows": invalid_zero == zero_count and invalid_positive == 0,
        "interpretation": "Price is observed primarily when units move. A store-week-UPC price vector restricted to observed prices is selected on product sales; absent price values cannot automatically be treated as missing at random or imputed as posted prices.",
    }


def demean_zone_week_upc_log_prices(frame: pd.DataFrame) -> pd.DataFrame:
    required = {"zone", "week", "upc", "log_unit_price"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError("Missing fields for zone-week-UPC price demeaning: " + ", ".join(sorted(missing)))
    result = frame.copy()
    means = result.groupby(["zone", "week", "upc"], observed=True)["log_unit_price"].transform("mean")
    result["demeaned_log_unit_price"] = result["log_unit_price"] - means
    return result


def coordinate_screen(valid: pd.DataFrame, activity: pd.DataFrame,
                      store_activity: pd.DataFrame, eligible_upcs: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    coordinate_rows = []
    store_week_rows = []
    zone_summaries = []
    minimum_r = next(r for r in range(1, 64) if (2 ** r) - 1 >= 3 * r + 1)
    for zone in sorted(int(x) for x in eligible_upcs["zone"].dropna().unique()):
        zone_activity = activity.loc[activity["zone"].eq(zone), ["zone", "store", "week"]].drop_duplicates()
        zone_eligible_stores = store_activity.loc[
            store_activity["zone"].eq(zone) & store_activity["mixture_store_eligible"],
            ["zone", "store"]
        ].drop_duplicates()
        store_week_keys = zone_activity.merge(
            zone_eligible_stores, on=["zone", "store"], how="inner", validate="many_to_one"
        )[["store", "week"]].drop_duplicates().sort_values(["store", "week"])
        if store_week_keys.empty:
            continue
        zone_upcs = eligible_upcs.loc[eligible_upcs["zone"].eq(zone)].copy()
        zone_upcs["upc"] = zone_upcs["upc"].astype(str)
        candidates = sorted(zone_upcs["upc"].unique())
        zvalid = valid.loc[
            valid["zone"].eq(zone) & valid["upc"].astype(str).isin(candidates),
            ["store", "week", "upc", "log_unit_price"]
        ].copy()
        zvalid["upc"] = zvalid["upc"].astype(str)
        zvalid = demean_zone_week_upc_log_prices(zvalid.assign(zone=zone))
        if zvalid.duplicated(["store", "week", "upc"]).any():
            raise ValueError(f"Duplicate store-week-UPC price coordinates in zone {zone}")
        matrix = zvalid.pivot(index=["store", "week"], columns="upc", values="demeaned_log_unit_price")
        full_index = pd.MultiIndex.from_frame(store_week_keys, names=["store", "week"])
        matrix = matrix.reindex(index=full_index, columns=candidates)
        coord_meta = zone_upcs.set_index("upc")["qualifying_zone_weeks"].to_dict()
        coverage = matrix.notna().mean(axis=0)
        observed = matrix.notna().sum(axis=0)
        ranks = pd.DataFrame({
            "upc": coverage.index.astype(str),
            "observed_store_weeks": observed.values.astype(int),
            "eligible_store_weeks": int(len(matrix)),
            "price_coordinate_coverage": coverage.values.astype(float),
            "qualifying_zone_weeks_with_gt3pct_spread": [int(coord_meta.get(str(u), 0)) for u in coverage.index],
        }).sort_values(
            ["price_coordinate_coverage", "qualifying_zone_weeks_with_gt3pct_spread", "upc"],
            ascending=[False, False, True]
        ).reset_index(drop=True)
        for row in ranks.itertuples(index=False):
            coordinate_rows.append({
                "zone": zone,
                "upc": str(row.upc),
                "observed_store_weeks": int(row.observed_store_weeks),
                "eligible_store_weeks": int(row.eligible_store_weeks),
                "price_coordinate_coverage": float(row.price_coordinate_coverage),
                "qualifying_zone_weeks_with_gt3pct_spread": int(row.qualifying_zone_weeks_with_gt3pct_spread),
            })
        selected = ranks["upc"].astype(str).tolist()
        observed_coordinate_count = matrix.reindex(columns=selected).notna().sum(axis=1)
        for (store, week), nobs in observed_coordinate_count.items():
            store_week_rows.append({
                "zone": zone, "store": int(store), "week": int(week),
                "eligible_price_coordinates": int(len(selected)),
                "observed_price_coordinates": int(nobs),
                "observed_coordinate_share": float(nobs / len(selected)) if len(selected) else 0.0,
            })
        topk_summary = {}
        for k in TOP_K:
            if len(selected) < k:
                topk_summary[str(k)] = {
                    "coordinates_available": int(len(selected)),
                    "complete_store_weeks": 0,
                    "complete_store_week_share": 0.0,
                    "stores_represented": 0,
                    "weeks_represented": 0,
                }
                continue
            chosen = selected[:k]
            subset = matrix.reindex(columns=chosen)
            complete = subset.notna().all(axis=1)
            selected_rows = subset.loc[complete]
            topk_summary[str(k)] = {
                "coordinates_available": int(len(selected)),
                "selected_upcs": chosen,
                "complete_store_weeks": int(complete.sum()),
                "complete_store_week_share": float(complete.mean()) if len(complete) else 0.0,
                "stores_represented": int(selected_rows.index.get_level_values("store").nunique()),
                "weeks_represented": int(selected_rows.index.get_level_values("week").nunique()),
            }
            if k in (4, 8) and len(selected_rows) >= 3:
                corr = selected_rows.corr().to_numpy(dtype=float)
                off_diag = np.abs(corr[np.triu_indices_from(corr, k=1)])
                off_diag = off_diag[np.isfinite(off_diag)]
                topk_summary[str(k)]["unconditional_pairwise_abs_correlation_median"] = (
                    float(np.median(off_diag)) if len(off_diag) else None
                )
                topk_summary[str(k)]["unconditional_pairwise_abs_correlation_p90"] = (
                    float(np.quantile(off_diag, .9)) if len(off_diag) else None
                )
                topk_summary[str(k)]["correlation_caveat"] = (
                    "Unconditional correlation is descriptive; it is not a test of conditional independence given latent regime."
                )
        top4 = topk_summary.get("4", {})
        zone_summaries.append({
            "zone": zone,
            "eligible_stores": int(zone_eligible_stores["store"].nunique()),
            "eligible_store_weeks": int(len(matrix)),
            "candidate_price_coordinates": int(len(selected)),
            "median_coordinate_coverage": float(ranks["price_coordinate_coverage"].median()) if len(ranks) else None,
            "p10_coordinate_coverage": float(ranks["price_coordinate_coverage"].quantile(.1)) if len(ranks) else None,
            "p90_coordinate_coverage": float(ranks["price_coordinate_coverage"].quantile(.9)) if len(ranks) else None,
            "store_weeks_with_at_least_4_observed_coordinates": int((observed_coordinate_count >= 4).sum()),
            "store_week_share_with_at_least_4_observed_coordinates": float((observed_coordinate_count >= 4).mean()) if len(matrix) else 0.0,
            "top_k_complete_case_support": topk_summary,
            "top4_internal_screen": (
                "sample_size_screen_met" if int(top4.get("complete_store_weeks", 0)) >= MINIMUM_COMPLETE_ROWS_SCREEN
                else "sample_size_screen_not_met"
            ),
        })
    coordinate_df = pd.DataFrame(coordinate_rows, columns=[
        "zone", "upc", "observed_store_weeks", "eligible_store_weeks",
        "price_coordinate_coverage", "qualifying_zone_weeks_with_gt3pct_spread"
    ])
    store_week_df = pd.DataFrame(store_week_rows, columns=[
        "zone", "store", "week", "eligible_price_coordinates",
        "observed_price_coordinates", "observed_coordinate_share"
    ])
    result = {
        "mixture_components": 3,
        "necessary_coordinate_count_screen": {
            "inequality": "2^r - 1 >= m*r + 1",
            "m": 3,
            "minimum_r_satisfying_inequality": int(minimum_r),
            "warning": "This inequality is a necessary screening condition cited in the 2018 recovery paper; it is not sufficient for identification of the three-component, independent-but-not-identically-distributed model."
        },
        "minimum_complete_case_rows_screen": MINIMUM_COMPLETE_ROWS_SCREEN,
        "zones": zone_summaries,
    }
    return coordinate_df, store_week_df, result


def run(raw_dir: Path, zones_path: Path, out: Path) -> dict:
    raw_dir.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    zones = load_store_zones(zones_path)
    categories = {}
    coordinate_frames = []
    store_week_frames = []
    raw_files = []
    for code in CORE_CATEGORIES:
        meta = CATEGORIES[code]
        movement_zip = raw_dir / f"w{code}.zip"
        upc_csv = raw_dir / f"upc{code}.csv"
        movement_hash = download(meta["movement_url"], movement_zip)
        upc_hash = download(meta["upc_url"], upc_csv)
        movement = read_csv_archive(movement_zip)
        missingness = movement_price_missingness(movement)
        valid, activity, diagnostics = prepare_category(movement, zones)
        if diagnostics["duplicate_store_upc_week_rows"]:
            raise ValueError(f"{code}: duplicate STORE×UPC×WEEK keys prevent mixture-coordinate construction")
        if not len(valid):
            raise ValueError(f"{code}: no valid price observations after Phase 6B rules")
        store_activity, eligible_upcs, matrix_support = build_zone_diagnostics(valid, activity)
        coordinates, store_weeks, mixture_support = coordinate_screen(
            valid, activity, store_activity, eligible_upcs
        )
        coordinates.insert(0, "category", code)
        store_weeks.insert(0, "category", code)
        coordinate_frames.append(coordinates)
        store_week_frames.append(store_weeks)
        categories[code] = {
            "name": meta["name"],
            "movement_zip": {"bytes": movement_hash["bytes"], "sha256": movement_hash["sha256"]},
            "upc_csv": {"bytes": upc_hash["bytes"], "sha256": upc_hash["sha256"]},
            "phase6b_movement_diagnostics": diagnostics,
            "price_missingness_by_movement": missingness,
            "phase6b_eligible_stores": int(store_activity["mixture_store_eligible"].sum()),
            "phase6b_eligible_zone_upc_coordinates": int(len(eligible_upcs)),
            "mixture_coordinate_support": mixture_support,
            "phase6b_zone_price_matrix_support": matrix_support.to_dict(orient="records"),
        }
        raw_files.extend([
            {"path": str(movement_zip), "key": f"raw/dominicks/phase6c/{movement_zip.name}", "bytes": movement_hash["bytes"]},
            {"path": str(upc_csv), "key": f"raw/dominicks/phase6c/{upc_csv.name}", "bytes": upc_hash["bytes"]},
        ])
        del movement, valid, activity, store_activity, eligible_upcs, matrix_support
    coordinate_summary = pd.concat(coordinate_frames, ignore_index=True)
    store_week_support = pd.concat(store_week_frames, ignore_index=True)
    coord_path = out / "phase6c_zone_upc_coordinate_coverage.csv"
    store_week_path = out / "phase6c_store_week_observed_coordinate_support.csv"
    coordinate_summary.to_csv(coord_path, index=False)
    store_week_support.to_csv(store_week_path, index=False)
    zones_all = [z for cat in categories.values() for z in cat["mixture_coordinate_support"]["zones"]]
    complete_zones = sum(
        1 for z in zones_all
        if int(z["top_k_complete_case_support"].get("4", {}).get("complete_store_weeks", 0)) >= MINIMUM_COMPLETE_ROWS_SCREEN
    )
    result = {
        "phase": "6C",
        "version": "1.0.0",
        "objective": "Assess whether the official Dominick's Study 1 price panel can support a three-component nonparametric mixture reconstruction without imputing missing prices.",
        "time_window": {"start_date": "1992-01-01", "end_date": "1993-12-31", "first_week": 121, "last_week": 224},
        "method": {
            "reference": "Abrams, Gui and Hortaçsu (2018), Finding Exogenous Variation in Data; Benaglia, Chauveau and Hunter (2009), npEM.",
            "observation": "Within each store zone and week, each store has a vector of UPC demeaned log prices: log(unit price) minus the zone-week-UPC mean log price.",
            "components": ["EDLP", "Control", "Hi-Lo"],
            "ordering_rule": "Order fitted component mean sums of demeaned log prices from lowest to highest as EDLP, Control, Hi-Lo.",
            "coordinate_screen": "Only Phase 6B zone×UPC price coordinates with >3% cross-store spread in at least one week are eligible. Coordinates are ranked by observed price coverage; complete-case support is reported for top 4, 6, 8, 10, 12, 16 and 20 coordinates.",
            "no_imputation": True,
        },
        "categories": categories,
        "overall_screen": {
            "category_zone_combinations": int(len(zones_all)),
            "category_zone_combinations_with_top4_complete_case_rows_at_least_200": int(complete_zones),
            "price_observation_missingness_is_outcome_related": True,
            "missingness_evidence": "Phase 6B showed nonpositive/missing unit-price rows coincide with zero-movement rows after OK filtering for all audited categories.",
            "interpretation": "Complete-case support is a feasibility diagnostic only. Conditioning on observed prices requires purchase activity for a UPC and can select on an outcome affected by price. A complete-case mixture may therefore misrepresent the latent allocation and must not be treated as unbiased.",
        },
        "identification_risks": [
            "Three-component nonparametric mixtures with independent but non-identically distributed coordinates lack established sufficient identification conditions in the cited Dominick's application.",
            "The mixture approach assumes UPC demeaned-price coordinates are conditionally independent given the latent store-week pricing regime; this is substantive and unverified.",
            "Prices are unavailable when a product has zero observed movement. Missingness is therefore not plausibly independent of the latent pricing regime or consumer demand.",
            "Complete-case selection on top UPCs can condition on positive purchases and alter the store-week population.",
            "The Phase 6B zone support matrix had no fully complete store-week vectors across all eligible UPCs.",
            "Recovered mixture labels are inferred regimes, not original randomized assignment records."
        ],
        "decision": "Do not fit or publish treatment labels from this phase. Complete-case support and outcome-related missingness must be reviewed; an observation model or independent posted-price source may be needed before mixture estimation.",
        "gates": {
            "mixture_estimation_approved": False,
            "treatment_regime_reconstruction_approved": False,
            "causal_price_effect_estimation_approved": False,
            "original_assignment_roster_verified": False,
            "exact_experiment_weeks_verified": False
        },
        "outputs": [
            "phase6c_mixture_feasibility.json",
            "phase6c_zone_upc_coordinate_coverage.csv",
            "phase6c_store_week_observed_coordinate_support.csv"
        ],
        "raw_files_private": raw_files,
    }
    (out / "phase6c_mixture_feasibility.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw/phase6c"))
    parser.add_argument("--store-zones", type=Path, default=Path("data/reference/dominicks_store_zones.csv"))
    parser.add_argument("--output-dir", type=Path, default=Path("reports/phase6c"))
    args = parser.parse_args()
    result = run(args.raw_dir, args.store_zones, args.output_dir)
    print(json.dumps({
        "phase": result["phase"],
        "categories": {
            code: {
                "eligible_coordinates": value["phase6b_eligible_zone_upc_coordinates"],
                "zone_screens": value["mixture_coordinate_support"]["zones"]
            } for code, value in result["categories"].items()
        },
        "overall_screen": result["overall_screen"],
        "gates": result["gates"]
    }, indent=2))


if __name__ == "__main__":
    main()
