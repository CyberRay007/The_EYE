import unittest
import zlib

from chips import clear_share, clearest


def png(rows):
    """Tiny RGBA PNG; each row is (filter byte, raw bytes)."""
    def chunk(kind, body):
        return len(body).to_bytes(4, "big") + kind + body + zlib.crc32(kind + body).to_bytes(4, "big")
    w = len(rows[0][1]) // 4
    ihdr = w.to_bytes(4, "big") + len(rows).to_bytes(4, "big") + bytes([8, 6, 0, 0, 0])
    raw = b"".join(bytes([f]) + data for f, data in rows)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class ClearShareTest(unittest.TestCase):
    def test_cloud_nodata_and_sub_filter(self):
        white, green, empty = bytes([250, 250, 250, 255]), bytes([40, 120, 40, 255]), bytes(4)
        # Row 2 uses filter 1 (Sub): green stored as-is, then a zero delta repeats green.
        rows = [(0, white + green), (0, empty + green), (1, green + bytes(4))]
        self.assertAlmostEqual(clear_share(png(rows)), 4 / 6)


class ClearestTest(unittest.TestCase):
    found = [
        ("2026-08-01", "S30", 40.0),
        ("2026-09-10", "L30", 20.0),
        ("2026-11-12", "S30", 56.0),
        ("2026-11-19", "S30", 50.0),
        ("2026-11-22", "L30", 50.0),
    ]

    def test_window_and_tie(self):
        self.assertEqual(clearest(self.found, "2026-07-01", "2026-09-30")[0], "2026-09-10")
        self.assertEqual(clearest(self.found, "2026-11-01", "2026-11-30")[0], "2026-11-22")  # tie: newest
        self.assertIsNone(clearest(self.found, "2026-10-01", "2026-10-31"))


if __name__ == "__main__":
    unittest.main()
