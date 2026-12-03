from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Branch, City, Order, Tariff, DriverPublicProfile, Vehicle
from app.platform_admin_auth import get_current_platform_admin
from app.dispatch_order_api import build_order_timeline
from app.trip_feedback import TripFeedback, feedback_data
from app.price_breakdown import LINE_FIELDS
from app.dispatch_monitoring import operational_snapshot, order_diagnostics

router = APIRouter(prefix="/api/v1/platform-admin/orders", tags=["Platform Admin Orders"],
                   dependencies=[Depends(get_current_platform_admin)])
STATUSES = ("new", "accepted", "assigned", "arrived", "in_progress", "completed", "cancelled", "no_driver_found")


def platform_order_query(city_code="", branch_id=None, status="", support_only=False, number=""):
    if status and status not in STATUSES:
        raise HTTPException(422, "Неизвестный статус заказа")
    query = (select(Order, City, Branch.name.label("branch_name")).select_from(Order)
             .join(City, City.id == Order.city_id).outerjoin(Branch, Branch.id == Order.branch_id)
             .outerjoin(TripFeedback, TripFeedback.order_id == Order.id))
    if support_only:
        query = query.where(TripFeedback.message.is_not(None))
    if city_code:
        query = query.where(City.code == city_code)
    if branch_id is not None:
        query = query.where(Order.branch_id == branch_id)
    if status:
        query = query.where(Order.status == status)
    if number.strip():
        query = query.where(Order.public_number.contains(number.strip().upper(), autoescape=True))
    return query


@router.get("/summary")
def platform_order_summary(city_code: str = Query("", max_length=80), branch_id: UUID | None = None,
                           status: str = "", support_only: bool = False, number: str = Query("", max_length=80),
                           db: Session = Depends(get_db)):
    query = platform_order_query(city_code, branch_id, status, support_only, number)
    aggregate = query.with_only_columns(Order.status, func.count(Order.id).label("total"),
        func.count(TripFeedback.order_id).filter(TripFeedback.message.is_not(None),
            TripFeedback.reply.is_(None)).label("waiting")).group_by(Order.status)
    rows = db.execute(aggregate).all()
    counts = {row.status: row.total for row in rows}
    return {"total": sum(counts.values()), "by_status": counts,
            "searching": counts.get("new", 0) + counts.get("accepted", 0),
            "active": sum(counts.get(key, 0) for key in ("assigned", "arrived", "in_progress")),
            "completed": counts.get("completed", 0), "waiting_support": sum(row.waiting for row in rows)}


@router.get("/references")
def platform_order_references(db: Session = Depends(get_db)):
    cities = db.scalars(select(City).order_by(City.name, City.id).limit(1001)).all()
    branches = db.scalars(select(Branch).order_by(Branch.name, Branch.id).limit(1001)).all()
    return {"cities": [{"code": c.code, "name": c.name, "active": c.is_active} for c in cities[:1000]],
            "branches": [{"id": b.id, "city_id": b.city_id, "name": b.name, "active": b.is_active} for b in branches[:1000]],
            "city_ids": {str(c.id): c.code for c in cities[:1000]},
            "truncated": len(cities) > 1000 or len(branches) > 1000}


@router.get("")
def list_platform_orders(city_code: str = Query("", max_length=80), branch_id: UUID | None = None,
                         status: str = "", support_only: bool = False, number: str = Query("", max_length=80),
                         offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    query = platform_order_query(city_code, branch_id, status, support_only, number)
    rows = db.execute(query.order_by(Order.created_at.desc(), Order.id.desc()).offset(offset).limit(51)).all()
    return {"has_more": len(rows) > 50, "items": [{
        "id": order.id, "number": order.public_number, "status": order.status,
        "city_code": city.code, "city": city.name, "branch": branch_name,
        "price_kopecks": order.price_kopecks if order.price_kopecks is not None
            else order.price_rub * 100 if order.price_rub is not None else None,
        "created_at": order.created_at,
    } for order, city, branch_name in rows[:50]]}


@router.get("/operations")
def platform_operations(city_code: str = Query("", max_length=80), branch_id: UUID | None = None,
                        db: Session = Depends(get_db)):
    return operational_snapshot(db, city_code, branch_id)


@router.get("/{order_id}")
def platform_order_detail(order_id: UUID, db: Session = Depends(get_db)):
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(404, "Заказ не найден")
    city = db.get(City, order.city_id)
    if city is None:
        raise HTTPException(404, "Город заказа не найден")
    # Imported at request time after the application has registered its routers.
    from app.main import order_to_response
    result = order_to_response(order, city)
    vehicle = db.get(Vehicle, order.vehicle_id) if order.vehicle_id else None
    branch = db.get(Branch, order.branch_id) if order.branch_id else None
    tariff = db.get(Tariff, order.tariff_id) if order.tariff_id else None
    driver = db.get(DriverPublicProfile, order.driver_user_id) if order.driver_user_id else None
    result.update(tariff_name=tariff.name if tariff else None,
                  driver_name=driver.display_name if driver else None,
                  fare_components=[{"label": label, "amount_kopecks": getattr(order, field)}
                      for field, _, label in LINE_FIELDS
                      if getattr(order, field) is not None and getattr(order, field) != 0],
                  city_name=city.name, branch_name=branch.name if branch else None,
                  diagnostics=order_diagnostics(db, order),
                  timeline=build_order_timeline(db, order), feedback=feedback_data(db, order.id),
                  vehicle=({"make": vehicle.make, "model": vehicle.model, "color": vehicle.color,
                            "license_plate": vehicle.license_plate} if vehicle else None))
    return result
