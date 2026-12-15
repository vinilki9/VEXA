"""Replayed driver decisions must not create another history record or offer.

Use the actual handlers with a recording session, independent of optional
providers. The normal assignment path is covered by test_automatic_dispatch.
"""
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock


def handler(name):
    source = Path(__file__).resolve().parents[1] / "app" / "driver_api.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    function = next(f for f in tree.body if getattr(f, "name", "") == name)
    function.decorator_list.clear()
    function.args.defaults.clear()
    for arg in function.args.args:
        arg.annotation = None
    scope = dict(get_driver_profile=MagicMock(), select=MagicMock(), DriverOrderOffer=MagicMock(),
                 Order=MagicMock(), Vehicle=MagicMock(), DRIVER_OFFER_ACTIVE_ORDER_STATUSES=("assigned", "arrived", "in_progress"),
                 driver_order_response=lambda order, car, db=None: {"status": order.status},
                 HTTPException=lambda code, reason: ValueError(code))
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), "exec"), scope)
    return scope[name]


class OfferRetryTests(unittest.TestCase):
    def call(self, action, offer_status, owner=7, status="assigned"):
        order = SimpleNamespace(driver_user_id=owner, id=1, vehicle_id=5, status=status)
        db = MagicMock()
        db.scalar.side_effect = [1, order, SimpleNamespace(status=offer_status)]
        try:
            return handler(action + "_driver_order_offer")(9, SimpleNamespace(id=7), db)
        finally:
            db.commit.assert_not_called()
            db.add.assert_not_called()

    def test_repeat_accept_returns_current_trip(self):
        for status in ("assigned", "arrived", "in_progress"):
            with self.subTest(status=status):
                self.assertEqual(self.call("accept", "accepted", status=status)["order"]["status"], status)

    def test_repeat_reject_acknowledges_original_decision(self):
        self.assertTrue(self.call("reject", "rejected")["rejected"])

    def test_opposite_action_cannot_reverse_decision(self):
        for action, state in [("accept", "rejected"), ("reject", "accepted")]:
            with self.assertRaisesRegex(ValueError, "409"):
                self.call(action, state)

    def test_stale_accept_does_not_reopen_a_trip(self):
        for owner, status in [(8, "assigned"), (7, "completed")]:
            with self.assertRaisesRegex(ValueError, "409"):
                self.call("accept", "accepted", owner, status)
