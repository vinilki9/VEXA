"""Opt-in concurrent manual assignment test, disposable Compose PostgreSQL only."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from app import organization_models
from app.config import settings
from app.database import engine
from app.dispatch_order_api import assign_order_to_driver, AssignDriverRequest
from app.legal_dispatch_models import LegalDispatchVerification
from app.models import Branch, City, DispatcherProfile, DriverLocation, DriverProfile, Order, User, Vehicle


@unittest.skipUnless(os.environ.get('VEXA_DISPOSABLE_PG_TEST') == '1', 'requires disposable PostgreSQL preflight')
class ConcurrentDispatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if (engine.dialect.name != 'postgresql' or engine.url.database != 'vexa_check'
            or engine.url.host != 'db' or engine.url.username != 'vexa_check'
            or settings.environment != 'development'):
            raise RuntimeError('Refusing to test outside the disposable Compose database')

    def test_two_manual_assignments_one_driver(self):
        tag=uuid4().hex[:12]
        now=datetime.now(timezone.utc)
        with Session(engine,autoflush=False) as db,db.begin():
            city=City(code='dispatch-'+tag,name='Test'); db.add(city);db.flush()
            branch=Branch(city_id=city.id,name='Test'); driver=User(username='driver-'+tag)
            dispatcher=User(username='support-'+tag); passenger=User(username='passenger-'+tag)
            db.add_all([branch,driver,dispatcher,passenger]);db.flush()
            db.add_all([DriverProfile(user_id=driver.id,city_id=city.id,branch_id=branch.id,is_online=True,is_active=True),
                        DispatcherProfile(user_id=dispatcher.id,branch_id=branch.id,role='dispatcher')]);db.flush()
            vehicle=Vehicle(driver_user_id=driver.id,city_id=city.id,make='Test',model='Test',color='Test',license_plate=tag)
            db.add_all([vehicle,DriverLocation(driver_user_id=driver.id,latitude=55.75,longitude=37.61,recorded_at=now,updated_at=now)]);db.flush()
            db.add(LegalDispatchVerification(driver_user_id=driver.id,vehicle_id=vehicle.id,checked_at=now-timedelta(seconds=1),
                    valid_until=now+timedelta(days=1),source_reference='fixture',verified_by='fixture',carrier_registry_confirmed=True,
                    carrier_permission_active=True,vehicle_registry_confirmed=True,vehicle_registered_to_carrier=True,driver_qualified=True,
                    driver_shift_compliant=True,waybill_compliant=True,insurance_verified=True,carrier_identity_ready_for_passenger=True,child_seats_compliant=True))
            orders=[Order(city_id=city.id,branch_id=branch.id,passenger_user_id=passenger.id,public_number=f'{tag}-{i}',
                    idempotency_key=str(uuid4()),customer_name='Test',customer_phone='000',pickup_address='A',destination_address='B',
                    pickup_latitude=55.75,pickup_longitude=37.61,status='accepted',payment_method='cash') for i in range(2)]
            db.add_all(orders);db.flush()
            order_ids=[o.id for o in orders]; driver_id=driver.id; vehicle_id=vehicle.id; dispatcher_id=dispatcher.id
        barrier=Barrier(2,timeout=15)
        def assign(order_id):
            with Session(engine,autoflush=False) as db:
                db.execute(text("SET LOCAL lock_timeout='10s'")); db.execute(text("SET LOCAL statement_timeout='15s'"))
                user=db.get(User,dispatcher_id)
                barrier.wait()
                try:
                    result=assign_order_to_driver(order_id,AssignDriverRequest(driver_user_id=driver_id,vehicle_id=vehicle_id),user,db)
                    return 200 if result['success'] else 500
                except HTTPException as error:
                    db.rollback(); return error.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(assign,order_ids)),[200,409])
        with Session(engine) as db:
            self.assertEqual(len(db.scalars(select(Order).where(Order.id.in_(order_ids),Order.status=='assigned')).all()),1)
