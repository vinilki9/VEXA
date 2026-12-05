from collections import defaultdict
from datetime import datetime, timedelta, timezone
from math import ceil
from statistics import mean
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.dispatch_driver_api import get_dispatcher_profile
from app.models import Branch, City, DriverShift, Order, User
from app.security import get_current_dispatcher


router = APIRouter(prefix="/api/v1/dispatch", tags=["Demand Forecast"])

MODEL_VERSION = "weekday_hour_average_v1"
DRIVER_BUFFER_FACTOR = 1.15
PICKUP_BUFFER_MINUTES = 10.0
FALLBACK_ROUTE_MINUTES = 20.0


def estimate_drivers_needed(
    forecast_orders: float,
    service_minutes: float,
    buffer_factor: float = DRIVER_BUFFER_FACTOR,
) -> int:
    if forecast_orders <= 0 or service_minutes <= 0:
        return 0
    return ceil(forecast_orders * service_minutes / 60.0 * buffer_factor)


def confidence_level(sample_days: int, sampled_orders: int) -> str:
    if sample_days >= 6 and sampled_orders >= 10:
        return "high"
    if sample_days >= 3 and sampled_orders >= 3:
        return "medium"
    return "low"


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _resolve_scope(
    db: Session,
    dispatcher: User,
    city_code: str,
    requested_branch_id,
):
    profile = get_dispatcher_profile(db, dispatcher)

    if profile.role == "dispatcher":
        branch = db.get(Branch, profile.branch_id)
        if branch is None or not branch.is_active:
            raise HTTPException(403, "Филиал диспетчера недоступен")
        city = db.get(City, branch.city_id)
        if city is None or not city.is_active:
            raise HTTPException(403, "Город филиала недоступен")
        return city, branch.id

    city = db.scalar(
        select(City).where(
            City.code == city_code,
            City.is_active.is_(True),
        )
    )
    if city is None:
        raise HTTPException(404, "Город не найден или неактивен")

    if requested_branch_id is not None:
        branch = db.get(Branch, requested_branch_id)
        if branch is None or not branch.is_active or branch.city_id != city.id:
            raise HTTPException(404, "Филиал не найден в выбранном городе")
        return city, branch.id

    return city, None


def _scope_filters(city_id, branch_id):
    filters = [Order.city_id == city_id]
    if branch_id is not None:
        filters.append(Order.branch_id == branch_id)
    return filters


def _shift_scope_filters(city_id, branch_id):
    filters = [DriverShift.city_id == city_id]
    if branch_id is not None:
        filters.append(DriverShift.branch_id == branch_id)
    return filters


