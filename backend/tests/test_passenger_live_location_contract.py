import sqlite3
import unittest
from app.passenger_live_location_queries import (
    DISPATCH_PASSENGER_LOCATIONS_SQL,
    DRIVER_PASSENGER_LOCATION_SQL,
    PASSENGER_LOCATION_DELETE_OWNER_SQL,
    PASSENGER_LOCATION_UPSERT_SQL,
)


class PassengerLiveLocationContractTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE cities(id TEXT PRIMARY KEY, code TEXT);
            CREATE TABLE orders(
                id TEXT PRIMARY KEY, public_number TEXT, passenger_user_id TEXT,
                driver_user_id TEXT, city_id TEXT, branch_id TEXT, status TEXT, updated_at INTEGER
            );
            CREATE TABLE driver_profiles(user_id TEXT PRIMARY KEY, city_id TEXT, branch_id TEXT);
            CREATE TABLE passenger_order_locations(
                order_id TEXT PRIMARY KEY, passenger_user_id TEXT, driver_user_id TEXT,
                latitude REAL, longitude REAL, accuracy_meters REAL, updated_at INTEGER
            );
            INSERT INTO cities VALUES ('city-1','obolensk');
            INSERT INTO orders VALUES ('order-1','OB-001','passenger-1','driver-1','city-1','branch-1','assigned',100);
            INSERT INTO driver_profiles VALUES ('driver-1','city-1','branch-1');
        """)
        self.upsert(55.01, 37.11, 150)

    def upsert(self, latitude, longitude, updated_at):
        self.db.execute(PASSENGER_LOCATION_UPSERT_SQL, {
            "order_id": "order-1", "passenger_id": "passenger-1", "driver_id": "driver-1",
            "latitude": latitude, "longitude": longitude, "accuracy": 8.0, "updated_at": updated_at,
        })
        self.db.commit()

    def driver_location(self, **changes):
        params = {"order_id": "order-1", "driver_id": "driver-1", "oldest": 110, "now": 200}
        params.update(changes)
        return self.db.execute(DRIVER_PASSENGER_LOCATION_SQL, params).fetchone()

    def dispatch_locations(self, **changes):
        params = {"city_id": "city-1", "branch_id": "branch-1", "oldest": 110, "now": 200}
        params.update(changes)
        return self.db.execute(DISPATCH_PASSENGER_LOCATIONS_SQL, params).fetchall()

    def test_only_assigned_driver_can_read_active_order(self):
        self.assertEqual(self.driver_location()[:2], (55.01, 37.11))
        self.assertIsNone(self.driver_location(driver_id="other-driver"))
        self.assertIsNone(self.driver_location(order_id="other-order"))
        for status in ("new", "accepted", "completed", "cancelled", "no_driver_found"):
            self.db.execute("UPDATE orders SET status=?", (status,))
            self.assertIsNone(self.driver_location(), status)
            self.db.execute("UPDATE orders SET status='assigned'")

    def test_driver_tenant_and_order_update_boundary(self):
        self.db.execute("UPDATE driver_profiles SET branch_id='other-branch'")
        self.assertIsNone(self.driver_location())
        self.db.execute("UPDATE driver_profiles SET branch_id='branch-1'")
        self.db.execute("UPDATE orders SET updated_at=180")
        self.assertIsNone(self.driver_location())

    def test_dispatcher_sees_only_branch_and_city_scope(self):
        self.assertEqual(len(self.dispatch_locations()), 1)
        self.assertEqual(len(self.dispatch_locations(branch_id=None)), 1)  # chief dispatcher, same city
        self.assertEqual(len(self.dispatch_locations(branch_id="other-branch")), 0)
        self.assertEqual(len(self.dispatch_locations(city_id="other-city")), 0)

    def test_location_ttl_and_coordinate_validation(self):
        self.assertIsNone(self.driver_location(oldest=151))
        self.db.execute("UPDATE passenger_order_locations SET latitude=91")
        self.assertIsNone(self.driver_location())

    def test_revoke_serializes_with_share_on_order_lock(self):
        import ast
        from pathlib import Path
        tree = ast.parse((Path(__file__).resolve().parents[1] / "app/passenger_location_api.py").read_text(encoding="utf-8"))
        for name in ("share_passenger_location", "stop_passenger_location_sharing"):
            fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
            locks = [n for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "with_for_update"]
            self.assertTrue(locks, name)

    def test_upsert_refreshes_and_passenger_can_revoke(self):
        self.upsert(55.02, 37.12, 160)
        self.assertEqual(self.driver_location()[0:2], (55.02, 37.12))
        self.db.execute(PASSENGER_LOCATION_DELETE_OWNER_SQL, {
            "order_id": "order-1", "passenger_id": "other-passenger"
        })
        self.assertIsNotNone(self.driver_location())
        self.db.execute(PASSENGER_LOCATION_DELETE_OWNER_SQL, {
            "order_id": "order-1", "passenger_id": "passenger-1"
        })
        self.assertIsNone(self.driver_location())


if __name__ == "__main__":
    unittest.main()
