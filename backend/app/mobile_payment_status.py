"""Read-only passenger payment state. Never initiates a payment."""
from app.config import settings


def passenger_payment_state(order, receipt):
    if order.payment_method not in ("card", "sbp"):
        return "external_unverified"
    if settings.environment.strip().lower() != "development" or settings.wallet_provider != "mock":
        return "disabled"
    expected = order.price_kopecks if order.price_kopecks is not None else (
        order.price_rub * 100 if order.price_rub is not None else None)
    if receipt is None:
        return "mock_pending"
    if receipt.provider != "mock" or expected is None or expected != receipt.amount_kopecks:
        return "review_required"
    return "mock_confirmed"
