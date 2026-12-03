"""Profile photos: real SQLite persistence and endpoint authorization boundaries.
Authentication identity is injected; JWT signature validation belongs to security tests.
"""
import base64
from io import BytesIO
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import organization_models  # noqa: F401
from app.database import Base, get_db
from app.models import Branch, City, DriverLocation, DriverProfile, Order, PassengerProfile, User, Vehicle
from app.driver_profile_photo_api import router, get_current_driver, get_current_passenger


@pytest.fixture
def setup():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        city = City(code='profile-test', name='Test')
        driver = User(username='private-login', phone='+79990000001')
        other_driver = User(username='other-driver')
        passenger = User(username='passenger')
        stranger = User(username='stranger')
        db.add_all([city, driver, other_driver, passenger, stranger]); db.flush()
        branch = Branch(city_id=city.id, name='Test branch'); db.add(branch); db.flush()
        db.add_all([DriverProfile(user_id=driver.id, city_id=city.id, branch_id=branch.id, rating=Decimal('4.70')),
                    DriverProfile(user_id=other_driver.id, city_id=city.id, branch_id=branch.id),
                    PassengerProfile(user_id=passenger.id), PassengerProfile(user_id=stranger.id)])
        db.flush()
        vehicle = Vehicle(driver_user_id=driver.id, city_id=city.id, make='Lada', model='Vesta', color='Белый', license_plate='А123АА77')
        db.add(vehicle); db.flush()
        order = Order(city_id=city.id, branch_id=branch.id, passenger_user_id=passenger.id, driver_user_id=driver.id,
                      vehicle_id=vehicle.id, public_number='PROFILE-'+str(uuid4()), customer_name='Клиент',
                      customer_phone='+79990000002', pickup_address='A', destination_address='B', payment_method='cash',
                      status='assigned', idempotency_key=str(uuid4()))
        db.add(order); db.commit()
        ids = {k: v.id for k,v in dict(driver=driver, other_driver=other_driver, passenger=passenger, stranger=stranger, order=order).items()}
    app = FastAPI(); app.include_router(router)
    identity = {'driver': ids['driver'], 'passenger': ids['passenger']}
    def db_dep():
        with Session(engine) as db:
            yield db
    def identity_dep(role):
        def auth():
            if identity[role] is None:
                raise HTTPException(401, 'login required')
            with Session(engine) as db:
                return db.get(User, identity[role])
        return auth
    app.dependency_overrides[get_db] = db_dep
    app.dependency_overrides[get_current_driver] = identity_dep('driver')
    app.dependency_overrides[get_current_passenger] = identity_dep('passenger')
    with TestClient(app) as client:
        yield client, identity, ids, engine
    engine.dispose()


def jpeg(color='blue', size=(640, 320), exif=True):
    out = BytesIO(); img = Image.new('RGB', size, color)
    metadata = Image.Exif(); metadata[270] = 'private metadata'
    img.save(out, format='JPEG', exif=metadata if exif else b'')
    return base64.b64encode(out.getvalue()).decode()


def test_upload_public_name_and_read_only_assigned_passenger(setup):
    c, identity, ids, _ = setup
    path = f'/api/v1/passenger/orders/{ids["order"]}/driver-card'
    assert c.get(path).json()['name'] == 'Водитель'
    assert c.put('/api/v1/driver/me/public-name', json={'display_name': 'Иван'}).status_code == 200
    resp = c.put('/api/v1/driver/me/photo', json={'photo_base64': jpeg()})
    assert resp.status_code == 200, resp.text
    img = Image.open(BytesIO(base64.b64decode(resp.json()['photo_base64'])))
    assert max(img.size) <= 512 and not img.getexif()
    card = c.get(path)
    assert card.status_code == 200 and card.headers['Cache-Control'] == 'private, no-store'
    assert card.json()['name'] == 'Иван' and card.json()['rating'] == '4.70'
    assert card.json()['photo_base64'] == resp.json()['photo_base64']
    assert card.json()['vehicle']['license_plate'] == 'А123АА77'
    assert 'private-login' not in card.text and '+79990000001' not in card.text
    identity['passenger'] = ids['stranger']; assert c.get(path).status_code == 404
    identity['passenger'] = None; assert c.get(path).status_code == 401
    identity['driver'] = ids['other_driver']; assert c.get('/api/v1/driver/me/photo').json()['photo_base64'] is None
    identity['driver'] = None; assert c.put('/api/v1/driver/me/photo', json={'photo_base64': jpeg()}).status_code == 401


