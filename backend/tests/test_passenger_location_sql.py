import sqlite3
import unittest
from app.passenger_location_query import PASSENGER_LOCATION_SQL

class LocationAccessTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript("""
          CREATE TABLE orders(id, passenger_user_id, driver_user_id, city_id, branch_id, status, updated_at);
          CREATE TABLE driver_profiles(user_id, city_id, branch_id);
          CREATE TABLE driver_locations(driver_user_id,latitude,longitude,recorded_at);
          INSERT INTO orders VALUES ('o','p','d','c','b','assigned',100);
          INSERT INTO driver_profiles VALUES ('d','c','b');
          INSERT INTO driver_locations VALUES ('d',55.75,37.61,170);
        """)

    def location(self, **changes):
        params = dict(order_id='o', passenger_id='p', driver_id='d', oldest=110, now=200)
        return self.db.execute(PASSENGER_LOCATION_SQL, dict(params, **changes)).fetchone()

    def test_owner_and_assignment(self):
        self.assertEqual(self.location(), (55.75, 37.61, 170))
        for field in ('passenger_id', 'order_id', 'driver_id'):
            self.assertIsNone(self.location(**{field: 'other'}))

    def test_status(self):
        for status in ('arrived', 'in_progress', 'completed', 'cancelled', 'accepted', 'new', 'no_driver_found'):
            self.db.execute('UPDATE orders SET status=?', (status,))
            self.assertEqual(self.location() is not None, status in ('arrived','in_progress'))

    def test_time(self):
        for timestamp in (109, 110, 200, 201):
            self.db.execute('UPDATE driver_locations SET recorded_at=?', (timestamp,))
            self.assertEqual(self.location() is not None, 110 <= timestamp <= 200)
        self.db.execute('UPDATE orders SET updated_at=195')
        self.db.execute('UPDATE driver_locations SET recorded_at=190')
        self.assertIsNone(self.location())

    def test_tenant(self):
        for city, branch in [('other','b'), ('c','other')]:
            self.db.execute('UPDATE driver_profiles SET city_id=?, branch_id=?', (city, branch))
            self.assertIsNone(self.location())

    def test_independent_assigned_driver_in_same_city(self):
        self.db.execute('UPDATE driver_profiles SET branch_id=NULL')
        self.assertIsNotNone(self.location())
        self.assertIsNone(self.location(passenger_id='other'))
        self.db.execute("UPDATE orders SET status='completed'")
        self.assertIsNone(self.location())

    def test_invalid_coordinates_are_hidden(self):
        for lat, lon in [(91, 37), (55, 181), (None, 37)]:
            self.db.execute('UPDATE driver_locations SET latitude=?,longitude=?', (lat, lon))
            self.assertIsNone(self.location())
