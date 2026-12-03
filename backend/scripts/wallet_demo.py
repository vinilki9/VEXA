"""LOCAL TEST ONLY. Never calls any bank or sends money.

From backend/: WALLET_PROVIDER=mock ENVIRONMENT=development python scripts/wallet_demo.py ...
  verify-driver <driver_uuid>
  confirm-payment <order_uuid> <provider_reference>
  finish-payout <payout_uuid> [fail]

Verification is intentionally an operator-only local CLI, not a public API.
"""
import argparse
from uuid import UUID
from app.config import settings
from app.database import SessionLocal
from app.models import DriverSettlementProfile, Order
from app.wallet_service import record_verified_electronic_payment, settle_demo_payout


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["verify-driver", "confirm-payment", "finish-payout"])
    parser.add_argument("object_id", type=UUID)
    parser.add_argument("extra", nargs="?")
    args = parser.parse_args()
    if settings.environment.lower() not in {"development", "dev", "test"} or settings.wallet_provider != "mock":
        parser.error("Only in local development/test with WALLET_PROVIDER=mock")
    with SessionLocal() as db:
        with db.begin():
            if args.operation == "verify-driver":
                profile = db.get(DriverSettlementProfile, args.object_id)
                if profile is None:
                    parser.error("No financial profile submitted")
                if profile.payment_type == "fleet_driver":
                    parser.error("Park settlements need a separate contract; not supported by mock")
                profile.verification_status = "verified"  # DEMO ONLY
            elif args.operation == "confirm-payment":
                if not args.extra:
                    parser.error("Add a mock provider reference")
                order = db.get(Order, args.object_id)
                if order is None:
                    parser.error("Order not found")
                amount = order.price_kopecks if order.price_kopecks is not None else order.price_rub * 100
                record_verified_electronic_payment(db, order_id=order.id, provider="mock",
                                                   provider_payment_id=args.extra, amount_kopecks=amount)
            elif args.operation == "finish-payout":
                settle_demo_payout(db, args.object_id, succeeded=args.extra != "fail")
    print("DEMO operation completed; no real money transferred")


if __name__ == "__main__":
    run()
