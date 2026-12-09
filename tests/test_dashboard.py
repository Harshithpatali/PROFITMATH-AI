import json
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest


ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "data" / "reference" / "phase8_dashboard_snapshot.json"


def nested_keys(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from nested_keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from nested_keys(child)


class DashboardTests(unittest.TestCase):
    def test_snapshot_contains_aggregate_only_sections(self):
        data = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
        required = {
            "phase4b_holdout_metrics", "customer_segments", "top_categories",
            "top_products", "policy_comparison", "sensitivity", "break_even",
            "constraints", "provenance", "interpretation_notice",
        }
        self.assertTrue(required.issubset(data))
        forbidden = {
            "household_key", "household_id", "customer_id",
            "customer_email", "individual_prediction", "offer_assignment",
        }
        self.assertFalse(forbidden.intersection(set(nested_keys(data))))
        self.assertEqual(sum(row["households"] for row in data["customer_segments"]), 2498)
        self.assertEqual(data["constraints"]["decision_population"], 2489)

    def test_dashboard_runs_without_streamlit_exceptions(self):
        app = AppTest.from_file(str(ROOT / "app.py")).run(timeout=45)
        self.assertEqual(len(app.exception), 0, [str(error.value) for error in app.exception])
        self.assertTrue(any("PROFITMATH AI" in str(element.value) for element in app.title))
        rendered_markdown = "\\n".join(str(element.value) for element in app.markdown)
        self.assertIn("The forecast estimates two things", rendered_markdown)
        self.assertIn("Which customer groups are expected to bring in sales?", rendered_markdown)
        self.assertIn("Should the retailer spend money on promotions?", rendered_markdown)
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn('["Overview", "Forecast", "Customer groups", "Products", "Optimization", "Methodology"]', source)
        self.assertNotIn("View analysis run", source)
        self.assertNotIn("View forecast test", source)
        self.assertNotIn('st.sidebar.caption(f"Neon bucket:', source)
        self.assertIn("What category sales could look like over the next forecast period", rendered_markdown)
        self.assertIn("Recalculate the offer plan with your own assumptions", rendered_markdown)
        self.assertIn("Design a controlled promotion experiment", rendered_markdown)
        self.assertIn("read_forecast_diagnostics", source)
        self.assertIn("read_private_optimization_profiles", source)
        self.assertIn("phase8_product_category_forecast.csv", source)
        self.assertIn("phase8_run_manifest.json", source)
        self.assertNotIn("View analysis run", rendered_markdown)
        self.assertNotIn("View forecast test", rendered_markdown)


if __name__ == "__main__":
    unittest.main()
