import csv
import json
import tempfile
import unittest
from pathlib import Path

from scripts.phase6d_dominicks_price_history import run


class DominicksPriceHistoryTests(unittest.TestCase):
    def write_inputs(self, root: Path, values_by_store, duplicate=False):
        index_path = root / "store_week_index.csv"
        with index_path.open("w", encoding="utf-8", newline="") as stream:
            fields = [
                "store", "week_no", "median_relative_price_index",
                "unmarked_sale_relative_price_index",
            ]
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            for store, weeks in values_by_store.items():
                for week, value in weeks.items():
                    writer.writerow({
                        "store": store,
                        "week_no": week,
                        "median_relative_price_index": value,
                        "unmarked_sale_relative_price_index": value,
                    })
            if duplicate:
                writer.writerow({
                    "store": next(iter(values_by_store)),
                    "week_no": next(iter(next(iter(values_by_store.values())))),
                    "median_relative_price_index": 1.0,
                    "unmarked_sale_relative_price_index": 1.0,
                })

        calendar_path = root / "week_decode.csv"
        with calendar_path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["week_no", "week_start", "week_end"])
            writer.writeheader()
            for week in range(1, 400):
                writer.writerow({
                    "week_no": week,
                    "week_start": f"week-{week:03d}",
                    "week_end": f"week-{week:03d}-end",
                })

        zones_path = root / "store_zones.csv"
        zones_path.write_text("store,zone\n1,10\n2,10\n3,20\n", encoding="utf-8")
        return index_path, calendar_path, zones_path

    def test_detects_descriptive_shift_without_making_treatment_claim(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            values = {}
            for store in (1, 2, 3):
                values[store] = {
                    week: (0.90 if week < 200 else 1.10)
                    for week in range(1, 400)
                }
            index_path, calendar_path, zones_path = self.write_inputs(root, values)
            report = run(index_path, calendar_path, zones_path, root / "out")
            self.assertEqual(report["phase"], "6D")
            self.assertFalse(report["gates"]["treatment_labels_created"])
            self.assertFalse(report["gates"]["causal_effect_estimation_approved"])
            with (root / "out" / "phase6d_store_candidate_change_windows.csv").open(encoding="utf-8", newline="") as stream:
                rows = list(csv.DictReader(stream))
            candidate = [
                row for row in rows
                if row["series"] == "all_valid_price_rows"
                and int(row["candidate_start_week"]) == 200
            ]
            self.assertEqual(len(candidate), 3)
            self.assertAlmostEqual(float(candidate[0]["descriptive_change_pct"]), (1.10 / 0.90 - 1) * 100, places=8)
            self.assertEqual(candidate[0]["candidate_start_date"], "week-200")

    def test_missing_weeks_are_not_imputed_or_allowed_below_coverage_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            values = {
                1: {
                    **{week: 0.95 for week in range(174, 194)},  # 20 of 26 pre weeks
                    **{week: 1.05 for week in range(200, 212)},  # 12 of 16 post weeks
                }
            }
            index_path, calendar_path, zones_path = self.write_inputs(root, values)
            report = run(index_path, calendar_path, zones_path, root / "out")
            rows = list(csv.DictReader((root / "out" / "phase6d_store_candidate_change_windows.csv").open()))
            missing_gate_row = [
                row for row in rows
                if row["series"] == "all_valid_price_rows"
                and int(row["candidate_start_week"]) == 200
            ]
            self.assertEqual(missing_gate_row, [])
            with (root / "out" / "phase6d_store_series_coverage.csv").open(encoding="utf-8", newline="") as stream:
                coverage = list(csv.DictReader(stream))
            all_series = next(row for row in coverage if row["series"] == "all_valid_price_rows")
            self.assertEqual(int(all_series["observed_index_weeks"]), 32)
            self.assertFalse(report["source"]["missing_weeks_imputed"])

    def test_duplicate_store_week_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            values = {1: {week: 1.0 for week in range(1, 400)}}
            index_path, calendar_path, zones_path = self.write_inputs(root, values, duplicate=True)
            with self.assertRaisesRegex(ValueError, "Duplicate STORE × WEEK"):
                run(index_path, calendar_path, zones_path, root / "out")

    def test_ranked_candidate_list_keeps_both_price_series_visible(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            values = {
                store: {week: 1.0 for week in range(1, 400)}
                for store in range(1, 11)
            }
            index_path, calendar_path, zones_path = self.write_inputs(root, values)
            report = run(index_path, calendar_path, zones_path, root / "out")
            top = report["results"]["top_descriptive_candidate_windows"]
            counts = {
                series: sum(row["series"] == series for row in top)
                for series in ("all_valid_price_rows", "sale_blank_subset")
            }
            self.assertEqual(counts, {
                "all_valid_price_rows": 5,
                "sale_blank_subset": 5,
            })
            self.assertEqual(len(report["source"]["store_week_index_sha256"]), 64)


    def test_output_scan_limits_and_coverage_thresholds_are_documented(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            values = {1: {week: 1.0 for week in range(1, 400)}}
            index_path, calendar_path, zones_path = self.write_inputs(root, values)
            report = run(index_path, calendar_path, zones_path, root / "out")
            self.assertEqual(report["scan_design"]["pre_window_weeks"], 26)
            self.assertEqual(report["scan_design"]["post_window_weeks"], 16)
            self.assertEqual(report["scan_design"]["minimum_pre_observations"], 21)
            self.assertEqual(report["scan_design"]["minimum_post_observations"], 13)
            saved = json.loads((root / "out" / "phase6d_dominicks_price_history_change_windows.json").read_text())
            self.assertFalse(saved["gates"]["randomization_roster_verified"])


if __name__ == "__main__":
    unittest.main()
