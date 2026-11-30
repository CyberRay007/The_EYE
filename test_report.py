import unittest

from report import facts, header, status_line, warnings


class StatusLineTest(unittest.TestCase):
    def test_unreviewed_and_reviewed(self):
        self.assertIn("unreviewed draft", status_line(None))
        line = status_line({"status": "rejected", "time_utc": "2026-01-01T00:00:00Z", "note": "legal flow station"})
        self.assertEqual(line, "Review status: **rejected** (2026-01-01T00:00:00Z): legal flow station")


class FactsTest(unittest.TestCase):
    def test_night_share_in_plain_words(self):
        row = {"lat": "5.7", "lon": "6.4", "kind": "recurring", "label": "x", "detections": "4",
               "days_seen": "3", "night_share": "1.0", "max_frp": "2.5", "first_seen": "a", "last_seen": "b"}
        text = facts(row, [])
        self.assertIn("4 of 4 detections were at night and 0 were in daytime", text)
        self.assertIn("not within 1 km", text)
        self.assertIn("pipeline mapped in OpenStreetMap: 0.4 km", facts({**row, "pipeline_km": "0.4"}, []))
        self.assertNotIn("OpenStreetMap", facts({**row, "pipeline_km": "no data"}, []))
        self.assertIn("within 2 km of an oil/gas facility", facts({**row, "kind": "known_facility"}, []))
        self.assertIn("- 4 of 4 detections were at night", header(row, [], []))
        self.assertIn("center=5.7,6.4)", header(row, [], []))  # Google Maps link points at the flag


class WarningsTest(unittest.TestCase):
    def test_banned_wording(self):
        self.assertEqual(warnings("Interview local communities (if safe)."), ["interview"])
        self.assertEqual(warnings("Possible repeated burning."), [])
        self.assertEqual(warnings("Possible, but not confirmed."), [])
        self.assertEqual(warnings("This is confirmed."), ["confirmed"])


if __name__ == "__main__":
    unittest.main()
