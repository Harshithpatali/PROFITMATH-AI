import csv
import tempfile
import unittest
from pathlib import Path
from scripts.phase5b1_sign_aware_price_validation import run, worked_example_checks

class Phase5B11Tests(unittest.TestCase):
    def test_guide_examples_reconcile(self):
        result = worked_example_checks()
        self.assertTrue(result["all_passed"])
        self.assertEqual(len(result["checks"]), 3)

    def test_disagreement_matches_nonzero_retail_discount(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tx = root / "transaction_data.csv"
            products = root / "product.csv"
            with tx.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(["household_key","BASKET_ID","DAY","PRODUCT_ID","QUANTITY","SALES_VALUE","STORE_ID","RETAIL_DISC","COUPON_MATCH_DISC"])
                writer.writerows([
                    ["1","10","1","p1","2","2.00","s1","-1.34","0"],
                    ["1","11","2","p1","2","2.89","s1","0","-0.45"],
                    ["2","12","3","p1","1","1.39","s1","0","0"],
                    ["3","13","4","p1","1","1.39","s1","0.20","0"]
                ])
            with products.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(["PRODUCT_ID","DEPARTMENT","COMMODITY_DESC","SUB_COMMODITY_DESC"])
                writer.writerow(["p1","GROCERY","SNACKS","CHIPS"])
            result = run(tx, products, root / "out", memory_limit="1GB", threads=1)
            identity = result["exact_disagreement_identity"]
            self.assertTrue(identity["disagreement_occurs_iff_retail_disc_nonzero"])
            self.assertEqual(identity["mismatch_rows"], 0)
            self.assertEqual(result["eligible_price_rows"]["total"], 4)
            self.assertFalse(result["price_semantics"]["formula_selected"])
            self.assertFalse(result["modeling_gates"]["zero_demand_forecasting_approved"])

if __name__ == "__main__":
    unittest.main()
