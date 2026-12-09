import json,tempfile,unittest
from pathlib import Path
import duckdb
from scripts.phase5c_observed_demand_baseline import run

class Phase5CTests(unittest.TestCase):
    def test_baselines_and_gates(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); src=root/"panel.csv"
            con=duckdb.connect()
            con.execute("CREATE TABLE t(PRODUCT_ID VARCHAR,STORE_ID VARCHAR,day_index BIGINT,source_transaction_rows BIGINT,purchasing_households BIGINT,quantity_units_within_product DOUBLE,retailer_receipts DOUBLE,loyalty_card_price_candidate_weighted DOUBLE,non_loyalty_card_price_candidate_weighted DOUBLE)")
            rows=[]
            for day in range(1,101):
                rows.extend([("p1","s1",day,1,1,float(1+day%4),2.0,2.0,1.8),("p2","s1",day,1,1,float(2+day%3),3.0,3.0,2.8)])
            con.executemany("INSERT INTO t VALUES(?,?,?,?,?,?,?,?,?)",rows)
            con.execute("COPY t TO '"+src.as_posix()+"' (HEADER, DELIMITER ',')")
            con.close()
            result=run(src,root/"out","1GB",1)
            self.assertFalse(result["chronology"]["final_holdout_rows_materialized"])
            self.assertFalse(result["chronology"]["final_holdout_rows_scored"])
            self.assertFalse(result["price_semantics"]["formula_selected"])
            self.assertFalse(any(result["modeling_gates"].values()))
            self.assertTrue(result["baseline_models"]["rolling_origin_validation_metrics"])
            self.assertTrue((root/"out"/"product_store_price_support.csv").is_file())
            json.loads((root/"out"/"phase5c_observed_demand_summary.json").read_text())

if __name__=="__main__":
    unittest.main()
