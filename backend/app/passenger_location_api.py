from app.security import dispatch_scope_profile
"""Consent-based, order-scoped passenger live location sharing."""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Float, Uuid, bindparam, select, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Branch, City, DispatcherProfile, DriverProfile, Order, User
from app.passenger_live_location_queries import (
    DISPATCH_PASSENGER_LOCATIONS_SQL,
    DRIVER_PASSENGER_LOCATION_SQL,
    PASSENGER_LOCATION_DELETE_ORDER_SQL,
    PASSENGER_LOCATION_DELETE_OWNER_SQL,
    PASSENGER_LOCATION_UPSERT_SQL,
)
from app.security import get_current_dispatcher, get_current_driver, get_current_passenger

router = APIRouter(tags=["Passenger live location"])
ACTIVE_STATUSES = ("assigned", "arrived", "in_progress")
LOCATION_TTL_SECONDS = 90


class PassengerLocationUpdate(BaseModel):
    expected_driver_user_id: UUID
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_meters: float | None = Field(default=None, ge=0, le=10000)


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


def _fresh_row(db: Session, order: Order, now: datetime):
    query = text(DRIVER_PASSENGER_LOCATION_SQL).bindparams(
        bindparam("order_id", type_=Uuid()), bindparam("driver_id", type_=Uuid()),
        bindparam("oldest", type_=DateTime(timezone=True)), bindparam("now", type_=DateTime(timezone=True)),
    )
    return db.execute(query, {
        "order_id": order.id,
        "driver_id": order.driver_user_id,
        "oldest": now - timedelta(seconds=LOCATION_TTL_SECONDS),
        "now": now,
    }).mappings().one_or_none()


def _location_payload(row, now: datetime):
    if row is None:
        return None
    updated = row["updated_at"]
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    age = max(0, int((now - updated).total_seconds()))
    return {
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "accuracy_meters": row["accuracy_meters"],
        "updated_at": updated.isoformat(),
        "age_seconds": age,
        "stale": age > 20,
    }


@router.put("/api/v1/passenger/orders/{order_id}/location")
def share_passenger_location(
    order_id: UUID,
    payload: PassengerLocationUpdate,
    response: Response,
    passenger: User = Depends(get_current_passenger),
    db: Session = Depends(get_db),
):
    """A PUT is both the passenger's explicit opt-in and one location fix."""
    _private(response)
    order = db.scalar(select(Order).where(
        Order.id == order_id,
        Order.passenger_user_id == passenger.id,
    ).with_for_update())
    if order is None:
        raise HTTPException(404, "Заказ не найден")
    if order.status not in ACTIVE_STATUSES or order.driver_user_id is None:
        cleanup = text(PASSENGER_LOCATION_DELETE_ORDER_SQL).bindparams(bindparam("order_id", type_=Uuid()))
        db.execute(cleanup, {"order_id": order.id})
        db.commit()
        raise HTTPException(409, "Передача местоположения доступна только при активном заказе с назначенным водителем")
    if payload.expected_driver_user_id != order.driver_user_id:
        cleanup = text(PASSENGER_LOCATION_DELETE_ORDER_SQL).bindparams(bindparam("order_id", type_=Uuid()))
        db.execute(cleanup, {"order_id": order.id})
        db.commit()
        raise HTTPException(409, "Водитель изменился. Подтвердите передачу местоположения повторно")

    driver_profile = db.get(DriverProfile, order.driver_user_id)
    if (driver_profile is None or driver_profile.city_id != order.city_id or
            driver_profile.branch_id not in (None, order.branch_id)):
        cleanup = text(PASSENGER_LOCATION_DELETE_ORDER_SQL).bindparams(bindparam("order_id", type_=Uuid()))
        db.execute(cleanup, {"order_id": order.id})
        db.commit()
        raise HTTPException(409, "Назначение водителя изменилось")

    now = datetime.now(timezone.utc)
    insert_query = text(PASSENGER_LOCATION_UPSERT_SQL).bindparams(
        bindparam("order_id", type_=Uuid()), bindparam("passenger_id", type_=Uuid()),
        bindparam("driver_id", type_=Uuid()), bindparam("latitude", type_=Float()),
        bindparam("longitude", type_=Float()), bindparam("accuracy", type_=Float()),
        bindparam("updated_at", type_=DateTime(timezone=True)),
    )
    db.execute(insert_query, {
        "order_id": order.id,
        "passenger_id": passenger.id,
        "driver_id": order.driver_user_id,
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "accuracy": payload.accuracy_meters,
        "updated_at": now,
    })
    db.commit()
    return {"success": True, "sharing": True, "updated_at": now.isoformat()}


