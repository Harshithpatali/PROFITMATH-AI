import tempfile
import unittest
from pathlib import Path
import duckdb
from scripts.phase5b_pre_modeling_audit import run

class Phase5BTests(unittest.TestCase):
    def test_gates_and_calendar(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            source=root/"input.parquet"
            con=duckdb.connect()
            con.execute("""CREATE TABLE t(household_key VARCHAR,PRODUCT_ID VARCHAR,STORE_ID VARCHAR,
                DAY VARCHAR,QUANTITY VARCHAR,SALES_VALUE VARCHAR,quantity_numeric DOUBLE,
                sales_value_numeric DOUBLE,product_analytical_class VARCHAR,
                within_product_unit_demand_eligible BOOLEAN,loyalty_card_price_formula_candidate DOUBLE,
                non_loyalty_card_price_formula_candidate DOUBLE)""")
            rows=[(f"h{i%5}","p1","s1",str(i),"2","5",2.,5.,"classified_merchandise",True,2.5,3.)
                  for i in range(1,121)]
            con.executemany("INSERT INTO t VALUES ("+",".join(["?"]*12)+")",rows)
            con.execute(f"COPY t TO '{source.as_posix()}' (FORMAT PARQUET)")
            con.close()
            result=run(source,root/"out")
            self.assertFalse(result["price_semantics"]["price_formula_selected"])
            self.assertFalse(result["active_interval_calendar"]["zero_demand_label_approved"])
            self.assertFalse(result["modeling_gate"]["price_elasticity_estimation_approved"])
            self.assertEqual(result["temporal_validation"]["distinct_days"],120)

if __name__=="__main__": unittest.main()
