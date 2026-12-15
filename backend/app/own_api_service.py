"""Read-only live views: never expose another customer's coordinates or order."""
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, or_
from fastapi import HTTPException
from app.models import User, City, Branch, Order, DriverProfile, PassengerProfile, DriverLocation, Vehicle
from app.driver_order_offer_models import DriverOrderOffer
from app.dispatch_monitoring import utc, LOCATION_MAX_AGE_SECONDS

ACTIVE = ('new', 'accepted', 'assigned', 'arrived', 'in_progress')
TRACKING = ('assigned', 'arrived', 'in_progress')


def order_item(order):
    return {'order_id': str(order.id), 'number': order.public_number, 'status': order.status,
            'updated_at': utc(order.updated_at).isoformat()}


def passenger_snapshot(db, user_id, order_id, now=None):
    now = now or datetime.now(timezone.utc)
    # One SQL statement ensures the location belongs to the currently assigned driver.
    from sqlalchemy import and_
    row = db.execute(select(Order, DriverLocation).outerjoin(
        DriverProfile, and_(DriverProfile.user_id == Order.driver_user_id,
            DriverProfile.is_active.is_(True), DriverProfile.city_id == Order.city_id,
            or_(DriverProfile.branch_id == Order.branch_id, DriverProfile.branch_id.is_(None)))
    ).outerjoin(DriverLocation, and_(DriverLocation.driver_user_id == DriverProfile.user_id,
        Order.status.in_(TRACKING), DriverLocation.recorded_at >= Order.updated_at,
        DriverLocation.recorded_at >= now - timedelta(seconds=LOCATION_MAX_AGE_SECONDS),
        DriverLocation.recorded_at <= now,
        DriverLocation.latitude.between(-90, 90), DriverLocation.longitude.between(-180, 180),
        DriverProfile.user_id.in_(select(User.id).where(User.is_active.is_(True)))
    )).where(Order.id == order_id, Order.passenger_user_id == user_id)).one_or_none()
    if row is None:
        raise HTTPException(404, 'Заказ не найден')
    order, fix = row
    result = order_item(order)
    result['driver_id'] = str(order.driver_user_id) if order.status in TRACKING and order.driver_user_id else None
    result['driver_location'] = None if fix is None else {
        'latitude': fix.latitude, 'longitude': fix.longitude,
        'recorded_at': utc(fix.recorded_at).isoformat(),
        'valid_for_ms': max(0, int((utc(fix.recorded_at) + timedelta(seconds=LOCATION_MAX_AGE_SECONDS) - now).total_seconds() * 1000)),
        'valid_until': (utc(fix.recorded_at) + timedelta(seconds=LOCATION_MAX_AGE_SECONDS)).isoformat()}
    from app.live_route49 import visible_route
    result["driver_route"] = visible_route(db, order, fix, now)
    return result


def driver_snapshot(db, user_id, now=None):
    now = now or datetime.now(timezone.utc)
    profile = db.get(DriverProfile, user_id)
    city = db.get(City, profile.city_id) if profile else None
    branch = db.get(Branch, profile.branch_id) if profile and profile.branch_id else None
    if not profile or not profile.is_active or not city or not city.is_active or (
        profile.branch_id is not None and (not branch or not branch.is_active or branch.city_id != city.id)):
        raise HTTPException(403, 'Профиль водителя недоступен')
    scope = [Order.city_id == profile.city_id]
    if profile.branch_id is not None:
        scope.append(Order.branch_id == profile.branch_id)
    orders = db.scalars(select(Order).where(*scope, Order.driver_user_id == user_id,
        Order.status.in_(TRACKING)).order_by(Order.updated_at.desc()).limit(20)).all()
    offers = []
    if profile.is_online:
        rows = db.execute(select(DriverOrderOffer, Order).join(Order, Order.id == DriverOrderOffer.order_id)
            .join(Vehicle, Vehicle.id == DriverOrderOffer.vehicle_id).where(*scope,
                DriverOrderOffer.driver_user_id == user_id, DriverOrderOffer.status == 'pending',
                DriverOrderOffer.expires_at > now, Order.status == 'accepted', Order.driver_user_id.is_(None),
                Vehicle.driver_user_id == user_id, Vehicle.city_id == profile.city_id,
                Vehicle.is_active.is_(True)).order_by(DriverOrderOffer.expires_at).limit(20)).all()
        offers = [{'offer_id': str(offer.id), 'order_id': str(order.id),
                   'expires_at': utc(offer.expires_at).isoformat()} for offer, order in rows]
    return {'online': profile.is_online, 'orders': [order_item(o) for o in orders], 'offers': offers}
