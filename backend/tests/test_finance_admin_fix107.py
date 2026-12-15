import unittest
from uuid import uuid4
from datetime import timedelta
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app import organization_models
from app.database import Base
from app.config import settings
from app.models import City, User, DriverProfile, DriverSettlementProfile, DriverWallet
from app.organization_access_models import AuditLog
from app.finance_admin_service import (list_profiles, list_payouts, driver_report, review_demo_profile)

class FinanceAdminTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://')
        Base.metadata.create_all(self.engine)
        self.db=Session(self.engine,autoflush=False)
        self.addCleanup(self.engine.dispose);self.addCleanup(self.db.close)
        old=settings.environment,settings.wallet_provider
        self.addCleanup(lambda: self.restore(old))
        settings.environment,settings.wallet_provider='development','mock'
        self.city=City(code='test',name='Test');self.actor=User(username='admin');self.driver=User(username='driver')
        self.db.add_all([self.city,self.actor,self.driver]);self.db.flush()
        self.db.add(DriverProfile(user_id=self.driver.id,city_id=self.city.id));self.db.flush()
        self.p=DriverSettlementProfile(driver_user_id=self.driver.id,payment_type='self_employed',provider_recipient_id='secret-test-token')
        self.db.add(self.p);self.db.flush();self.db.commit()
    def restore(self,old): settings.environment,settings.wallet_provider=old
    def review(self,**kwargs):
        args=dict(actor_id=self.actor.id,driver_id=self.driver.id,decision='verified',expected_type=self.p.payment_type,
                  expected_fleet_id=self.p.fleet_organization_id,expected_updated_at=self.p.updated_at,reason='Тестовый профиль')
        args.update(kwargs);return review_demo_profile(self.db,**args)
    def test_list_filters_and_no_secrets(self):
        self.assertEqual(len(list_profiles(self.db,payment_type='self_employed')['items']),1)
        self.assertEqual(list_profiles(self.db,payment_type='sole_proprietor')['items'],[])
        self.assertEqual(list_profiles(self.db,city_id=uuid4())['items'],[])
        self.assertNotIn('secret-test-token',str(driver_report(self.db,self.driver.id)))
        self.assertEqual(list_payouts(self.db)['items'],[])
    def test_review_and_audit(self):
        self.assertEqual(self.review()['verification_status'],'verified');self.db.commit()
        self.assertEqual(self.db.scalar(select(func.count(AuditLog.id))),1)
        self.assertEqual(driver_report(self.db,self.driver.id)['audit'][0]['after']['mode'],'mock')
        self.assertEqual(self.db.get(DriverWallet,self.driver.id).balance_kopecks,0)
        with self.assertRaises(HTTPException): self.review()
    def test_stale_review_rejected(self):
        with self.assertRaises(HTTPException) as ctx: self.review(expected_updated_at=self.p.updated_at-timedelta(seconds=1))
        self.assertEqual(ctx.exception.status_code,409)
        self.assertEqual(self.p.verification_status,'pending')
    def test_disabled_review(self):
        settings.wallet_provider='disabled'
        with self.assertRaises(HTTPException) as ctx: self.review()
        self.assertEqual(ctx.exception.status_code,403)
    def test_fleet_requires_active_link(self):
        self.p.payment_type='fleet_driver';self.db.commit()
        with self.assertRaises(HTTPException) as ctx: self.review()
        self.assertEqual(ctx.exception.status_code,409)
    def test_rejection(self):
        self.assertEqual(self.review(decision='rejected')['verification_status'],'rejected')
    def test_rollback_audit_and_decision(self):
        self.review();self.db.rollback()
        self.assertEqual(self.p.verification_status,'pending')
        self.assertEqual(self.db.scalar(select(func.count(AuditLog.id))),0)
