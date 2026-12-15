"""Exercise the actual card diagnostics without importing optional drivers."""
import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock


class OrderDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "app" / "dispatch_monitoring.py"
        names = {"utc", "location_state", "order_diagnostics", "search_delay_threshold", "stage_attention"}
        constants = {"SEARCH_STATUSES", "LOCATION_STATUSES", "LOCATION_MAX_AGE_SECONDS", "STAGE_ATTENTION_SECONDS"}
        body = []
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.FunctionDef) and node.name in names:
                for arg in node.args.args:
                    arg.annotation = None
                body.append(node)
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) in constants:
                body.append(node)
        self.scope = dict(datetime=datetime, timezone=timezone, timedelta=timedelta,
                          settings=SimpleNamespace(dispatch_search_timeout_seconds=180),
                          DriverProfile="profile", DriverLocation="location", live_driver_offer=MagicMock())
        exec(compile(ast.Module(body=body, type_ignores=[]), str(path), "exec"), self.scope)
        self.now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        self.order = SimpleNamespace(id=1, status="assigned", city_id=2, branch_id=4, driver_user_id=3,
                                    updated_at=self.now - timedelta(seconds=30),
                                    created_at=self.now - timedelta(seconds=240))
        self.profile = SimpleNamespace(city_id=2, branch_id=None)
        self.fix = SimpleNamespace(recorded_at=self.now - timedelta(seconds=10), latitude=55, longitude=37)

    def state(self):
        return self.scope["location_state"](self.order, self.profile, self.fix, self.now)

    def test_allowed_independent_driver_and_naive_time(self):
        self.fix.recorded_at = self.fix.recorded_at.replace(tzinfo=None)
        self.assertEqual(self.state()["state"], "fresh")
        self.assertEqual(self.state()["last_fix_at"].tzinfo, timezone.utc)

    def test_profile_outside_scope_does_not_expose_position_timestamp(self):
        for city, branch in [(5, None), (2, 5)]:
            self.profile.city_id, self.profile.branch_id = city, branch
            self.assertEqual(self.state(), {"state": "profile_mismatch"})

    def test_missing_assignment_or_fix(self):
        driver = self.order.driver_user_id
        self.order.driver_user_id = None
        self.assertEqual(self.state()["state"], "no_driver")
        self.order.driver_user_id = driver
        self.fix = None
        self.assertEqual(self.state()["state"], "no_fix")

    def test_coordinates_validation_and_relative_timestamps(self):
        for age, expected in [(-1, "future"), (31, "before_update"), (91, "stale"), (30, "fresh")]:
            with self.subTest(age=age):
                self.fix.recorded_at = self.now - timedelta(seconds=age)
                self.assertEqual(self.state()["state"], expected)
        self.fix.latitude = float("nan")
        self.assertEqual(self.state()["state"], "invalid")

    def test_search_details_use_current_offer_and_timeout(self):
        self.order.status = "accepted"
        fn = self.scope["order_diagnostics"]
        offers = self.scope["live_driver_offer"]
        offers.return_value = None
        db = MagicMock()
        self.assertEqual(fn(db, self.order, self.now)["search"]["phase"], "searching")
        self.assertFalse(fn(db, self.order, self.now)["search"]["late"])
        offer_expiry = self.now + timedelta(seconds=13)
        offers.return_value = SimpleNamespace(expires_at=offer_expiry)
        result = fn(db, self.order, self.now + timedelta(seconds=1))["search"]
        self.assertEqual(result["phase"], "awaiting_driver")
        self.assertEqual(result["offer_expires_at"], offer_expiry)
        self.assertTrue(result["late"])

    def test_completed_order_does_not_fetch_location_or_offer(self):
        self.order.status = "completed"
        db = MagicMock()
        self.assertEqual(self.scope["order_diagnostics"](db, self.order, self.now), {"checked_at": self.now})
        db.get.assert_not_called()
        self.scope["live_driver_offer"].assert_not_called()
