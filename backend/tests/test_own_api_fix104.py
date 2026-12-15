"""Provider-free service tests, isolated SQLite only."""
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.database import Base
from app import models as m, organization_models
from app.driver_order_offer_models import DriverOrderOffer
from app.own_api_service import passenger_snapshot, driver_snapshot
from app.driver_application_service import create_application, review_application, DriverApplication


class OwnAPITests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        @event.listens_for(self.engine, 'connect')
        def fk(conn, _): conn.execute('PRAGMA foreign_keys=ON')
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, autoflush=False)
        self.city = m.City(code='test', name='Test')
        self.p, self.other, self.d, self.admin = [m.User(username=x) for x in ('p','other','driver','admin')]
        self.db.add_all([self.city,self.p,self.other,self.d,self.admin]); self.db.flush()
        self.db.add_all([m.PassengerProfile(user_id=self.p.id), m.PassengerProfile(user_id=self.other.id)]); self.db.flush()
        self.profile = m.DriverProfile(user_id=self.d.id,city_id=self.city.id,is_online=True)
        self.db.add(self.profile); self.db.flush()
        self.now=datetime.now(timezone.utc)
        self.order = m.Order(public_number='123',city_id=self.city.id,driver_user_id=self.d.id,passenger_user_id=self.p.id,customer_name='Test',customer_phone='000',pickup_address='A',destination_address='B',idempotency_key='123',status='assigned',payment_method='card',price_kopecks=10000,updated_at=self.now-timedelta(seconds=5))
        self.fix=m.DriverLocation(driver_user_id=self.d.id,latitude=55.0,longitude=37.0,recorded_at=self.now,updated_at=self.now)
        self.db.add_all([self.order,self.fix]); self.db.commit()
    def tearDown(self): self.db.close(); self.engine.dispose()
    def snap(self): return passenger_snapshot(self.db,self.p.id,self.order.id,self.now)
    def test_route49_visibility(self):
        from app.live_route49 import RouteUpdate, publish_route
        payload = RouteUpdate(status='assigned', points=[(55,37),(55.01,37.01)])
        publish_route(self.db,self.d.id,self.order.id,payload,self.now)
        self.assertEqual(self.snap()['driver_route']['points'],[[55,37],[55.01,37.01]])
        self.assertIsNone(passenger_snapshot(self.db,self.p.id,self.order.id,self.now+timedelta(seconds=21))['driver_route'])
        with self.assertRaises(HTTPException): publish_route(self.db,self.other.id,self.order.id,payload,self.now)
        self.order.status='arrived'; self.db.commit()
        self.assertIsNone(self.snap()['driver_route'])
        with self.assertRaises(HTTPException): publish_route(self.db,self.d.id,self.order.id,payload,self.now)

    def test_route51_eta_visibility(self):
        from app.live_route49 import RouteUpdate, publish_route
        from pydantic import ValidationError
        payload = RouteUpdate(status='assigned', points=[(55,37),(55.01,37.01)], remaining_meters=1200, eta_seconds=240)
        publish_route(self.db,self.d.id,self.order.id,payload,self.now)
        self.assertEqual(self.snap()['driver_route']['eta_seconds'],240)
        self.assertEqual(self.snap()['driver_route']['remaining_meters'],1200)
        with self.assertRaises(ValidationError): RouteUpdate(status='assigned',points=[],eta_seconds=-1)
        with self.assertRaises(ValidationError): RouteUpdate(status='assigned',points=[],remaining_meters=float('nan'))
        publish_route(self.db,self.d.id,self.order.id,RouteUpdate(status='assigned',points=[]),self.now)
        self.assertIsNone(self.snap()['driver_route'])

    def test_route49_invalid_coordinates(self):
        from app.live_route49 import RouteUpdate
        from pydantic import ValidationError
        with self.assertRaises(ValidationError): RouteUpdate(status='assigned',points=[(91,37)])

    def test_location_owner(self): self.assertEqual(self.snap()['driver_location']['latitude'],55)
    def test_live_identity_and_relative_expiry(self):
        result = self.snap()
        self.assertEqual(result['driver_id'], str(self.d.id))
        ttl = result['driver_location']['valid_for_ms']
        self.assertGreater(ttl, 0)
        later = passenger_snapshot(self.db, self.p.id, self.order.id, self.now + timedelta(seconds=2))
        self.assertEqual(later['driver_location']['valid_for_ms'], ttl - 2000)
    def test_terminal_live_has_no_driver_identity(self):
        self.order.status = 'completed'; self.db.commit()
        self.assertIsNone(self.snap()['driver_id'])
        self.assertIsNone(self.snap()['driver_location'])
    def test_other_passenger(self):
        with self.assertRaises(HTTPException) as ctx: passenger_snapshot(self.db,self.other.id,self.order.id,self.now)
        self.assertEqual(ctx.exception.status_code,404)
    def test_terminal_order(self):
        self.order.status='completed';self.db.commit();self.assertIsNone(self.snap()['driver_location'])
    def test_stale_location(self):
        self.assertIsNone(passenger_snapshot(self.db,self.p.id,self.order.id,self.now+timedelta(seconds=91))['driver_location'])
    def test_future_location(self):
        self.assertIsNone(passenger_snapshot(self.db,self.p.id,self.order.id,self.now-timedelta(seconds=1))['driver_location'])
    def test_disabled_driver(self):
        self.d.is_active=False;self.db.commit();self.assertIsNone(self.snap()['driver_location'])
    def test_location_before_assignment(self):
        self.order.updated_at=self.now+timedelta(seconds=1);self.db.commit();self.assertIsNone(self.snap()['driver_location'])
    def test_driver_snapshot(self):
        self.assertEqual(driver_snapshot(self.db,self.d.id,self.now)['orders'][0]['order_id'],str(self.order.id))
    def test_offer_visible_only_to_assigned_driver(self):
        self.order.status='accepted';self.order.driver_user_id=None
        vehicle=m.Vehicle(driver_user_id=self.d.id,city_id=self.city.id,make='A',model='B',color='C',license_plate='123');self.db.add(vehicle);self.db.flush()
        self.db.add(DriverOrderOffer(order_id=self.order.id,driver_user_id=self.d.id,vehicle_id=vehicle.id,attempt_number=1,expires_at=self.now+timedelta(seconds=15)));self.db.commit()
        self.assertEqual(len(driver_snapshot(self.db,self.d.id,self.now)['offers']),1)
        self.assertEqual(driver_snapshot(self.db,self.d.id,self.now+timedelta(seconds=16))['offers'],[])
        self.profile.is_online=False;self.db.commit();self.assertEqual(driver_snapshot(self.db,self.d.id,self.now)['offers'],[])
    def test_application_idempotency_and_review(self):
        a=create_application(self.db,self.p.id,self.city.id,'Test','self_employed');self.assertEqual(a.status,'new')
        self.assertEqual(create_application(self.db,self.p.id,self.city.id,'Test','self_employed').user_id,a.user_id)
        with self.assertRaises(HTTPException): create_application(self.db,self.p.id,self.city.id,'Test','fleet_driver')
        self.db.rollback()
        review_application(self.db,self.p.id,self.admin.id,'needs_info','Specify status')
        self.assertEqual(create_application(self.db,self.p.id,self.city.id,'Test','fleet_driver').status,'new')
        review_application(self.db,self.p.id,self.admin.id,'approved',None)
        self.assertIsNone(self.db.get(m.DriverProfile,self.p.id))
        self.assertIsNone(self.db.get(m.DriverWallet,self.p.id))
        with self.assertRaises(HTTPException): review_application(self.db,self.p.id,self.admin.id,'rejected','reason')
    def test_existing_driver_cannot_apply(self):
        with self.assertRaises(HTTPException): create_application(self.db,self.d.id,self.city.id,'Test','sole_proprietor')
    def test_invalid_city(self):
        with self.assertRaises(HTTPException): create_application(self.db,self.p.id,uuid4(),'Test','sole_proprietor')
