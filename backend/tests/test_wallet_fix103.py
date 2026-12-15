"""Isolated accounting regression tests: no live accounts or banking calls."""
import unittest
from decimal import Decimal
from uuid import uuid4
from sqlalchemy import create_engine, select, event
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app import organization_models
from app.database import Base
from app.config import Settings, settings
from app.models import (City, User, DriverProfile, DriverWallet, Order,
                        DriverPayoutMethod, DriverPayoutRequest, DriverSettlementProfile, DriverWalletTransaction)
from app.wallet_service import (create_completed_trip_finance, record_verified_electronic_payment,
                                settle_demo_payout, create_mock_payout_request)


class WalletTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        @event.listens_for(self.engine, 'connect')
        def fk_on(connection, _):
            connection.execute('PRAGMA foreign_keys=ON')
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, autoflush=False)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.db.close)
        self.old = settings.environment, settings.wallet_provider
        self.addCleanup(self.restore)
        settings.environment, settings.wallet_provider = 'development', 'mock'
        self.city = City(code='test', name='Test')
        self.user = User(username='test-driver')
        self.db.add_all([self.city, self.user]); self.db.flush()
        self.profile = DriverProfile(user_id=self.user.id, city_id=self.city.id)
        self.db.add(self.profile); self.db.flush()
        self.wallet = self.db.get(DriverWallet, self.user.id)

    def restore(self):
        settings.environment, settings.wallet_provider = self.old

    def ride(self, method='card', status='completed', amount=100000):
        row = Order(public_number=str(uuid4()), idempotency_key=str(uuid4()), city_id=self.city.id,
                    driver_user_id=self.user.id, customer_name='Test', customer_phone='000',
                    pickup_address='A', destination_address='B', status=status,
                    payment_method=method, price_kopecks=amount)
        self.db.add(row); self.db.flush(); return row

    def complete(self, row):
        row.status = 'completed'; self.db.flush()
        create_completed_trip_finance(self.db, row, self.user, self.profile)
        self.db.flush()

    def confirm(self, row, ref='test-payment'):
        result = record_verified_electronic_payment(self.db, order_id=row.id, provider='mock',
                 provider_payment_id=ref, amount_kopecks=row.price_kopecks)
        self.db.flush(); return result

    def reserve(self, amount=90000):
        method = DriverPayoutMethod(driver_user_id=self.user.id, method_type='card', provider='mock',
                    provider_method_id=str(uuid4()), masked_details='0000', display_label='Mock')
        self.db.add(method)
        self.db.add(DriverSettlementProfile(driver_user_id=self.user.id,
                    payment_type='self_employed', verification_status='verified'))
        self.db.flush()
        self.method = method
        self.key = str(uuid4())
        result = create_mock_payout_request(self.db, driver_id=self.user.id,
                    amount_kopecks=amount, payout_method_id=method.id, idempotency_key=self.key)
        from uuid import UUID
        return self.db.get(DriverPayoutRequest, UUID(result['id']))

    def test_reservation_idempotency_and_limit(self):
        ride = self.ride(); self.complete(ride); self.confirm(ride)
        payout = self.reserve()
        repeat = create_mock_payout_request(self.db, driver_id=self.user.id, amount_kopecks=90000,
                    payout_method_id=self.method.id, idempotency_key=self.key)
        self.assertEqual(repeat['id'], str(payout.id))
        self.assertEqual(self.wallet.reserved_kopecks, 90000)
        with self.assertRaises(HTTPException):
            create_mock_payout_request(self.db, driver_id=self.user.id, amount_kopecks=1000,
                    payout_method_id=self.method.id, idempotency_key=str(uuid4()))

    def test_fleet_payout_blocked(self):
        ride = self.ride(); self.complete(ride); self.confirm(ride)
        self.reserve(1000)
        profile = self.db.get(DriverSettlementProfile, self.user.id)
        profile.payment_type = 'fleet_driver'; self.db.flush()
        with self.assertRaises(HTTPException) as ctx:
            create_mock_payout_request(self.db, driver_id=self.user.id, amount_kopecks=1000,
                    payout_method_id=self.method.id, idempotency_key=str(uuid4()))
        self.assertEqual(ctx.exception.status_code, 403)

    def test_zero_wallet(self):
        self.assertEqual((self.wallet.balance_kopecks, self.wallet.reserved_kopecks), (0, 0))

    def test_completion_then_confirmation_and_duplicates(self):
        ride = self.ride(); self.complete(ride)
        self.assertEqual(self.wallet.balance_kopecks, 0)
        self.assertTrue(self.confirm(ride)); self.assertEqual(self.wallet.balance_kopecks, 90000)
        self.assertFalse(self.confirm(ride)); self.complete(ride)
        self.assertEqual(self.wallet.balance_kopecks, 90000)

    def test_confirmation_then_completion(self):
        ride = self.ride(status='in_progress', method='sbp'); self.confirm(ride)
        self.assertEqual(self.wallet.balance_kopecks, 0)
        self.complete(ride); self.assertEqual(self.wallet.balance_kopecks, 90000)

    def test_changed_fare_is_not_credited(self):
        ride = self.ride(status='in_progress'); self.confirm(ride)
        ride.price_kopecks = 200000; self.complete(ride)
        self.assertEqual(self.wallet.balance_kopecks, 0)

    def test_mock_receipt_cannot_credit_when_disabled(self):
        ride = self.ride(status='in_progress'); self.confirm(ride)
        settings.wallet_provider = 'disabled'; self.complete(ride)
        self.assertEqual(self.wallet.balance_kopecks, 0)

    def test_cash_only_commission(self):
        self.complete(self.ride(method='cash')); self.assertEqual(self.wallet.balance_kopecks, -10000)
        self.complete(self.ride(method='driver_transfer')); self.assertEqual(self.wallet.balance_kopecks, -20000)

    def test_cash_after_reservation_success(self):
        ride = self.ride(); self.complete(ride); self.confirm(ride)
        payout = self.reserve(); self.complete(self.ride(method='cash'))
        self.assertEqual((self.wallet.balance_kopecks, self.wallet.reserved_kopecks), (80000,90000))
        settle_demo_payout(self.db, payout.id, succeeded=True); self.db.flush()
        self.assertEqual((self.wallet.balance_kopecks, self.wallet.reserved_kopecks), (-10000,0))
        settle_demo_payout(self.db, payout.id, succeeded=True); self.db.flush()
        self.assertEqual(self.wallet.balance_kopecks, -10000)

    def test_cash_after_reservation_failure(self):
        ride = self.ride(); self.complete(ride); self.confirm(ride)
        payout = self.reserve(); self.complete(self.ride(method='cash'))
        settle_demo_payout(self.db, payout.id, succeeded=False); self.db.flush()
        self.assertEqual((self.wallet.balance_kopecks, self.wallet.reserved_kopecks), (80000,0))
        self.assertEqual(payout.status,'failed')

    def test_wrong_amount_and_reused_reference(self):
        ride = self.ride(); self.complete(ride)
        with self.assertRaises(HTTPException):
            record_verified_electronic_payment(self.db, order_id=ride.id, provider='mock',
                          provider_payment_id='wrong', amount_kopecks=1)
        self.confirm(ride)
        with self.assertRaises(HTTPException): self.confirm(self.ride())

    def test_mock_disabled(self):
        ride = self.ride(); self.complete(ride); self.confirm(ride); payout = self.reserve()
        settings.wallet_provider = 'disabled'
        with self.assertRaises(HTTPException): self.confirm(self.ride())
        with self.assertRaises(HTTPException): settle_demo_payout(self.db, payout.id, succeeded=True)

    def test_settings_mock_only_development(self):
        for environment in ['production','prod','staging','test']:
            with self.assertRaises(ValueError):
                Settings(_env_file=None, environment=environment, wallet_provider='mock')
        self.assertEqual(Settings(_env_file=None, environment='development', wallet_provider='mock').wallet_provider,'mock')

    def test_unconfigured_provider_rejected_in_all_modes(self):
        ride = self.ride(); self.complete(ride)
        for mode in ('mock', 'disabled'):
            settings.wallet_provider = mode
            with self.assertRaises(HTTPException) as ctx:
                record_verified_electronic_payment(self.db, order_id=ride.id, provider='tochka',
                    provider_payment_id='unverified', amount_kopecks=100000)
            self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(self.wallet.balance_kopecks, 0)

    def test_reconciliation_success_and_detects_corruption(self):
        from app.wallet_reconcile import reconcile
        ride = self.ride(); self.complete(ride); self.confirm(ride)
        payout = self.reserve(50000)
        self.db.flush()
        report = reconcile(self.db)
        for name in ('missing_wallets','balance_ledger_mismatches','reserve_ledger_mismatches',
                     'reserve_request_mismatches','credits_without_matching_finance_or_payment',
                     'confirmed_completed_awaiting_credit'):
            self.assertEqual(report[name], 0, name)
        self.assertEqual(report['mock_confirmations'], 1)
        self.assertEqual(report['mock_payouts'], 1)
        self.wallet.balance_kopecks += 1
        self.wallet.reserved_kopecks += 1
        self.db.flush()
        report = reconcile(self.db)
        self.assertEqual(report['balance_ledger_mismatches'], 1)
        self.assertEqual(report['reserve_ledger_mismatches'], 1)
        self.assertEqual(report['reserve_request_mismatches'], 1)

    def test_reconciliation_flags_changed_fare(self):
        from app.wallet_reconcile import reconcile
        ride = self.ride(status='in_progress'); self.confirm(ride)
        ride.price_kopecks = 200000; self.complete(ride)
        self.assertEqual(reconcile(self.db)['confirmed_completed_awaiting_credit'], 1)

    def test_cached_wallet_is_refreshed_under_lock(self):
        from app.wallet_service import get_locked_wallet
        from sqlalchemy import update
        self.db.execute(update(DriverWallet).where(DriverWallet.driver_user_id == self.user.id)
                        .values(balance_kopecks=3000).execution_options(synchronize_session=False))
        self.assertEqual(self.wallet.balance_kopecks, 0)
        self.assertEqual(get_locked_wallet(self.db, self.user.id).balance_kopecks, 3000)

if __name__ == '__main__': unittest.main()
