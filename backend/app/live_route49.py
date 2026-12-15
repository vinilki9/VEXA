from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID
from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from app.models import Order, DriverProfile, OrderLiveRoute
from app.dispatch_monitoring import utc

TTL = 20
class RouteUpdate(BaseModel):
    status: Literal['assigned', 'in_progress']
    points: list[tuple[float, float]] = Field(max_length=10000)

    remaining_meters: float | None = Field(default=None, ge=0, le=20000000, allow_inf_nan=False)
    eta_seconds: float | None = Field(default=None, ge=0, le=2000000, allow_inf_nan=False)

    @field_validator('points')
    @classmethod
    def valid_points(cls, points):
        if any(not (-90 <= a <= 90 and -180 <= b <= 180) for a,b in points):
            raise ValueError('Invalid coordinates')
        return points

def publish_route(db, driver_id, order_id, payload, now=None):
    now = now or datetime.now(timezone.utc)
    order = db.scalar(select(Order).where(Order.id == order_id, Order.driver_user_id == driver_id).with_for_update())
    profile = db.get(DriverProfile, driver_id)
    if order is None or profile is None or not profile.is_active or profile.city_id != order.city_id or profile.branch_id not in (None, order.branch_id):
        raise HTTPException(404, 'Активный заказ не найден')
    if order.status != payload.status:
        raise HTTPException(409, 'Этап заказа изменился')
    row = db.get(OrderLiveRoute, order_id)
    if row is None:
        row = OrderLiveRoute(order_id=order_id)
        db.add(row)
    row.driver_id = driver_id
    row.status = payload.status
    row.points = [list(p) for p in payload.points]
    row.remaining_meters = payload.remaining_meters if len(payload.points) >= 2 else None
    row.eta_seconds = payload.eta_seconds if len(payload.points) >= 2 else None
    row.updated_at = now
    db.commit()

def visible_route(db, order, fix, now):
    if fix is None or order.status not in ('assigned','in_progress'):
        return None
    row = db.get(OrderLiveRoute, order.id)
    if row is None or row.driver_id != order.driver_user_id or row.status != order.status:
        return None
    age = (now - utc(row.updated_at)).total_seconds()
    if not 0 <= age < TTL or utc(row.updated_at) < utc(order.updated_at) or len(row.points) < 2:
        return None
    return {'points': row.points, 'valid_for_ms': int((TTL-age)*1000), 'remaining_meters': row.remaining_meters, 'eta_seconds': row.eta_seconds}
