import unittest
from datetime import datetime, timezone, timedelta
from app.passenger_location_query import position_ttl_ms


class PositionLifetime(unittest.TestCase):
    def test_expiry_boundaries(self):
        now = datetime.now(timezone.utc)
        for age_us, expected in ((-1, 0), (0, 90000), (1, 89999), (15000000, 75000),
                                 (89999000, 1), (89999999, 0), (90000000, 0), (91000000, 0)):
            with self.subTest(age_us=age_us):
                self.assertEqual(position_ttl_ms(now - timedelta(microseconds=age_us), now, 90), expected)
