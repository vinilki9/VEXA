"""FIX151: durable decisions, safe retry responses, terminal reservations."""
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from app import driver_api
from app.config import settings
from app.dispatch_engine import process_automatic_dispatch, mark_no_driver_found
from app.legal_dispatch_models import LegalDispatchVerification
from app.vehicle_catalog import review_vehicle
from test_automatic_dispatch import state, make_driver, make_order, offers
from test_vehicle_catalog_fix111 import tariff_for


def test_terminal_search_releases_expired_reservation_without_expiry_worker(state):
    db, city, branch, passenger = state
    driver, _, _ = make_driver(db, city, branch)
    order = make_order(db, city, branch, passenger)
    process_automatic_dispatch(db)
    first = offers(db, order)[0]
    first.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    order.created_at = datetime.now(timezone.utc) - timedelta(seconds=settings.dispatch_search_timeout_seconds + 20)
    db.commit()
    assert process_automatic_dispatch(db)['no_driver_found'] == 1
    assert order.status == 'no_driver_found'
    assert offers(db, order)[0].status == 'expired'
    assert offers(db, order)[0].responded_at is not None
    another = make_order(db, city, branch, passenger)
    assert process_automatic_dispatch(db)['offered'] == 1
    assert offers(db, another)[0].driver_user_id == driver.id


def test_timeout_never_cancels_live_offer(state):
    db, city, branch, passenger = state
    make_driver(db, city, branch)
    order = make_order(db, city, branch, passenger)
    process_automatic_dispatch(db)
    now = datetime.now(timezone.utc)
    order.created_at = now - timedelta(seconds=settings.dispatch_search_timeout_seconds + 20)
    db.commit()
    assert not mark_no_driver_found(db, order, now)
    assert order.status == 'accepted'
    assert offers(db, order)[0].status == 'pending'


def test_reject_does_not_disclose_other_driver_or_offer(state):
    db, city, branch, passenger = state
    first, _, _ = make_driver(db, city, branch, lat=55.7501)
    second, _, _ = make_driver(db, city, branch, lat=55.76)
    order = make_order(db, city, branch, passenger)
    process_automatic_dispatch(db)
    result = driver_api.reject_driver_order_offer(offers(db, order)[0].id, first, db)
    assert result['rejected'] and result['next_offer']['offered']
    assert set(result['next_offer']) == {'success', 'offered', 'no_driver_found', 'search_in_progress'}
    assert offers(db, order)[1].driver_user_id == second.id
    assert str(second.id) not in str(result)


def test_revoked_vehicle_admission_immediately_retries(state):
    db, city, branch, passenger = state
    first, _, car = make_driver(db, city, branch, lat=55.7501)
    second, _, other = make_driver(db, city, branch, lat=55.76)
    tariff = tariff_for(db, city)
    order = make_order(db, city, branch, passenger)
    order.tariff_id = tariff.id
    for vehicle in (car, other):
        review_vehicle(db, vehicle.id, tariff.id, passenger.id, True, 'fixture approval', 2020)
    db.commit()
    process_automatic_dispatch(db)
    review_vehicle(db, car.id, tariff.id, passenger.id, False, 'fixture revocation')
    db.commit()
    result = driver_api.accept_driver_order_offer(offers(db, order)[0].id, first, db)
    assert result['reason_code'] == 'VEHICLE_TARIFF_BLOCKED'
    assert result['next_offer']['offered']
    assert [(o.driver_user_id, o.status) for o in offers(db, order)] == [(first.id, 'cancelled'), (second.id, 'pending')]


def test_expired_legal_verification_immediately_retries(state):
    db, city, branch, passenger = state
    first, _, _ = make_driver(db, city, branch, lat=55.7501)
    second, _, _ = make_driver(db, city, branch, lat=55.76)
    order = make_order(db, city, branch, passenger)
    process_automatic_dispatch(db)
    check = db.scalar(select(LegalDispatchVerification).where(LegalDispatchVerification.driver_user_id == first.id))
    check.valid_until = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()
    result = driver_api.accept_driver_order_offer(offers(db, order)[0].id, first, db)
    assert result['reason_code'] == 'LEGAL_DISPATCH_BLOCKED'
    assert result['next_offer']['offered']
    assert offers(db, order)[1].driver_user_id == second.id


def test_failed_fast_retry_does_not_undo_rejection(state, monkeypatch):
    db, city, branch, passenger = state
    first, _, _ = make_driver(db, city, branch, lat=55.7501)
    second, _, _ = make_driver(db, city, branch, lat=55.76)
    order = make_order(db, city, branch, passenger)
    process_automatic_dispatch(db)
    def fail(**kwargs):
        raise RuntimeError('simulated retry error')
    monkeypatch.setattr(driver_api, 'create_next_driver_offer', fail)
    result = driver_api.reject_driver_order_offer(offers(db, order)[0].id, first, db)
    assert result['rejected'] and result['next_offer']['search_in_progress']
    assert offers(db, order)[0].status == 'rejected'
    assert order.status == 'accepted'
    assert process_automatic_dispatch(db)['offered'] == 1
    assert offers(db, order)[1].driver_user_id == second.id
