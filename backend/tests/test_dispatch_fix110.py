"""Direct-handler and DB regression tests; not an HTTP authorization test."""
from datetime import datetime, timedelta, timezone
from importlib import import_module
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.config import settings
from app.dispatch_engine import dispatch_tick, process_automatic_dispatch
from app.dispatch_order_api import (AssignDriverRequest, assign_order_to_driver,
                                    create_next_driver_offer, valid_dispatch_coordinates)
from app.dispatch_monitoring import operational_snapshot, order_diagnostics
from app.driver_api import accept_driver_order_offer
from app.models import Branch, DispatcherProfile, DriverLocation, Order, User
from app.driver_order_offer_models import DriverOrderOffer
from test_automatic_dispatch import state, make_driver, make_order, offers


def admin(db, branch):
    user = User(username=f'support-{uuid4()}')
    db.add(user); db.flush()
    db.add(DispatcherProfile(user_id=user.id, branch_id=branch.id, role='dispatcher'))
    db.commit()
    return user


def test_active_driver_and_vehicle_uniqueness(state):
    db, city, branch, passenger = state
    driver, _, vehicle = make_driver(db, city, branch)
    other, _, other_vehicle = make_driver(db, city, branch)
    first = make_order(db, city, branch, passenger, status='assigned')
    first.driver_user_id, first.vehicle_id = driver.id, vehicle.id
    db.commit()
    second = make_order(db, city, branch, passenger, status='accepted')
    for driver_id, vehicle_id in [(driver.id, other_vehicle.id), (other.id, vehicle.id)]:
        second.driver_user_id, second.vehicle_id, second.status = driver_id, vehicle_id, 'assigned'
        with pytest.raises(IntegrityError): db.commit()
        db.rollback()
    first.status = 'completed'; db.commit()
    second.driver_user_id, second.vehicle_id, second.status = driver.id, vehicle.id, 'assigned'
    db.commit()
    assert second.status == 'assigned'


def test_pending_offer_per_order_unique(state):
    db, city, branch, passenger = state
    d1, _, v1 = make_driver(db, city, branch)
    d2, _, v2 = make_driver(db, city, branch)
    order = make_order(db, city, branch, passenger)
    process_automatic_dispatch(db)
    original = offers(db, order)[0]
    driver, vehicle = (d2,v2) if original.driver_user_id == d1.id else (d1,v1)
    now = datetime.now(timezone.utc)
    db.add(DriverOrderOffer(order_id=order.id, driver_user_id=driver.id, vehicle_id=vehicle.id,
                             status='pending', attempt_number=2, offered_at=now,
                             expires_at=now+timedelta(seconds=13)))
    with pytest.raises(IntegrityError): db.commit()
    db.rollback()
    assert len(offers(db, order)) == 1


def test_manual_assignment_does_not_steal_pending_driver(state):
    db, city, branch, passenger = state
    driver, _, vehicle = make_driver(db, city, branch)
    dispatcher = admin(db, branch)
    first = make_order(db, city, branch, passenger)
    process_automatic_dispatch(db)
    second = make_order(db, city, branch, passenger, status='accepted')
    with pytest.raises(HTTPException) as ex:
        assign_order_to_driver(second.id, AssignDriverRequest(driver_user_id=driver.id,vehicle_id=vehicle.id),dispatcher,db)
    assert ex.value.status_code == 409
    db.rollback()
    assert accept_driver_order_offer(offers(db,first)[0].id,driver,db)['success']
    db.refresh(second)
    assert second.driver_user_id is None


def test_stale_gps_after_offer_cannot_assign(state):
    db, city, branch, passenger = state
    driver, _, _ = make_driver(db, city, branch)
    order = make_order(db, city, branch, passenger)
    process_automatic_dispatch(db)
    db.get(DriverLocation,driver.id).recorded_at = datetime.now(timezone.utc)-timedelta(hours=1)
    db.commit()
    assert not accept_driver_order_offer(offers(db,order)[0].id,driver,db)['success']
    db.refresh(order)
    assert order.driver_user_id is None


