import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from scripts.phase6a_dominicks_cereal_audit import prepare_upc_csv_for_duckdb, run


class DominicksCerealAuditTests(unittest.TestCase):
    def test_legacy_windows_1252_upc_csv_is_normalized_losslessly(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            source=root/"upccer.csv"
            original=b"UPC,DESCRIP\n123,GM OATML RSN CRSP RA\x96\n"
            source.write_bytes(original)
            normalized,encoding=prepare_upc_csv_for_duckdb(source,root/"upccer_utf8.csv")
            self.assertEqual(encoding,"windows-1252")
            self.assertNotEqual(normalized,source)
            self.assertEqual(source.read_bytes(),original)
            self.assertEqual(
                normalized.read_text(encoding="utf-8"),
                "UPC,DESCRIP\n123,GM OATML RSN CRSP RA–\n"
            )

    def test_official_schema_price_screen_and_week_decode(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            movement=root/"wcer.csv"
            with movement.open("w",encoding="utf-8") as stream:
                stream.write("STORE,UPC,WEEK,MOVE,PRICE,QU,PROFIT,SALE,OK\n")
                for week in range(1,400):
                    for store in range(2,88):
                        price=1.80 if store<30 else (2.00 if store<59 else 2.20)
                        stream.write(f"{store},100,{week},10,{price},1,25.3,,1\n")
            movement_zip=root/"wcer.zip"
            with zipfile.ZipFile(movement_zip,"w") as archive:
                archive.write(movement,"wcer.csv")
            upc=root/"upccer.csv"
            upc.write_text("UPC,COM_CODE,NITEM,DESCRIP,SIZE,CASE\n100,1,1,TEST CEREAL,12 OZ,12\n",encoding="utf-8")
            result=run(movement_zip,upc,root/"out","1GB",1)
            self.assertEqual(result["phase"],"6A")
            self.assertNotIn("expected_movement_observations",result["source"]["manual_reference"])
            self.assertEqual(result["movement_inventory"]["stores"],86)
            self.assertEqual(result["movement_inventory"]["weeks"],399)
            self.assertEqual(result["calendar"]["week_399_start"],"1997-05-01")
            self.assertFalse(result["gates"]["randomization_roster_verified"])
            self.assertFalse(result["gates"]["exact_experiment_weeks_verified"])
            self.assertFalse(result["gates"]["causal_effect_estimation_approved"])
            self.assertTrue((root/"out"/"phase6a_cereal_store_week_price_index.csv").is_file())
            self.assertTrue((root/"out"/"phase6a_cereal_weekly_price_dispersion.csv").is_file())
            self.assertTrue((root/"out"/"phase6a_cereal_week_decode.csv").is_file())
            json.loads((root/"out"/"phase6a_dominicks_cereal_source_audit.json").read_text())


if __name__=="__main__":
    unittest.main()
