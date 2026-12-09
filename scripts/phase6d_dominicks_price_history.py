from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import median


FIRST_WEEK_START = date(1989, 9, 14)
LAST_WEEK = 399
PRE_WINDOW_WEEKS = 26
POST_WINDOW_WEEKS = 16
MIN_PRE_COVERAGE = 0.80
MIN_POST_COVERAGE = 0.80
MIN_STORES_FOR_RANKING = 10


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def parse_int(value: str | None, field: str, row_number: int) -> int:
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError) as error:
        raise ValueError(f"Invalid {field} at input row {row_number}: {value!r}") from error
    if not math.isfinite(number) or not number.is_integer():
        raise ValueError(f"Invalid {field} at input row {row_number}: {value!r}")
    return int(number)


def parse_positive_float(value: str | None) -> float | None:
    if value is None or not str(value).strip():
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number <= 0:
        return None
    return number


def quantile(values: list[float], probability: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def read_week_calendar(path: Path) -> dict[int, str]:
    rows = read_csv(path)
    required = {"week_no", "week_start"}
    if not rows or not required.issubset(rows[0]):
        raise ValueError(f"Week calendar must contain {sorted(required)}")
    calendar: dict[int, str] = {}
    for row_number, row in enumerate(rows, start=2):
        week = parse_int(row["week_no"], "week_no", row_number)
        if week in calendar:
            raise ValueError(f"Duplicate week {week} in calendar")
        calendar[week] = row["week_start"]
    expected = set(range(1, LAST_WEEK + 1))
    if set(calendar) != expected:
        raise ValueError("Week calendar must contain every week from 1 through 399 exactly once")
    return calendar


def read_zones(path: Path) -> dict[int, str]:
    rows = read_csv(path)
    if not rows or not {"store", "zone"}.issubset(rows[0]):
        raise ValueError("Store-zone reference must contain store and zone columns")
    zones: dict[int, str] = {}
    for row_number, row in enumerate(rows, start=2):
        store = parse_int(row["store"], "store", row_number)
        zone = str(row["zone"]).strip()
        if not zone:
            continue
        if store in zones:
            raise ValueError(f"Duplicate store {store} in store-zone reference")
        zones[store] = zone
    return zones


def load_series(path: Path) -> tuple[dict[int, dict[int, dict[str, float]]], dict[str, int]]:
    rows = read_csv(path)
    required = {
        "store",
        "week_no",
        "median_relative_price_index",
        "unmarked_sale_relative_price_index",
    }
    if not rows or not required.issubset(rows[0]):
        raise ValueError(f"Store-week price index must contain {sorted(required)}")

    series: dict[int, dict[int, dict[str, float]]] = defaultdict(dict)
    diagnostics = {
        "input_rows": 0,
        "invalid_all_price_index_values": 0,
        "invalid_sale_blank_index_values": 0,
    }
    for row_number, row in enumerate(rows, start=2):
        diagnostics["input_rows"] += 1
        store = parse_int(row["store"], "store", row_number)
        week = parse_int(row["week_no"], "week_no", row_number)
        if not 1 <= week <= LAST_WEEK:
            raise ValueError(f"week_no outside 1..{LAST_WEEK} at row {row_number}: {week}")
        if week in series[store]:
            raise ValueError(f"Duplicate STORE × WEEK key at row {row_number}: {store}, {week}")

        all_value = parse_positive_float(row["median_relative_price_index"])
        sale_blank_value = parse_positive_float(row["unmarked_sale_relative_price_index"])
        if all_value is None:
            diagnostics["invalid_all_price_index_values"] += 1
        if sale_blank_value is None:
            diagnostics["invalid_sale_blank_index_values"] += 1

        values: dict[str, float] = {}
        if all_value is not None:
            values["all_valid_price_rows"] = all_value
        if sale_blank_value is not None:
            values["sale_blank_subset"] = sale_blank_value
        series[store][week] = values

    if not series:
        raise ValueError("No STORE × WEEK price-index rows were supplied")
    return dict(series), diagnostics


def longest_internal_gap(weeks: list[int]) -> int:
    if len(weeks) < 2:
        return 0
    observed = set(weeks)
    longest = current = 0
    for week in range(min(weeks), max(weeks) + 1):
        if week not in observed:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return longest


def scan_windows(
    series: dict[int, dict[int, dict[str, float]]],
    zones: dict[int, str],
    calendar: dict[int, str],
    pre_window: int = PRE_WINDOW_WEEKS,
    post_window: int = POST_WINDOW_WEEKS,
    min_pre_coverage: float = MIN_PRE_COVERAGE,
    min_post_coverage: float = MIN_POST_COVERAGE,
) -> tuple[list[dict], list[dict], list[dict]]:
    if pre_window < 2 or post_window < 2:
        raise ValueError("Pre and post windows must each contain at least two weeks")
    if not (0 < min_pre_coverage <= 1 and 0 < min_post_coverage <= 1):
        raise ValueError("Coverage thresholds must be in (0, 1]")

    min_pre = math.ceil(pre_window * min_pre_coverage)
    min_post = math.ceil(post_window * min_post_coverage)
    candidate_first = pre_window + 1
    candidate_last = LAST_WEEK - post_window + 1

    store_coverage: list[dict] = []
    store_windows: list[dict] = []
    summary_values: dict[tuple[str, int], list[float]] = defaultdict(list)
    for store in sorted(series):
        observed_store_weeks = sorted(series[store])
        for series_name in ("all_valid_price_rows", "sale_blank_subset"):
            values = {
                week: series[store][week][series_name]
                for week in observed_store_weeks
                if series_name in series[store][week]
            }
            valid_weeks = sorted(values)
            store_coverage.append({
                "store": store,
                "zone": zones.get(store, ""),
                "series": series_name,
                "calendar_weeks": LAST_WEEK,
                "observed_index_weeks": len(valid_weeks),
                "calendar_coverage_share": len(valid_weeks) / LAST_WEEK,
                "first_observed_week": min(valid_weeks) if valid_weeks else "",
                "last_observed_week": max(valid_weeks) if valid_weeks else "",
                "longest_internal_missing_gap_weeks": longest_internal_gap(valid_weeks),
            })

            for start_week in range(candidate_first, candidate_last + 1):
                pre_weeks = range(start_week - pre_window, start_week)
                post_weeks = range(start_week, start_week + post_window)
                pre_values = [values[week] for week in pre_weeks if week in values]
                post_values = [values[week] for week in post_weeks if week in values]
                if len(pre_values) < min_pre or len(post_values) < min_post:
                    continue
                pre_median = median(pre_values)
                post_median = median(post_values)
                if pre_median <= 0:
                    continue
                change_pct = (post_median / pre_median - 1.0) * 100.0
                record = {
                    "store": store,
                    "zone": zones.get(store, ""),
                    "series": series_name,
                    "candidate_start_week": start_week,
                    "candidate_start_date": calendar[start_week],
                    "pre_window_start_week": start_week - pre_window,
                    "pre_window_end_week": start_week - 1,
                    "post_window_start_week": start_week,
                    "post_window_end_week": start_week + post_window - 1,
                    "pre_observed_weeks": len(pre_values),
                    "post_observed_weeks": len(post_values),
                    "pre_coverage_share": len(pre_values) / pre_window,
                    "post_coverage_share": len(post_values) / post_window,
                    "pre_median_relative_price_index": pre_median,
                    "post_median_relative_price_index": post_median,
                    "descriptive_change_pct": change_pct,
                }
                store_windows.append(record)
                summary_values[(series_name, start_week)].append(change_pct)

    weekly_summary: list[dict] = []
    for (series_name, start_week), effects in sorted(summary_values.items()):
        positive = sum(value > 0 for value in effects)
        negative = sum(value < 0 for value in effects)
        weekly_summary.append({
            "series": series_name,
            "candidate_start_week": start_week,
            "candidate_start_date": calendar[start_week],
            "stores_meeting_window_coverage": len(effects),
            "median_store_change_pct": median(effects),
            "median_absolute_store_change_pct": median([abs(value) for value in effects]),
            "p10_store_change_pct": quantile(effects, 0.10),
            "p90_store_change_pct": quantile(effects, 0.90),
            "share_stores_increasing": positive / len(effects),
            "share_stores_decreasing": negative / len(effects),
        })

    return store_coverage, store_windows, weekly_summary


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def run(
    store_week_index: Path,
    week_decode: Path,
    store_zones: Path,
    output_dir: Path,
    pre_window: int = PRE_WINDOW_WEEKS,
    post_window: int = POST_WINDOW_WEEKS,
    min_pre_coverage: float = MIN_PRE_COVERAGE,
    min_post_coverage: float = MIN_POST_COVERAGE,
) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    calendar = read_week_calendar(week_decode)
    zones = read_zones(store_zones)
    series, input_diagnostics = load_series(store_week_index)
    coverage, windows, weekly_summary = scan_windows(
        series,
        zones,
        calendar,
        pre_window=pre_window,
        post_window=post_window,
        min_pre_coverage=min_pre_coverage,
        min_post_coverage=min_post_coverage,
    )

    coverage_path = output_dir / "phase6d_store_series_coverage.csv"
    windows_path = output_dir / "phase6d_store_candidate_change_windows.csv"
    summary_path = output_dir / "phase6d_candidate_week_summary.csv"
    write_csv(coverage_path, coverage)
    write_csv(windows_path, windows)
    write_csv(summary_path, weekly_summary)

    ranked = []
    for series_name in ("all_valid_price_rows", "sale_blank_subset"):
        series_ranked = [
            row for row in weekly_summary
            if row["series"] == series_name
            and row["stores_meeting_window_coverage"] >= MIN_STORES_FOR_RANKING
        ]
        series_ranked.sort(
            key=lambda row: (
                row["median_absolute_store_change_pct"],
                row["stores_meeting_window_coverage"],
            ),
            reverse=True,
        )
        ranked.extend(series_ranked[:5])
    report = {
        "phase": "6D",
        "version": "1.0.0",
        "status": "descriptive_price_history_change_window_screen",
        "source": {
            "upstream_phase": "6A",
            "input_file": store_week_index.name,
            "calendar_file": week_decode.name,
            "store_zone_reference": store_zones.name,
            "input_rows": input_diagnostics["input_rows"],
            "store_week_index_sha256": sha256_file(store_week_index),
            "week_decode_sha256": sha256_file(week_decode),
            "store_zone_reference_sha256": sha256_file(store_zones),
            "stores": len(series),
            "windows_use_observed_weeks_only": True,
            "missing_weeks_imputed": False,
            "raw_source_files_downloaded_for_reproducible_regeneration": True,
            "raw_source_files_attached_to_phase6d_artifact": False,
        },
        "scan_design": {
            "pre_window_weeks": pre_window,
            "post_window_weeks": post_window,
            "minimum_pre_observations": math.ceil(pre_window * min_pre_coverage),
            "minimum_post_observations": math.ceil(post_window * min_post_coverage),
            "minimum_pre_coverage_share": min_pre_coverage,
            "minimum_post_coverage_share": min_post_coverage,
            "candidate_start_week_first": pre_window + 1,
            "candidate_start_week_last": LAST_WEEK - post_window + 1,
            "candidate_start_weeks_scanned": LAST_WEEK - post_window + 1 - pre_window,
            "ranking_floor_stores": MIN_STORES_FOR_RANKING,
            "ranking_rule": "Descriptive triage ranked by median absolute store-level relative-price-index change; no p-values or inferential claims.",
        },
        "series_definitions": {
            "all_valid_price_rows": "Store-week median of each observed UPC price divided by that UPC-week cross-store median, using OK=1 and positive-price rows.",
            "sale_blank_subset": "Same relative-price calculation restricted to rows with blank SALE in the source. Blank SALE is not proof that no promotion occurred.",
        },
        "results": {
            "store_series_coverage_rows": len(coverage),
            "eligible_store_candidate_windows": len(windows),
            "candidate_week_summary_rows": len(weekly_summary),
            "top_descriptive_candidate_windows": ranked[:10],
        },
        "limitations": [
            "Candidate weeks are not verified experiment start weeks, treatment dates, or assignment labels.",
            "The published 26-week baseline and minimum 16-week test duration motivate the scan window lengths only; the exact cereal experiment calendar is not recovered.",
            "The upstream store-week median is based on the UPCs observed in that store-week. Changing UPC composition can change the index even without a within-UPC pricing-regime change.",
            "Relative prices are normalized against the same UPC-week cross-store distribution; they are descriptive cross-store comparisons, not posted-price treatment measures.",
            "The SALE-blank subset is a sensitivity screen only and is not a verified non-promotion sample.",
            "Ranking many overlapping windows creates selection and multiple-comparison risk. Rankings are exploratory, not statistical evidence.",
            "No sales outcomes are used to create, rank, or assign candidate labels.",
        ],
        "gates": {
            "randomization_roster_verified": False,
            "exact_experiment_weeks_verified": False,
            "treatment_labels_created": False,
            "causal_effect_estimation_approved": False,
        },
        "outputs": [
            coverage_path.name,
            windows_path.name,
            summary_path.name,
        ],
        "decision": (
            "Price-history change windows are screened as descriptive candidates only. "
            "Do not interpret the highest-ranked weeks as the original experiment or use them as randomized treatment labels."
        ),
    }
    report_path = output_dir / "phase6d_dominicks_price_history_change_windows.json"
    report_path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Screen Dominick's cereal relative-price histories for candidate change windows.")
    parser.add_argument("--store-week-index", default="data/phase6d/phase6a_cereal_store_week_price_index.csv")
    parser.add_argument("--week-decode", default="data/phase6d/phase6a_cereal_week_decode.csv")
    parser.add_argument("--store-zones", default="data/reference/dominicks_store_zones.csv")
    parser.add_argument("--output-dir", default="reports/phase6d")
    parser.add_argument("--pre-window-weeks", type=int, default=PRE_WINDOW_WEEKS)
    parser.add_argument("--post-window-weeks", type=int, default=POST_WINDOW_WEEKS)
    parser.add_argument("--minimum-pre-coverage", type=float, default=MIN_PRE_COVERAGE)
    parser.add_argument("--minimum-post-coverage", type=float, default=MIN_POST_COVERAGE)
    args = parser.parse_args()
    result = run(
        Path(args.store_week_index),
        Path(args.week_decode),
        Path(args.store_zones),
        Path(args.output_dir),
        pre_window=args.pre_window_weeks,
        post_window=args.post_window_weeks,
        min_pre_coverage=args.minimum_pre_coverage,
        min_post_coverage=args.minimum_post_coverage,
    )
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