@router.get("/forecast")
def get_demand_forecast(
    city_code: str = "obolensk",
    hours_ahead: int = Query(default=24, ge=6, le=48),
    history_days: int = Query(default=56, ge=14, le=180),
    branch_id: str | None = None,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    """Hourly demand and driver-capacity forecast; advisory only."""
    from uuid import UUID

    requested_branch_id = None
    if branch_id:
        try:
            requested_branch_id = UUID(branch_id)
        except ValueError as exc:
            raise HTTPException(422, "Некорректный идентификатор филиала") from exc

    city, scoped_branch_id = _resolve_scope(
        db, dispatcher, city_code, requested_branch_id
    )
    try:
        city_timezone = ZoneInfo(city.timezone or "Europe/Moscow")
    except ZoneInfoNotFoundError as exc:
        raise HTTPException(409, "Для города задан некорректный часовой пояс") from exc
    now_utc = datetime.now(timezone.utc)
    now_local = now_utc.astimezone(city_timezone)
    history_start_utc = now_utc - timedelta(days=history_days)
    history_start_local = history_start_utc.astimezone(city_timezone)

    order_query = (
        select(
            Order.created_at,
            Order.updated_at,
            Order.status,
            Order.route_duration_seconds,
        )
        .where(
            *_scope_filters(city.id, scoped_branch_id),
            Order.created_at >= history_start_utc,
            Order.created_at < now_utc,
        )
    )
    order_rows = db.execute(order_query).all()

    shift_query = select(DriverShift).where(
        *_shift_scope_filters(city.id, scoped_branch_id),
        DriverShift.started_at < now_utc,
        or_(
            DriverShift.ended_at.is_(None),
            DriverShift.ended_at >= history_start_utc,
        ),
    )
    shifts = db.scalars(shift_query).all()

    # Exclude the incomplete current local day from historical comparisons.
    sample_dates = []
    day = history_start_local.date()
    while day < now_local.date():
        sample_dates.append(day)
        day += timedelta(days=1)

    orders_by_slot = defaultdict(int)
    completed_route_minutes = []
    for created_at, updated_at, status, route_seconds in order_rows:
        local_created = _aware(created_at).astimezone(city_timezone)
        if local_created.date() >= now_local.date():
            continue
        orders_by_slot[(local_created.date(), local_created.hour)] += 1
        if status == "completed" and route_seconds and route_seconds > 0:
            completed_route_minutes.append(route_seconds / 60.0)

    drivers_by_slot = defaultdict(set)
    for shift in shifts:
        shift_start = max(
            _aware(shift.started_at).astimezone(city_timezone),
            history_start_local,
        )
        shift_end = (
            _aware(shift.ended_at).astimezone(city_timezone)
            if shift.ended_at is not None
            else now_local
        )
        slot = shift_start.replace(minute=0, second=0, microsecond=0)
        while slot < shift_end and slot.date() < now_local.date():
            slot_end = slot + timedelta(hours=1)
            if shift_start < slot_end and shift_end > slot:
                drivers_by_slot[(slot.date(), slot.hour)].add(shift.driver_user_id)
            slot = slot_end

    avg_route_minutes = (
        mean(completed_route_minutes)
        if completed_route_minutes
        else FALLBACK_ROUTE_MINUTES
    )
    service_minutes = round(avg_route_minutes + PICKUP_BUFFER_MINUTES, 1)
    service_time_source = (
        "completed_route_estimates"
        if completed_route_minutes
        else "fallback_estimate"
    )

    first_target = now_local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    forecasts = []
    for offset in range(hours_ahead):
        target = first_target + timedelta(hours=offset)
        matching_dates = [
            sample_date
            for sample_date in sample_dates
            if sample_date.weekday() == target.weekday()
        ]
        if not matching_dates:
            matching_dates = sample_dates

        order_samples = [
            orders_by_slot[(sample_date, target.hour)]
            for sample_date in matching_dates
        ]
        driver_samples = [
            len(drivers_by_slot[(sample_date, target.hour)])
            for sample_date in matching_dates
        ]

        forecast_orders = round(mean(order_samples), 2) if order_samples else 0.0
        forecast_drivers_available = (
            round(mean(driver_samples), 2) if driver_samples else 0.0
        )
        sampled_orders = sum(order_samples)
        confidence = confidence_level(len(order_samples), sampled_orders)
        drivers_needed = estimate_drivers_needed(
            forecast_orders,
            service_minutes,
        )
        shortage = max(0, drivers_needed - round(forecast_drivers_available))

        snapshot_id = uuid4()
        db.execute(
            text(
                """
                INSERT INTO demand_forecast_snapshots (
                    id, city_id, branch_id, target_hour, generated_at,
                    forecast_orders, forecast_drivers_needed,
                    forecast_drivers_available, forecast_shortage,
                    sample_days, sampled_orders, confidence,
                    service_minutes, service_time_source, model_version
                ) VALUES (
                    :id, :city_id, :branch_id, :target_hour, :generated_at,
                    :forecast_orders, :forecast_drivers_needed,
                    :forecast_drivers_available, :forecast_shortage,
                    :sample_days, :sampled_orders, :confidence,
                    :service_minutes, :service_time_source, :model_version
                )
                """
            ),
            {
                "id": snapshot_id,
                "city_id": city.id,
                "branch_id": scoped_branch_id,
                "target_hour": target.astimezone(timezone.utc),
                "generated_at": now_utc,
                "forecast_orders": forecast_orders,
                "forecast_drivers_needed": drivers_needed,
                "forecast_drivers_available": forecast_drivers_available,
                "forecast_shortage": shortage,
                "sample_days": len(order_samples),
                "sampled_orders": sampled_orders,
                "confidence": confidence,
                "service_minutes": service_minutes,
                "service_time_source": service_time_source,
                "model_version": MODEL_VERSION,
            },
        )

        forecasts.append(
            {
                "id": str(snapshot_id),
                "target_hour": target.isoformat(),
                "forecast_orders": forecast_orders,
                "drivers_needed": drivers_needed,
                "drivers_available": forecast_drivers_available,
                "shortage": shortage,
                "confidence": confidence,
                "sample_days": len(order_samples),
            }
        )

    db.commit()
    return {
        "city": {"id": str(city.id), "code": city.code, "name": city.name},
        "branch_id": str(scoped_branch_id) if scoped_branch_id else None,
        "timezone": city.timezone or "Europe/Moscow",
        "generated_at": now_utc.isoformat(),
        "history_days": history_days,
        "model_version": MODEL_VERSION,
        "service_time": {
            "minutes": service_minutes,
            "source": service_time_source,
            "pickup_buffer_minutes": PICKUP_BUFFER_MINUTES,
        },
        "advisory_only": True,
        "side_effects": [],
        "forecasts": forecasts,
    }


def _evaluate_pending(db: Session, city_id, branch_id, now_utc):
    scope = "AND branch_id = :branch_id" if branch_id is not None else "AND branch_id IS NULL"
    rows = db.execute(
        text(
            f"""
            SELECT id, target_hour
            FROM demand_forecast_snapshots
            WHERE city_id = :city_id
              {scope}
              AND target_hour < :now_utc
              AND actual_orders IS NULL
            ORDER BY target_hour
            LIMIT 500
            """
        ),
        {"city_id": city_id, "branch_id": branch_id, "now_utc": now_utc},
    ).mappings().all()

    for row in rows:
        start = row["target_hour"]
        end = start + timedelta(hours=1)
        order_filters = [
            Order.city_id == city_id,
            Order.created_at >= start,
            Order.created_at < end,
        ]
        shift_filters = [
            DriverShift.city_id == city_id,
            DriverShift.started_at < end,
            or_(DriverShift.ended_at.is_(None), DriverShift.ended_at > start),
        ]
        if branch_id is not None:
            order_filters.append(Order.branch_id == branch_id)
            shift_filters.append(DriverShift.branch_id == branch_id)

        actual_orders = db.scalar(
            select(func.count(Order.id)).where(*order_filters)
        ) or 0
        actual_drivers = db.scalar(
            select(func.count(func.distinct(DriverShift.driver_user_id))).where(
                *shift_filters
            )
        ) or 0
        db.execute(
            text(
                """
                UPDATE demand_forecast_snapshots
                SET actual_orders = :actual_orders,
                    actual_drivers_available = :actual_drivers,
                    evaluated_at = :evaluated_at
                WHERE id = :id
                """
            ),
            {
                "actual_orders": int(actual_orders),
                "actual_drivers": int(actual_drivers),
                "evaluated_at": now_utc,
                "id": row["id"],
            },
        )
    if rows:
        db.commit()


@router.get("/forecast/history")
def get_demand_forecast_history(
    city_code: str = "obolensk",
    branch_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    from uuid import UUID

    requested_branch_id = None
    if branch_id:
        try:
            requested_branch_id = UUID(branch_id)
        except ValueError as exc:
            raise HTTPException(422, "Некорректный идентификатор филиала") from exc
    city, scoped_branch_id = _resolve_scope(
        db, dispatcher, city_code, requested_branch_id
    )
    branch_filter = (
        "AND branch_id = :branch_id"
        if scoped_branch_id is not None
        else "AND branch_id IS NULL"
    )
    rows = db.execute(
        text(
            f"""
            SELECT id, target_hour, generated_at, forecast_orders,
                   forecast_drivers_needed, forecast_drivers_available,
                   forecast_shortage, actual_orders,
                   actual_drivers_available, confidence, model_version,
                   evaluated_at
            FROM demand_forecast_snapshots
            WHERE city_id = :city_id {branch_filter}
            ORDER BY generated_at DESC, target_hour
            LIMIT :limit
            """
        ),
        {
            "city_id": city.id,
            "branch_id": scoped_branch_id,
            "limit": limit,
        },
    ).mappings().all()
    return {
        "city_code": city.code,
        "branch_id": str(scoped_branch_id) if scoped_branch_id else None,
        "items": [
            {
                "id": str(row["id"]),
                "target_hour": row["target_hour"].isoformat(),
                "generated_at": row["generated_at"].isoformat(),
                "forecast_orders": float(row["forecast_orders"]),
                "drivers_needed": row["forecast_drivers_needed"],
                "drivers_available": float(row["forecast_drivers_available"]),
                "shortage": row["forecast_shortage"],
                "actual_orders": row["actual_orders"],
                "actual_drivers_available": row["actual_drivers_available"],
                "confidence": row["confidence"],
                "model_version": row["model_version"],
                "evaluated_at": (
                    row["evaluated_at"].isoformat()
                    if row["evaluated_at"]
                    else None
                ),
            }
            for row in rows
        ],
    }


@router.get("/forecast/accuracy")
def get_demand_forecast_accuracy(
    city_code: str = "obolensk",
    branch_id: str | None = None,
    days: int = Query(default=30, ge=1, le=180),
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    from uuid import UUID

    requested_branch_id = None
    if branch_id:
        try:
            requested_branch_id = UUID(branch_id)
        except ValueError as exc:
            raise HTTPException(422, "Некорректный идентификатор филиала") from exc
    city, scoped_branch_id = _resolve_scope(
        db, dispatcher, city_code, requested_branch_id
    )
    now_utc = datetime.now(timezone.utc)
    _evaluate_pending(db, city.id, scoped_branch_id, now_utc)
    branch_filter = (
        "AND branch_id = :branch_id"
        if scoped_branch_id is not None
        else "AND branch_id IS NULL"
    )
    rows = db.execute(
        text(
            f"""
            SELECT forecast_orders, actual_orders,
                   forecast_drivers_available, actual_drivers_available
            FROM demand_forecast_snapshots
            WHERE city_id = :city_id
              {branch_filter}
              AND generated_at >= :since
              AND actual_orders IS NOT NULL
            """
        ),
        {
            "city_id": city.id,
            "branch_id": scoped_branch_id,
            "since": now_utc - timedelta(days=days),
        },
    ).mappings().all()

    if not rows:
        return {
            "city_code": city.code,
            "evaluated_hours": 0,
            "mae_orders": None,
            "mae_drivers": None,
            "message": "Пока недостаточно завершённых часов для оценки точности",
        }

    order_errors = [
        abs(float(row["forecast_orders"]) - int(row["actual_orders"]))
        for row in rows
    ]
    driver_errors = [
        abs(
            float(row["forecast_drivers_available"])
            - int(row["actual_drivers_available"] or 0)
        )
        for row in rows
    ]
    return {
        "city_code": city.code,
        "branch_id": str(scoped_branch_id) if scoped_branch_id else None,
        "evaluated_hours": len(rows),
        "mae_orders": round(mean(order_errors), 2),
        "mae_drivers": round(mean(driver_errors), 2),
        "period_days": days,
        "model_version": MODEL_VERSION,
    }
