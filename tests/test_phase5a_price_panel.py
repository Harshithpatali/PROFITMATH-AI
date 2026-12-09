import tempfile
import unittest
from pathlib import Path
import duckdb
from scripts.phase5a_price_panel import run

class Phase5APanelTests(unittest.TestCase):
    def test_builds_restricted_panel_without_selecting_price_formula(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "input.parquet"
            con = duckdb.connect()
            con.execute("""CREATE TABLE sample (
                household_key VARCHAR, PRODUCT_ID VARCHAR, STORE_ID VARCHAR, DAY VARCHAR,
                QUANTITY VARCHAR, SALES_VALUE VARCHAR, quantity_numeric DOUBLE,
                sales_value_numeric DOUBLE, product_analytical_class VARCHAR,
                within_product_unit_demand_eligible BOOLEAN,
                loyalty_card_price_formula_candidate DOUBLE,
                non_loyalty_card_price_formula_candidate DOUBLE
            )""")
            con.execute("""INSERT INTO sample VALUES
                ('h1','p1','s1','1','2','5',2,5,'classified_merchandise',true,2.5,3.0),
                ('h1','p1','s1','1','1','3',1,3,'classified_merchandise',true,2.0,3.0),
                ('h2','p2','s1','1','4','8',4,8,'classified_merchandise',true,2.0,2.5),
                ('h1','fuel','s1','1','5','10',5,10,'gasoline_or_fuel',false,NULL,NULL),
                ('h1','p3','s1','2','0','0',0,0,'classified_merchandise',false,NULL,NULL)
            """)
            con.execute(f"COPY sample TO '{source.as_posix()}' (FORMAT PARQUET)")
            con.close()
            output = root / "out"
            result = run(source, output)
            self.assertEqual(result["eligible_household_product_store_day_panel"]["panel_rows"], 2)
            self.assertFalse(result["price_semantics_audit"]["price_formula_semantics_selected"])
            self.assertFalse(result["price_semantics_audit"]["loyalty_status_inferred"])
            self.assertFalse(result["price_semantics_audit"]["promotion_exposure_join_approved"])
            panel = duckdb.connect().execute(
                f"SELECT * FROM read_parquet('{(output / 'household_product_store_day_panel.parquet').as_posix()}')"
            ).fetchdf()
            self.assertEqual(len(panel), 2)
            self.assertTrue((panel["price_semantics_status"] == "candidate_only_loyalty_status_unresolved").all())
            self.assertTrue(panel["promotion_exposure_join_approved"].eq(False).all())

if __name__ == "__main__":
    unittest.main()
