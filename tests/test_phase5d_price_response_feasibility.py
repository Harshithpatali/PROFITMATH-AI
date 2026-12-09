import json
import tempfile
import unittest
from pathlib import Path
import duckdb
from scripts.phase5d_price_response_feasibility import run

class Phase5DTests(unittest.TestCase):
    def test_feasibility_diagnostics_keep_gates_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "panel.csv"
            con = duckdb.connect()
            con.execute("""CREATE TABLE t(
              PRODUCT_ID VARCHAR,STORE_ID VARCHAR,day_index BIGINT,
              source_transaction_rows BIGINT,purchasing_households BIGINT,
              quantity_units_within_product DOUBLE,retailer_receipts DOUBLE,
              loyalty_card_price_candidate_weighted DOUBLE,
              non_loyalty_card_price_candidate_weighted DOUBLE)""")
            rows = []
            for day in range(1, 121):
                for product in ("p1", "p2"):
                    price = 2.0 + (day % 5) * 0.1
                    quantity = 4.0 + (day % 7)
                    rows.append((product, "s1", day, 2, 2, quantity, price * quantity, price, price - 0.2))
            con.executemany("INSERT INTO t VALUES(?,?,?,?,?,?,?,?,?)", rows)
            con.execute("COPY t TO '" + source.as_posix() + "' (HEADER,DELIMITER ',')")
            con.close()
            result = run(source, root / "out", "1GB", 1)
            self.assertEqual(result["phase"], "5D")
            self.assertFalse(result["chronology"]["final_holdout_rows_materialized"])
            self.assertFalse(result["chronology"]["final_holdout_rows_scored"])
            self.assertFalse(result["price_semantics"]["formula_selected"])
            self.assertFalse(result["price_semantics"]["causal_elasticity_estimated"])
            self.assertTrue(result["price_semantics"]["weighted_price_endogeneity_warning"])
            self.assertFalse(any(result["modeling_gates"].values()))
            self.assertGreater(result["price_support"]["pairs"], 0)
            self.assertTrue((root / "out" / "phase5d_pair_price_support.csv").is_file())
            json.loads((root / "out" / "phase5d_price_response_feasibility.json").read_text())

    def test_missing_required_column_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "bad.csv"
            source.write_text("PRODUCT_ID,STORE_ID,day_index\np1,s1,1\n")
            with self.assertRaises(ValueError):
                run(source, root / "out", "1GB", 1)

if __name__ == "__main__":
    unittest.main()
