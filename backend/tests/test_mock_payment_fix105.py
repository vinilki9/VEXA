"""End-to-end local adapter tests: isolated SQLite, no bank/network access."""
import asyncio
from uuid import uuid4

import unittest
from fastapi import HTTPException
from app.config import settings
from app.mock_payment_provider import MockPaymentProvider
from app.mock_payment_workflow import accept_mock_callback, advance_mock_payout
from app.wallet_reconcile import reconcile
import test_wallet_fix103 as wallet_tests


class MockPaymentTests(unittest.TestCase):
    def setUp(self):
        self.case = wallet_tests.WalletTests()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()

    def test_signed_payment_and_duplicate(self):
        case = self.case
        adapter = MockPaymentProvider()
        ride = case.ride(); case.complete(ride)
        body, headers = adapter.simulate_payment(ride.id, 100000)
        assert asyncio.run(accept_mock_callback(case.db, adapter, body, headers))
        assert not asyncio.run(accept_mock_callback(case.db, adapter, body, headers))
        case.db.flush()
        assert case.wallet.balance_kopecks == 90000
        assert reconcile(case.db)['balance_ledger_mismatches'] == 0


    def test_payment_before_completion(self):
        case = self.case; adapter = MockPaymentProvider()
        ride = case.ride(status='in_progress', method='sbp')
        body, headers = adapter.simulate_payment(ride.id, 100000)
        assert asyncio.run(accept_mock_callback(case.db, adapter, body, headers))
        assert case.wallet.balance_kopecks == 0
        case.complete(ride)
        assert case.wallet.balance_kopecks == 90000


    def check_nonfinal_payment_rejected(self, status):
        case = self.case; adapter = MockPaymentProvider()
        ride = case.ride(); case.complete(ride)
        body, headers = adapter.simulate_payment(ride.id, 100000, status=status)
        with self.assertRaises(ValueError):
            asyncio.run(accept_mock_callback(case.db, adapter, body, headers))
        assert case.wallet.balance_kopecks == 0


    def test_tampering_and_wrong_amount(self):
        case = self.case; adapter = MockPaymentProvider()
        ride = case.ride(); case.complete(ride)
        body, headers = adapter.simulate_payment(ride.id, 100000)
        with self.assertRaises(ValueError):
            asyncio.run(accept_mock_callback(case.db, adapter, body.replace(b'100000', b'200000'), headers))
        with self.assertRaises(ValueError):
            asyncio.run(accept_mock_callback(case.db, adapter, body, {}))
        with self.assertRaises(ValueError):
            asyncio.run(accept_mock_callback(case.db, MockPaymentProvider(), body, headers))
        bad_body, bad_headers = adapter.simulate_payment(ride.id, 50000)
        with self.assertRaises(HTTPException):
            asyncio.run(accept_mock_callback(case.db, adapter, bad_body, bad_headers))
        assert case.wallet.balance_kopecks == 0


    def check_payout_workflow(self, final, expected):
        case = self.case; adapter = MockPaymentProvider()
        ride = case.ride(); case.complete(ride)
        body, headers = adapter.simulate_payment(ride.id, 100000)
        asyncio.run(accept_mock_callback(case.db, adapter, body, headers))
        payout = case.reserve(50000)
        assert asyncio.run(advance_mock_payout(case.db, adapter, payout.id)) == 'processing'
        assert payout.status == 'processing' and case.wallet.reserved_kopecks == 50000
        # Missing provider state after restart must not cause resubmission/release.
        restarted = MockPaymentProvider()
        assert asyncio.run(advance_mock_payout(case.db, restarted, payout.id)) == 'unknown'
        assert payout.status == 'processing' and case.wallet.reserved_kopecks == 50000
        assert asyncio.run(restarted.get_payout(payout.provider_payout_id)).status == 'unknown'
        adapter.simulate_payout_status(payout.provider_payout_id, final)
        assert asyncio.run(advance_mock_payout(case.db, adapter, payout.id)) == final
        assert asyncio.run(advance_mock_payout(case.db, adapter, payout.id)) == final
        assert case.wallet.balance_kopecks == expected and case.wallet.reserved_kopecks == 0
        report = reconcile(case.db)
        assert report['balance_ledger_mismatches'] == report['reserve_request_mismatches'] == 0


    def test_payout_idempotency_conflict(self):
        adapter = MockPaymentProvider(); pid = uuid4()
        args = dict(payout_id=pid, recipient_token='mock-recipient', amount_kopecks=1000)
        first = asyncio.run(adapter.create_payout(**args))
        assert asyncio.run(adapter.create_payout(**args)) == first
        with self.assertRaises(ValueError):
            asyncio.run(adapter.create_payout(**{**args, 'amount_kopecks': 2000}))
        adapter.simulate_payout_status(first.external_id, 'completed')
        with self.assertRaises(ValueError):
            adapter.simulate_payout_status(first.external_id, 'failed')


    def check_disabled_mode(self, environment, provider):
        case = self.case; adapter = MockPaymentProvider()
        ride = case.ride(); body, headers = adapter.simulate_payment(ride.id, 100000)
        settings.environment, settings.wallet_provider = environment, provider
        with self.assertRaises(HTTPException):
            MockPaymentProvider()
        with self.assertRaises(HTTPException):
            asyncio.run(accept_mock_callback(case.db, adapter, body, headers))
        with self.assertRaises(HTTPException):
            asyncio.run(advance_mock_payout(case.db, adapter, uuid4()))

    def test_pending_payment(self):
        self.check_nonfinal_payment_rejected('pending')

    def test_failed_payment(self):
        self.check_nonfinal_payment_rejected('failed')

    def test_successful_payout(self):
        self.check_payout_workflow('completed', 40000)

    def test_failed_payout(self):
        self.check_payout_workflow('failed', 90000)

    def test_production_blocked(self):
        self.check_disabled_mode('production', 'mock')

    def test_provider_disabled(self):
        self.check_disabled_mode('development', 'disabled')
