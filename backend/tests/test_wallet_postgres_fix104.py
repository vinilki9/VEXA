"""Opt-in concurrent transaction tests on the disposable migrated PostgreSQL DB.
Never run on a live or restored customer database. The isolated preflight invokes
this file after Alembic upgrade. No tests run unless the explicit guard is set.
"""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
from sqlalchemy import select, text, func
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app import organization_models
from app.config import settings
from app.database import engine
from app.models import (City, User, DriverProfile, DriverWallet, Order, DriverPayoutMethod,
                        DriverSettlementProfile, DriverPayoutRequest, DriverWalletTransaction)
from app.wallet_service import (create_completed_trip_finance, record_verified_electronic_payment,
                                create_mock_payout_request, settle_demo_payout)


@unittest.skipUnless(os.environ.get('VEXA_DISPOSABLE_PG_TEST') == '1', 'requires isolated PostgreSQL preflight')
class ConcurrentWalletTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if (engine.dialect.name != 'postgresql' or engine.url.database != 'vexa_check'
            or engine.url.host != 'db' or engine.url.username != 'vexa_check'
            or settings.wallet_provider != 'mock' or settings.environment != 'development'):
            raise RuntimeError('Refusing to test outside the disposable Compose database')

    def setUp(self):
        tag = uuid4().hex[:12]
        with Session(engine, autoflush=False) as db, db.begin():
            city = City(code=tag, name='Test '+tag)
            user = User(username='test-'+tag)
            db.add_all([city,user]); db.flush()
            profile = DriverProfile(user_id=user.id, city_id=city.id)
            db.add(profile); db.flush()
            row = Order(public_number=tag, idempotency_key=str(uuid4()), city_id=city.id,
                        driver_user_id=user.id, customer_name='Test', customer_phone='000',
                        pickup_address='A', destination_address='B', status='completed',
                        payment_method='card', price_kopecks=100000)
            method = DriverPayoutMethod(driver_user_id=user.id, method_type='card', provider='mock',
                        provider_method_id=tag, masked_details='0000', display_label='Test')
            db.add_all([row,method,DriverSettlementProfile(driver_user_id=user.id,
                          payment_type='self_employed', verification_status='verified')]); db.flush()
            create_completed_trip_finance(db,row,user,profile)
            self.driver_id,self.order_id,self.method_id = user.id,row.id,method.id
            self.ref = tag

    def parallel(self, callback):
        barrier = Barrier(2, timeout=15)
        def worker(i):
            try:
                with Session(engine, autoflush=False) as db, db.begin():
                    db.execute(text("SET LOCAL lock_timeout = '10s'"))
                    db.execute(text("SET LOCAL statement_timeout = '15s'"))
                    # Intentionally cache the balance before competing for the lock.
                    cached = db.get(DriverWallet,self.driver_id)
                    barrier.wait()
                    return callback(db,i)
            except HTTPException as error:
                return error.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(worker, range(2)))

    def confirm(self, db, i=0):
        return record_verified_electronic_payment(db, order_id=self.order_id, provider='mock',
                    provider_payment_id=self.ref, amount_kopecks=100000)

    def test_concurrent_confirmation_credits_once(self):
        self.assertCountEqual(self.parallel(self.confirm), [True,False])
        with Session(engine) as db:
            self.assertEqual(db.get(DriverWallet,self.driver_id).balance_kopecks,90000)
            self.assertEqual(db.scalar(select(func.count()).select_from(DriverWalletTransaction).where(
                DriverWalletTransaction.driver_user_id==self.driver_id)),1)

    def test_concurrent_withdrawals_cannot_overreserve(self):
        with Session(engine,autoflush=False) as db, db.begin(): self.confirm(db)
        def reserve(db,i):
            create_mock_payout_request(db, driver_id=self.driver_id, amount_kopecks=60000,
                payout_method_id=self.method_id,idempotency_key=str(uuid4()))
            return 201
        self.assertCountEqual(self.parallel(reserve),[201,409])
        with Session(engine) as db:
            self.assertEqual(db.get(DriverWallet,self.driver_id).reserved_kopecks,60000)
            payout = db.scalar(select(DriverPayoutRequest).where(DriverPayoutRequest.driver_user_id==self.driver_id))
            payout_id = payout.id
        def settle(db,i):
            settle_demo_payout(db,payout_id,succeeded=True)
            return 200
        self.assertEqual(self.parallel(settle),[200,200])
        with Session(engine) as db:
            wallet=db.get(DriverWallet,self.driver_id)
            self.assertEqual((wallet.balance_kopecks,wallet.reserved_kopecks),(30000,0))
            self.assertEqual(db.get(DriverPayoutRequest,payout_id).status,'completed')
