import unittest
import pandas as pd
from scripts.phase6c_dominicks_mixture_feasibility import (
    coordinate_screen, demean_zone_week_upc_log_prices, movement_price_missingness
)


class MixtureFeasibilityTests(unittest.TestCase):
    def test_complete_case_screen_does_not_impute_missing_prices(self):
        stores = [1, 2, 3, 4, 5]
        weeks = [121, 122, 123, 124]
        upcs = ["10", "20", "30", "40", "50"]
        activity = pd.DataFrame(
            [(1, s, w, 1.0) for s in stores for w in weeks],
            columns=["zone", "store", "week", "move"]
        )
        store_activity = pd.DataFrame(
            [(1, s, 0.0, True, True, True) for s in stores],
            columns=["zone", "store", "inactive_share", "paper_activity_eligible", "paper_zone_eligible", "mixture_store_eligible"]
        )
        eligible_upcs = pd.DataFrame(
            [(1, u, 3) for u in upcs],
            columns=["zone", "upc", "qualifying_zone_weeks"]
        )
        rows = []
        for s in stores:
            for w in weeks:
                for idx, u in enumerate(upcs):
                    if idx < 4 or (s + w + idx) % 4 != 0:
                        rows.append((1, s, w, u, (s * 0.02) + (w * 0.001) + idx * 0.01))
        valid = pd.DataFrame(rows, columns=["zone", "store", "week", "upc", "log_unit_price"])
        coords, store_weeks, summary = coordinate_screen(valid, activity, store_activity, eligible_upcs)
        self.assertEqual(len(coords), 5)
        self.assertEqual(len(store_weeks), 20)
        self.assertIn("4", summary["zones"][0]["top_k_complete_case_support"])
        self.assertEqual(summary["necessary_coordinate_count_screen"]["minimum_r_satisfying_inequality"], 4)
        self.assertGreater(summary["zones"][0]["top_k_complete_case_support"]["4"]["complete_store_weeks"], 0)
        self.assertTrue(store_weeks["observed_price_coordinates"].between(0,5).all())


    def test_zero_movement_price_missingness_is_reported_separately(self):
        frame = pd.DataFrame(
            [(121, 0, None, 1, 1), (121, 0, 2.0, 1, 1),
             (122, 4, 2.5, 1, 1), (122, 5, None, 1, 1),
             (120, 0, None, 1, 1)],
            columns=["week", "move", "price", "qu", "ok"]
        )
        result = movement_price_missingness(frame)
        self.assertEqual(result["ok_rows_in_study_window"], 4)
        self.assertEqual(result["zero_movement_rows"], 2)
        self.assertEqual(result["zero_movement_rows_without_valid_price"], 1)
        self.assertEqual(result["positive_movement_rows"], 2)
        self.assertEqual(result["positive_movement_rows_without_valid_price"], 1)
        self.assertFalse(result["missing_or_invalid_price_rows_equal_zero_movement_rows"])

    def test_price_coordinates_are_demeaned_within_zone_week_upc(self):
        frame = pd.DataFrame(
            [(1, 121, "10", 1, 2.0), (1, 121, "10", 2, 4.0),
             (1, 121, "20", 1, 5.0), (1, 121, "20", 2, 7.0),
             (1, 122, "10", 1, 3.0), (1, 122, "10", 2, 9.0)],
            columns=["zone", "week", "upc", "store", "log_unit_price"]
        )
        result = demean_zone_week_upc_log_prices(frame)
        means = result.groupby(["zone", "week", "upc"])["demeaned_log_unit_price"].mean()
        self.assertTrue((means.abs() < 1e-12).all())
        first = result.loc[(result["week"] == 121) & (result["upc"] == "10"), "demeaned_log_unit_price"].tolist()
        self.assertAlmostEqual(first[0], -1.0)
        self.assertAlmostEqual(first[1], 1.0)

    def test_no_zone_without_eligible_upc_is_fabricated(self):
        activity = pd.DataFrame([(1,1,121,1)],columns=["zone","store","week","move"])
        store_activity = pd.DataFrame([(1,1,0.0,True,True,True)],columns=["zone","store","inactive_share","paper_activity_eligible","paper_zone_eligible","mixture_store_eligible"])
        eligible_upcs = pd.DataFrame(columns=["zone","upc","qualifying_zone_weeks"])
        valid = pd.DataFrame(columns=["zone","store","week","upc","log_unit_price"])
        coordinates, store_weeks, summary = coordinate_screen(valid, activity, store_activity, eligible_upcs)
        self.assertTrue(coordinates.empty)
        self.assertTrue(store_weeks.empty)
        self.assertEqual(summary["zones"], [])


if __name__=="__main__":
    unittest.main()