@router.delete("/api/v1/passenger/orders/{order_id}/location")
def stop_passenger_location_sharing(
    order_id: UUID,
    response: Response,
    passenger: User = Depends(get_current_passenger),
    db: Session = Depends(get_db),
):
    _private(response)
    order = db.scalar(select(Order).where(
        Order.id == order_id,
        Order.passenger_user_id == passenger.id,
    ).with_for_update().execution_options(populate_existing=True))
    if order is None:
        raise HTTPException(404, "Заказ не найден")
    delete_query = text(PASSENGER_LOCATION_DELETE_OWNER_SQL).bindparams(
        bindparam("order_id", type_=Uuid()), bindparam("passenger_id", type_=Uuid()))
    db.execute(delete_query, {"order_id": order.id, "passenger_id": passenger.id})
    db.commit()
    return {"success": True, "sharing": False}


@router.get("/api/v1/driver/orders/{order_id}/passenger-location")
def driver_passenger_location(
    order_id: UUID,
    response: Response,
    driver: User = Depends(get_current_driver),
    db: Session = Depends(get_db),
):
    _private(response)
    order = db.scalar(select(Order).where(
        Order.id == order_id,
        Order.driver_user_id == driver.id,
        Order.status.in_(ACTIVE_STATUSES),
    ))
    if order is None:
        raise HTTPException(404, "Активный заказ не найден")
    driver_profile = db.get(DriverProfile, driver.id)
    if (driver_profile is None or driver_profile.city_id != order.city_id or
            driver_profile.branch_id not in (None, order.branch_id)):
        raise HTTPException(404, "Активный заказ не найден")
    now = datetime.now(timezone.utc)
    row = _fresh_row(db, order, now)
    return {"sharing": row is not None, "location": _location_payload(row, now)}


@router.get("/api/v1/dispatch/passenger-locations")
def dispatch_passenger_locations(
    response: Response,
    city_code: str = "obolensk",
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    _private(response)
    profile = dispatch_scope_profile(db, dispatcher.id)
    if profile is None or not profile.is_active:
        raise HTTPException(403, "Доступ диспетчера запрещён")

    query = select(City).where(City.is_active.is_(True))
    if profile.role == "dispatcher":
        if profile.branch_id is None:
            raise HTTPException(403, "Диспетчер не привязан к филиалу")
        branch = db.get(Branch, profile.branch_id)
        if branch is None or not branch.is_active:
            raise HTTPException(403, "Филиал диспетчера недоступен")
        city = db.get(City, branch.city_id)
        if city is None or not city.is_active:
            raise HTTPException(403, "Город филиала недоступен")
        branch_id = branch.id
    elif profile.role == "chief_dispatcher":
        city = db.scalar(query.where(City.code == city_code))
        if city is None:
            raise HTTPException(404, "Город не найден")
        branch_id = None
    else:
        raise HTTPException(403, "Неизвестная роль диспетчера")

    now = datetime.now(timezone.utc)
    statement = text(DISPATCH_PASSENGER_LOCATIONS_SQL).bindparams(
        bindparam("city_id", type_=Uuid()), bindparam("branch_id", type_=Uuid()),
        bindparam("oldest", type_=DateTime(timezone=True)), bindparam("now", type_=DateTime(timezone=True)),
    )
    rows = db.execute(statement, {
        "city_id": city.id,
        "branch_id": branch_id,
        "oldest": now - timedelta(seconds=LOCATION_TTL_SECONDS),
        "now": now,
    }).mappings().all()
    return {
        "city_code": city.code,
        "locations": [
            {"order_id": str(row["order_id"]), "order_number": row["public_number"],
             "location": _location_payload(row, now)}
            for row in rows
        ],
    }
