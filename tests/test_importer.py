"""Run with: python -m unittest discover tests   (uses made-up data only)"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import importer  # noqa: E402
from categories import categorize  # noqa: E402


class ImporterTest(unittest.TestCase):
    def setUp(self):
        self.rows = importer.parse("s.csv", (ROOT / "samples" / "statement.csv").read_bytes())

    def test_totals(self):
        total = lambda d: sum(r["amount"] for r in self.rows if r["direction"] == d)
        self.assertEqual((total("debit"), total("credit")), (6950.0, 50000.0))

    def test_categories(self):
        got = [categorize(r["description"], r["direction"], []) for r in self.rows]
        self.assertEqual(got, ["Income", "Household Online Delivery", "Restaurant",
                               "Automobile", "Investment", "Uncategorized"])


if __name__ == "__main__":
    unittest.main()
