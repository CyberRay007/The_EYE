import tempfile
import unittest
from pathlib import Path

from review import latest, record, summary


class SummaryTest(unittest.TestCase):
    def test_hit_rate(self):
        reviews = {"a": {"status": "field_verified_likely"}, "b": {"status": "field_verified_not"},
                   "c": {"status": "field_verified_likely"}, "d": {"status": "rejected"}}
        counts, rate = summary(reviews)
        self.assertEqual((counts["rejected"], round(rate, 3)), (1, 0.667))
        self.assertIsNone(summary({"d": {"status": "rejected"}})[1])


class ReviewTest(unittest.TestCase):
    def test_last_decision_wins_and_bad_status(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "reviews.csv"
            self.assertEqual(latest(path), {})
            record("1.00000_1.00000", "needs_field_check", "pad by road", path)
            record("1.00000_1.00000", "rejected", "legal flow station", path)
            self.assertEqual(latest(path)["1.00000_1.00000"]["status"], "rejected")
            with self.assertRaises(ValueError):
                record("1.00000_1.00000", "confirmed", "", path)


if __name__ == "__main__":
    unittest.main()