def test_replace_delete_and_keep_name(setup):
    c, _, ids, _ = setup
    path = '/api/v1/driver/me/photo'
    first = c.put(path, json={'photo_base64': jpeg('blue')}).json()['photo_base64']
    c.put('/api/v1/driver/me/public-name', json={'display_name': 'Анна'})
    second = c.put(path, json={'photo_base64': jpeg('red')}).json()['photo_base64']
    assert first != second
    assert c.put(path, json={'photo_base64': None}).json()['display_name'] == 'Анна'
    assert c.get(path).json()['photo_base64'] is None
    assert c.get(f'/api/v1/passenger/orders/{ids["order"]}/driver-card').json()['photo_base64'] is None


@pytest.mark.parametrize('bad', ['garbage', base64.b64encode(b'not image').decode(), jpeg(size=(1025, 64)), 'A'*180000])
def test_invalid_photo_does_not_replace_existing(setup, bad):
    c, _, _, _ = setup
    path = '/api/v1/driver/me/photo'
    original = c.put(path, json={'photo_base64': jpeg()}).json()['photo_base64']
    assert c.put(path, json={'photo_base64': bad}).status_code == 422
    assert c.get(path).json()['photo_base64'] == original


@pytest.mark.parametrize('status', ['completed','cancelled','accepted'])
def test_no_photo_for_inactive_order(setup, status):
    c, _, ids, engine = setup
    with Session(engine) as db:
        db.get(Order, ids['order']).status = status; db.commit()
    assert c.get(f'/api/v1/passenger/orders/{ids["order"]}/driver-card').status_code == 404


def test_no_contact_as_public_name(setup):
    c, _, _, _ = setup
    assert c.put('/api/v1/driver/me/public-name', json={'display_name': '+79990000001'}).status_code == 422
    assert c.put('/api/v1/driver/me/public-name', json={'display_name': 'mail@example.org'}).status_code == 422


def test_passenger_driver_card_exposes_gps_freshness_and_connection_state(setup):
    c, _, ids, engine = setup
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        order = db.get(Order, ids["order"])
        order.updated_at = now - timedelta(minutes=5)
        profile = db.get(DriverProfile, ids["driver"])
        profile.is_online = True
        db.add(DriverLocation(
            driver_user_id=ids["driver"],
            latitude=55.75,
            longitude=37.61,
            recorded_at=now,
            updated_at=now,
        ))
        db.commit()

    path = f'/api/v1/passenger/orders/{ids["order"]}/driver-card'
    fresh = c.get(path).json()
    assert fresh["driver_online"] is True
    assert fresh["location_state"] == "fresh"
    assert fresh["location"]["valid_for_ms"] > 0

    with Session(engine) as db:
        fix = db.get(DriverLocation, ids["driver"])
        stale_at = datetime.now(timezone.utc) - timedelta(seconds=120)
        fix.recorded_at = stale_at
        fix.updated_at = stale_at
        db.commit()

    stale = c.get(path).json()
    assert stale["location_state"] == "stale"
    assert stale["location"] is not None
    assert stale["location"]["valid_for_ms"] == 0

    with Session(engine) as db:
        db.get(DriverProfile, ids["driver"]).is_online = False
        db.commit()

    offline = c.get(path).json()
    assert offline["location_state"] == "offline"
    assert offline["driver_online"] is False
