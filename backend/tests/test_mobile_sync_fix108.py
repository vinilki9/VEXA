from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from app.config import settings
from app.mobile_payment_status import passenger_payment_state


def order(method="card", amount=10000):
    return SimpleNamespace(payment_method=method, price_kopecks=amount, price_rub=None)


def test_production_never_calls_mock_paid():
    with patch.object(settings, "environment", "production"), patch.object(settings, "wallet_provider", "disabled"):
        assert passenger_payment_state(order(), SimpleNamespace(provider="mock", amount_kopecks=10000)) == "disabled"


def test_mock_states():
    with patch.object(settings, "environment", "development"), patch.object(settings, "wallet_provider", "mock"):
        assert passenger_payment_state(order(), None) == "mock_pending"
        assert passenger_payment_state(order(), SimpleNamespace(provider="mock", amount_kopecks=10000)) == "mock_confirmed"
        assert passenger_payment_state(order(), SimpleNamespace(provider="mock", amount_kopecks=1)) == "review_required"
        assert passenger_payment_state(order(), SimpleNamespace(provider="unknown", amount_kopecks=10000)) == "review_required"


def test_cash_is_not_a_bank_confirmation():
    assert passenger_payment_state(order("cash"), None) == "external_unverified"
    assert passenger_payment_state(order("driver_transfer"), None) == "external_unverified"
