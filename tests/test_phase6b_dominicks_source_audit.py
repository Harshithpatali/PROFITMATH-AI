import tempfile
import unittest
from pathlib import Path

import pandas as pd

from scripts.phase6b_dominicks_source_audit import (
    build_zone_diagnostics,
    load_store_zones,
    normalize_columns,
    prepare_category,
    read_upc_file,
)


class DominicksSourceAuditTests(unittest.TestCase):
    def test_column_normalization_and_quantity_alias(self):
        frame = pd.DataFrame(columns=[" STORE ", "UPC", "WEEK", "MOVE", "PRICE", "QTY", "PROFIT", "SALE", "OK"])
        result = normalize_columns(frame)
        self.assertIn("store", result.columns)
        self.assertIn("qu", result.columns)
        self.assertNotIn("qty", result.columns)

    def test_upc_master_legacy_encoding_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "upc.csv"
            path.write_bytes("UPC,DESCRIPTION\\n001234567890,Crème soda\\n".encode("cp1252"))
            frame, diagnostics = read_upc_file(path)
            self.assertEqual(str(frame.iloc[0]["upc"]), "001234567890")
            self.assertEqual(diagnostics["encoding"], "cp1252")
            self.assertTrue(diagnostics["utf8_decode_required_fallback"])

    def test_zone_join_period_and_ok_filter(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "zones.csv"
            path.write_text("store,zone\n4,2\n5,2\n19,\n", encoding="utf-8")
            zones = load_store_zones(path)
            frame = pd.DataFrame(
                [
                    (4, "100", 121, 2, 2.00, 1, 0.25, "", 1),
                    (5, "100", 121, 3, 2.20, 1, 0.25, "", 1),
                    (4, "100", 122, 0, 2.00, 1, 0.25, "", 1),
                    (5, "100", 122, 4, 2.20, 1, 0.25, "", 1),
                    (4, "100", 123, 5, 2.00, 1, 0.25, "", 0),
                ],
                columns=["store", "upc", "week", "move", "price", "qu", "profit", "sale", "ok"],
            )
            valid, activity, diagnostics = prepare_category(frame, zones)
            self.assertEqual(diagnostics["period_rows_before_ok_filter"], 5)
            self.assertEqual(diagnostics["ok_valid_rows"], 4)
            self.assertEqual(diagnostics["ok_excluded_rows"], 1)
            self.assertEqual(diagnostics["weeks"], 2)
            self.assertEqual(diagnostics["stores_without_zone_mapping"], [])
            self.assertEqual(len(valid), 4)
            self.assertAlmostEqual(float(valid.loc[valid["store"].eq(5) & valid["week"].eq(121), "unit_price"].iloc[0]), 2.2)

    def test_price_support_and_purchase_activity_rules(self):
        frame = pd.DataFrame(
            [
                (2, 4, 121, 100, 2.00, 1),
                (2, 5, 121, 100, 2.20, 1),
                (2, 6, 121, 100, 2.10, 1),
                (2, 7, 121, 100, 2.05, 1),
                (2, 4, 122, 100, 2.00, 0),
                (2, 5, 122, 100, 2.20, 2),
                (2, 6, 122, 100, 2.10, 1),
                (2, 7, 122, 100, 2.05, 1),
            ],
            columns=["zone", "store", "week", "upc", "unit_price", "move"],
        )
        activity_source = frame[["zone", "store", "week", "move"]].copy()
        activity, eligible_upcs, matrix_support = build_zone_diagnostics(frame, activity_source)
        self.assertEqual(len(eligible_upcs), 1)
        self.assertEqual(int(matrix_support.iloc[0]["expected_cells"]), 6)
        self.assertEqual(int(matrix_support.iloc[0]["observed_cells"]), 6)
        self.assertEqual(str(eligible_upcs.iloc[0]["upc"]), "100")
        store4 = activity.loc[activity["store"].eq(4)].iloc[0]
        store5 = activity.loc[activity["store"].eq(5)].iloc[0]
        self.assertEqual(int(store4["active_weeks"]), 1)
        self.assertEqual(int(store5["active_weeks"]), 2)
        self.assertAlmostEqual(float(store4["inactive_share"]), 0.5)


if __name__ == "__main__":
    unittest.main()