def test_deadline_is_enforced_even_for_direct_offer(state):
    db, city, branch, passenger = state
    make_driver(db, city, branch)
    order = make_order(db, city, branch, passenger,status='accepted',age_seconds=settings.dispatch_search_timeout_seconds+10)
    assert create_next_driver_offer(db,order)['no_driver_found']
    db.refresh(order)
    assert order.status == 'no_driver_found' and not offers(db,order)


def test_expiry_retry_works_with_production_autoflush_disabled(state):
    db, city, branch, passenger = state
    db.autoflush = False
    first, _, _ = make_driver(db,city,branch,lat=55.7501)
    second, _, _ = make_driver(db,city,branch,lat=55.76)
    order = make_order(db,city,branch,passenger)
    process_automatic_dispatch(db)
    old = offers(db,order)[0]
    old.expires_at=datetime.now(timezone.utc)-timedelta(seconds=1);db.commit()
    # Exercise direct API path, not only expiry worker.
    assert create_next_driver_offer(db,order)['offered']
    assert [(o.driver_user_id,o.status) for o in offers(db,order)] == [(first.id,'expired'),(second.id,'pending')]


def test_stage_alert_is_scoped_and_does_not_cancel(state):
    db, city, branch, passenger = state
    other = Branch(city_id=city.id,name='other');db.add(other);db.commit()
    a=make_order(db,city,branch,passenger,status='assigned')
    b=make_order(db,city,other,passenger,status='assigned')
    now=datetime.now(timezone.utc)
    a.updated_at=b.updated_at=now-timedelta(hours=2);db.commit()
    result=operational_snapshot(db,city.code,branch.id,restrict_branch=True,now=now)
    assert result['late_active_stages']==1
    assert [row['id'] for row in result['attention']['late_active_stages']]==[a.id]
    assert order_diagnostics(db,a,now)['stage']['late']
    assert a.status==b.status=='assigned'

@pytest.mark.parametrize('lat,lon', [(None,37),(float('nan'),37),(55,float('inf')),(91,37),(55,181)])
def test_invalid_coordinates(lat,lon):
    assert not valid_dispatch_coordinates(lat,lon)


def test_migration_refuses_duplicates_and_keeps_orders():
    migration=import_module('migrations.versions.0034_dispatch_invariants')
    eng=create_engine('sqlite://')
    with eng.begin() as conn:
        conn.execute(text('CREATE TABLE orders (id INT PRIMARY KEY, driver_user_id INT, vehicle_id INT, status TEXT)'))
        conn.execute(text('CREATE TABLE driver_order_offers (id INT PRIMARY KEY, order_id INT, status TEXT)'))
        conn.execute(text("INSERT INTO orders VALUES (1,1,1,'assigned'),(2,1,2,'arrived')"))
        with Operations.context(MigrationContext.configure(conn)):
            with pytest.raises(RuntimeError, match='uq_orders_active_driver'): migration.upgrade()
            assert conn.execute(text('SELECT COUNT(*) FROM orders')).scalar()==2
            conn.execute(text("UPDATE orders SET status='completed' WHERE id=2"))
            migration.upgrade()
            with pytest.raises(IntegrityError): conn.execute(text("INSERT INTO orders VALUES (3,1,3,'in_progress')"))
            migration.downgrade()
            assert conn.execute(text('SELECT COUNT(*) FROM orders')).scalar()==2
    eng.dispose()


def test_inactive_branch_prevents_new_offer_and_acceptance(state):
    db, city, branch, passenger = state
    driver, _, _ = make_driver(db,city,branch)
    order=make_order(db,city,branch,passenger)
    branch.is_active=False;db.commit()
    assert process_automatic_dispatch(db)['offered']==0
    branch.is_active=True;db.commit()
    assert process_automatic_dispatch(db)['offered']==1
    # Closing the driver's branch prevents authorization by get_driver_profile.
    # Explicitly test an independent driver whose profile stays valid while the order's branch closes.
    from app.models import DriverProfile
    db.get(DriverProfile,driver.id).branch_id=None
    branch.is_active=False;db.commit()
    assert not accept_driver_order_offer(offers(db,order)[0].id,driver,db)['success']
    db.refresh(order); assert order.driver_user_id is None
