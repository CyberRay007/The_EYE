import unittest

from map import kml


class KmlTest(unittest.TestCase):
    def test_escape_colour_and_lon_lat_order(self):
        out = kml([{"kind": "recurring", "label": "<b>&", "detections": 3, "days_seen": 2,
                    "lat": "1.5", "lon": "2.5", "pipeline_km": "0.4"}], {"recurring": "#d62728"})
        self.assertIn("&lt;b&gt;&amp;", out)                 # labels can never break the XML
        self.assertIn("<color>ff2827d6</color>", out)         # #rrggbb -> KML aabbggrr
        self.assertIn("<coordinates>2.5,1.5,0</coordinates>", out)  # KML is lon,lat


if __name__ == "__main__":
    unittest.main()
