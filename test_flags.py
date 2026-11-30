import unittest

from flags import add_nearby, add_pipeline_km, cluster, mark_known_flares


class NearbyTest(unittest.TestCase):
    def test_counts_within_1km(self):
        flags = [{"lat": 1.00000, "lon": 1.00000}, {"lat": 1.00137, "lon": 0.99592}, {"lat": 1.10, "lon": 1.00}]
        self.assertEqual([f["nearby_flags"] for f in add_nearby(flags)], [1, 1, 0])  # synthetic points; first two ~0.48 km apart


class PipelineTest(unittest.TestCase):
    def test_distance_far_and_no_data(self):
        index = {}
        a, b = [5.0, 6.0], [5.0, 6.1]  # east-west pipeline along lat 5.0
        for key in [(100, 120), (100, 121), (100, 122)]:
            index[key] = [(a, b)]
        flags = [{"lat": 5.009, "lon": 6.05}, {"lat": 5.2, "lon": 6.05}, {"lat": 9.0, "lon": 6.05}]
        add_pipeline_km(flags, [5.9, 4.9, 6.2, 5.3], index)
        self.assertAlmostEqual(flags[0]["pipeline_km"], 1.0, places=1)  # 0.009 deg ~ 1 km north
        self.assertEqual([f["pipeline_km"] for f in flags[1:]], [">5", "no data"])


def det(lat, lon, day, conf="n", dn="N"):
    return {"latitude": str(lat), "longitude": str(lon), "acq_date": day,
            "confidence": conf, "daynight": dn, "frp": "5.0"}


class ClusterTest(unittest.TestCase):
    def test_kinds_and_low_confidence(self):
        rows = [det(4.80, 7.00, f"2026-11-{d:02}") for d in range(1, 5)]  # 4 of 5 days
        rows += [det(5.50, 6.50, "2026-11-01"), det(5.501, 6.501, "2026-11-03")]  # 2 days, same cell
        rows += [det(6.00, 6.00, "2026-11-02", dn="D")]  # one day
        rows += [det(7.00, 7.00, "2026-11-02", conf="l")]  # dropped
        kinds = {(round(f["lat"], 1), f["kind"]) for f in cluster(rows, 5)}
        self.assertEqual(kinds, {(4.8, "persistent"), (5.5, "recurring"), (6.0, "one_off")})


class KnownFlareTest(unittest.TestCase):
    def test_within_1km_only(self):
        index = {(480, 700): [(4.8045, 7.0045)]}  # site in cell (480, 700)
        flags = [
            {"lat": 4.8050, "lon": 7.0050, "kind": "persistent", "label": "", "days_seen": 5, "detections": 9},  # ~0.08 km
            {"lat": 4.8150, "lon": 7.0050, "kind": "recurring", "label": "", "days_seen": 2, "detections": 3},  # ~1.2 km
        ]
        kinds = [f["kind"] for f in mark_known_flares(flags, index)]
        self.assertEqual(kinds, ["recurring", "known_flare"])
        # Same site as a facility with a 2 km radius: the ~1.2 km flag is now caught too.
        kinds = [f["kind"] for f in mark_known_flares(flags, index, km=2.0, kind="known_facility")]
        self.assertEqual(kinds, ["known_facility", "known_facility"])


if __name__ == "__main__":
    unittest.main()
