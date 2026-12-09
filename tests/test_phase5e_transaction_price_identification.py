import json
import tempfile
import unittest
from pathlib import Path
import duckdb
from scripts.phase5e_transaction_price_identification import run, read_phase5d


class Phase5ETests(unittest.TestCase):
    def test_classified_merchandise_only_and_phase5d_parity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "transaction_data.csv"
            products = root / "product.csv"
            reference_path = root / "phase5d.json"
            connection = duckdb.connect()
            connection.execute("""CREATE TABLE tx(
              household_key BIGINT,BASKET_ID BIGINT,DAY BIGINT,PRODUCT_ID BIGINT,
              QUANTITY DOUBLE,SALES_VALUE DOUBLE,STORE_ID BIGINT,
              RETAIL_DISC DOUBLE,COUPON_MATCH_DISC DOUBLE)""")
            rows = []
            for day in range(1, 61):
                rows.append((1, day * 10, day, 100, 1.0, 2.0, 10, 0.0, 0.0))
                rows.append((2, day * 10 + 1, day, 100, 2.0, 4.0, 10, -0.4, 0.0))
                rows.append((3, day * 10 + 2, day, 200, 1.0, 10.0, 10, 0.0, 0.0))
            connection.executemany("INSERT INTO tx VALUES(?,?,?,?,?,?,?,?,?)", rows)
            connection.execute("COPY tx TO '" + source.as_posix() + "' (HEADER,DELIMITER ',')")
            connection.execute("""CREATE TABLE product(
              PRODUCT_ID BIGINT,DEPARTMENT VARCHAR,COMMODITY_DESC VARCHAR,SUB_COMMODITY_DESC VARCHAR)""")
            connection.execute("INSERT INTO product VALUES (100,'GROCERY','SOFT DRINKS','SODA'),(200,'GAS','GASOLINE','GASOLINE')")
            connection.execute("COPY product TO '" + products.as_posix() + "' (HEADER,DELIMITER ',')")
            connection.close()
            reference_path.write_text(json.dumps({
                "phase": "5D",
                "chronology": {"distinct_day_indices": 60, "analysis_end_rank": 51,
                    "analysis_end_day_index": 51, "final_holdout_rows_materialized": False,
                    "final_holdout_rows_scored": False},
                "panel": {"product_store_pairs": 1},
                "price_support": {"pairs": 1}
            }))
            result = run(source, products, reference_path, root / "out", "1GB", 1)
            self.assertEqual(result["phase"], "5E")
            self.assertEqual(result["version"], "1.1.0")
            self.assertEqual(result["chronology"]["analysis_end_day_index"], 51)
            self.assertFalse(result["chronology"]["final_holdout_rows_materialized"])
            self.assertFalse(result["chronology"]["final_holdout_rows_scored"])
            population = result["transaction_price_reconstruction"]
            self.assertEqual(population["positive_quantity_classified_merchandise_transaction_lines"]["transaction_lines"], 102)
            self.assertEqual(population["positive_quantity_classified_merchandise_transaction_lines"]["products"], 1)
            self.assertGreater(population["intraday_price_support"]["regular_multi_price_days"], 0)
            self.assertEqual(population["intraday_price_support"]["discounted_multi_price_days"], 0)
            self.assertEqual(population["positive_quantity_classified_merchandise_transaction_lines"]["price_identity_exception_rows"], 0)
            self.assertTrue(population["phase5d_comparison"]["product_store_pair_count_reconciled"])
            self.assertTrue(population["price_candidates"]["source_discount_signs_preserved"])
            self.assertFalse(result["price_semantics"]["formula_selected"])
            self.assertFalse(result["price_semantics"]["loyalty_status_inferred"])
            self.assertFalse(result["price_semantics"]["causal_elasticity_estimated"])
            self.assertFalse(any(result["modeling_gates"].values()))
            self.assertFalse(result["identification_strategy_assessment"]["direct_external_merge_approved"])
            self.assertTrue((root / "out" / "phase5e_product_store_transaction_price_support.csv").is_file())
            json.loads((root / "out" / "phase5e_transaction_price_identification.json").read_text())

    def test_cutoff_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "transaction_data.csv"
            products = root / "product.csv"
            source.write_text("household_key,BASKET_ID,DAY,PRODUCT_ID,QUANTITY,SALES_VALUE,STORE_ID,RETAIL_DISC,COUPON_MATCH_DISC\n1,1,1,1,1,2,1,0,0\n")
            products.write_text("PRODUCT_ID,DEPARTMENT,COMMODITY_DESC,SUB_COMMODITY_DESC\n1,GROCERY,DRY GOODS,BEANS\n")
            reference = root / "phase5d.json"
            reference.write_text(json.dumps({"phase":"5D","chronology":{"distinct_day_indices":1,"analysis_end_rank":1,"analysis_end_day_index":1,"final_holdout_rows_materialized":False,"final_holdout_rows_scored":False}}))
            with self.assertRaises(ValueError):
                run(source, products, reference, root / "out", "1GB", 1)

    def test_missing_product_taxonomy_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "transaction_data.csv"
            products = root / "product.csv"
            source.write_text("household_key,BASKET_ID,DAY,PRODUCT_ID,QUANTITY,SALES_VALUE,STORE_ID,RETAIL_DISC,COUPON_MATCH_DISC\n1,1,1,1,1,2,1,0,0\n")
            products.write_text("PRODUCT_ID,DEPARTMENT\n1,GROCERY\n")
            reference = root / "phase5d.json"
            reference.write_text("{}")
            with self.assertRaises(ValueError):
                run(source, products, reference, root / "out", "1GB", 1)

    def test_unsealed_phase5d_reference_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reference = root / "phase5d.json"
            reference.write_text(json.dumps({"phase":"5D","chronology":{"final_holdout_rows_materialized":True,"final_holdout_rows_scored":False}}))
            with self.assertRaises(ValueError):
                read_phase5d(reference)


if ___called__=="__main__":
    unittest.main()