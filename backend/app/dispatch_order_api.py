
from datetime import datetime, timedelta, timezone
from math import asin, cos, radians, sin, sqrt
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select, func
from sqlalchemy.orm import Session

from app.database import get_db
from app.dispatch_monitoring import operational_snapshot, order_diagnostics
from app.legal_dispatch_gate import legal_eligibility
from app.driver_order_offer_models import DriverOrderOffer
from app.models import (
    Branch,
    City,
    DispatcherProfile,
    DriverLocation,
    DriverProfile,
    Order,
    OrderStatusHistory,
    User,
    Vehicle,
)
from app.trip_feedback import TripFeedback, feedback_data, support_timestamp
from app.security import get_current_dispatcher
from app.dispatcher_automation_api import get_effective_dispatcher_automation


router = APIRouter(
    prefix="/api/v1/dispatch",
    tags=["Dispatcher Orders"],
)

ACTIVE_ORDER_STATUSES = (
    "assigned",
    "arrived",
    "in_progress",
)

OFFER_RESPONSE_TIMEOUT_SECONDS = 13

GPS_MAX_AGE = timedelta(minutes=10)
GPS_FUTURE_TOLERANCE = timedelta(minutes=1)

NO_AVAILABLE_DRIVERS_MESSAGE = (
    "Нет свободных водителей с актуальным GPS и подходящим автомобилем"
)


class AssignDriverRequest(BaseModel):
    driver_user_id: UUID
    vehicle_id: UUID


def get_dispatcher_profile(
    db: Session,
    dispatcher: User,
) -> DispatcherProfile:
    profile = db.get(
        DispatcherProfile,
        dispatcher.id,
    )

    if profile is None or not profile.is_active:
        raise HTTPException(
            403,
            "Доступ диспетчера запрещён",
        )

    if profile.role == "dispatcher":
        if profile.branch_id is None:
            raise HTTPException(
                403,
                "Диспетчер не привязан к таксопарку",
            )

        branch = db.get(
            Branch,
            profile.branch_id,
        )

        if branch is None or not branch.is_active:
            raise HTTPException(
                403,
                "Таксопарк диспетчера недоступен",
            )

    elif profile.role != "chief_dispatcher":
        raise HTTPException(
            403,
            "Неизвестная роль диспетчера",
        )

    return profile


def ensure_order_access(
    profile: DispatcherProfile,
    order: Order,
) -> None:
    if profile.role == "dispatcher":
        if order.branch_id != profile.branch_id:
            raise HTTPException(
                404,
                "Заказ не найден",
            )


def build_order_timeline(
    db: Session,
    order: Order,
) -> list[dict]:
    """
    Собирает хронологию заказа из существующих журналов.
    Использует только сохранённые даты и статусы.
    """
    status_labels = {
        "new": "Новый",
        "accepted": "Автоматический поиск водителя",
        "assigned": "Водитель назначен",
        "arrived": "Водитель прибыл",
        "in_progress": "Поездка началась",
        "completed": "Поездка завершена",
        "cancelled": "Заказ отменён",
        "no_driver_found": "Свободных машин не найдено",
    }
    offer_status_labels = {
        "accepted": "Водитель принял предложение",
        "rejected": "Водитель отказался от предложения",
        "expired": "Время ожидания ответа истекло",
        "cancelled": "Предложение отменено",
    }

    history_rows = db.scalars(
        select(OrderStatusHistory)
        .where(OrderStatusHistory.order_id == order.id)
        .order_by(
            OrderStatusHistory.created_at.asc(),
            OrderStatusHistory.id.asc(),
        )
    ).all()
    offer_rows = db.scalars(
        select(DriverOrderOffer)
        .where(DriverOrderOffer.order_id == order.id)
        .order_by(
            DriverOrderOffer.offered_at.asc(),
            DriverOrderOffer.created_at.asc(),
            DriverOrderOffer.attempt_number.asc(),
        )
    ).all()

    user_ids = {
        row.changed_by_user_id
        for row in history_rows
        if row.changed_by_user_id is not None
    }
    user_ids.update(
        row.driver_user_id
        for row in offer_rows
        if row.driver_user_id is not None
    )

    users_by_id = {}
    if user_ids:
        users = db.scalars(
            select(User).where(User.id.in_(user_ids))
        ).all()
        users_by_id = {user.id: user for user in users}

    vehicle_ids = {
        row.vehicle_id
        for row in offer_rows
        if row.vehicle_id is not None
    }
    vehicles_by_id = {}
    if vehicle_ids:
        vehicles = db.scalars(
            select(Vehicle).where(Vehicle.id.in_(vehicle_ids))
        ).all()
        vehicles_by_id = {
            vehicle.id: vehicle
            for vehicle in vehicles
        }

    events = [
        {
            "event_id": f"created:{order.id}",
            "event_type": "order_created",
            "occurred_at": order.created_at,
            "title": "Заказ создан",
            "description": "Клиент оформил заказ",
            "actor": None,
        }
    ]

    for row in history_rows:
        actor = users_by_id.get(row.changed_by_user_id)
        old_label = status_labels.get(
            row.old_status,
            row.old_status or "—",
        )
        new_label = status_labels.get(
            row.new_status,
            row.new_status,
        )
        events.append(
            {
                "event_id": f"status:{row.id}",
                "event_type": "order_status",
                "occurred_at": row.created_at,
                "title": new_label,
                "description": (
                    f"Статус изменён: {old_label} → {new_label}"
                ),
                "actor": (
                    actor.username
                    if actor is not None
                    else None
                ),
            }
        )

    for offer in offer_rows:
        driver = users_by_id.get(offer.driver_user_id)
        vehicle = vehicles_by_id.get(offer.vehicle_id)
        driver_name = (
            driver.username
            if driver is not None and driver.username
            else "Водитель"
        )

        vehicle_description = None
        if vehicle is not None:
            vehicle_description = " ".join(
                part
                for part in (
                    vehicle.make,
                    vehicle.model,
                    vehicle.color,
                )
                if part
            )
            if vehicle.license_plate:
                vehicle_description = (
                    f"{vehicle_description} · {vehicle.license_plate}"
                    if vehicle_description
                    else vehicle.license_plate
                )

        offer_details = [
            f"Попытка №{offer.attempt_number}",
            f"Водитель: {driver_name}",
        ]
        if vehicle_description:
            offer_details.append(
                f"Автомобиль: {vehicle_description}"
            )
        if offer.distance_meters is not None:
            offer_details.append(
                f"Расстояние до подачи: {offer.distance_meters} м"
            )

        events.append(
            {
                "event_id": f"offer:{offer.id}:sent",
                "event_type": "driver_offer_sent",
                "occurred_at": offer.offered_at,
                "title": "Заказ предложен водителю",
                "description": " · ".join(offer_details),
                "actor": None,
            }
        )

        if offer.status == "pending" or offer.responded_at is None:
            continue

        events.append(
            {
                "event_id": f"offer:{offer.id}:response",
                "event_type": f"driver_offer_{offer.status}",
                "occurred_at": offer.responded_at,
                "title": offer_status_labels.get(
                    offer.status,
                    "Статус предложения изменён",
                ),
                "description": (
                    f"Попытка №{offer.attempt_number} · "
                    f"Водитель: {driver_name}"
                ),
                "actor": (
                    driver_name
                    if offer.status in ("accepted", "rejected")
                    else None
                ),
            }
        )

    events.sort(
        key=lambda event: normalize_datetime(
            event["occurred_at"]
        )
    )
    return events


@router.get("/orders/{order_id}")
def get_dispatch_order(
    order_id: UUID,
    city_code: str | None = None,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    """
    Возвращает полную карточку заказа для диспетчера.

    Обычный диспетчер видит только заказы своего филиала.
    Главный диспетчер может дополнительно ограничить запрос
    выбранным городом через city_code.
    """
    profile = get_dispatcher_profile(
        db,
        dispatcher,
    )

    order = db.get(
        Order,
        order_id,
    )

    if order is None:
        raise HTTPException(
            404,
            "Заказ не найден",
        )

    ensure_order_access(
        profile,
        order,
    )

    city = db.get(
        City,
        order.city_id,
    )

    if city is None or not city.is_active:
        raise HTTPException(
            404,
            "Заказ не найден",
        )

    if (
        profile.role == "chief_dispatcher"
        and city_code
        and city.code != city_code
    ):
        raise HTTPException(
            404,
            "Заказ не найден",
        )

    return {
        "id": order.id,
        "public_number": order.public_number,
        "city_id": order.city_id,
        "tariff_id": order.tariff_id,
        "branch_id": order.branch_id,
        "city_code": city.code,
        "passenger_user_id": order.passenger_user_id,
        "driver_user_id": order.driver_user_id,
        "vehicle_id": order.vehicle_id,
        "customer_name": order.customer_name,
        "customer_phone": order.customer_phone,
        "pickup_address": order.pickup_address,
        "destination_address": order.destination_address,
        "pickup_latitude": order.pickup_latitude,
        "pickup_longitude": order.pickup_longitude,
        "destination_latitude": order.destination_latitude,
        "destination_longitude": order.destination_longitude,
        "route_distance_meters": order.route_distance_meters,
        "route_duration_seconds": order.route_duration_seconds,
        "routing_provider": order.routing_provider,
        "status": order.status,
        "payment_method": order.payment_method,
        "price_rub": order.price_rub,
        "price_kopecks": order.price_kopecks,
        "dynamic_pricing_settings_id": (
            order.dynamic_pricing_settings_id
        ),
        "dynamic_pricing_multiplier": (
            order.dynamic_pricing_multiplier
        ),
        "dynamic_driver_distance_km": (
            order.dynamic_driver_distance_km
        ),
        "fare_dynamic_adjustment_kopecks": (
            order.fare_dynamic_adjustment_kopecks
        ),
        "dynamic_pricing_breakdown": (
            order.dynamic_pricing_breakdown
        ),
        "fare_base_price_kopecks": (
            order.fare_base_price_kopecks
        ),
        "fare_distance_price_kopecks": (
            order.fare_distance_price_kopecks
        ),
        "fare_time_price_kopecks": (
            order.fare_time_price_kopecks
        ),
        "fare_limit_adjustment_kopecks": (
            order.fare_limit_adjustment_kopecks
        ),
        "child_seat": order.child_seat,
        "animal_transport": order.animal_transport,
        "cargo_vehicle": order.cargo_vehicle,
        "cargo_description": order.cargo_description,
        "cargo_loaders": order.cargo_loaders,
        "child_seat_surcharge_kopecks": (
            order.child_seat_surcharge_kopecks
        ),
        "animal_transport_surcharge_kopecks": (
            order.animal_transport_surcharge_kopecks
        ),
        "cargo_vehicle_surcharge_kopecks": (
            order.cargo_vehicle_surcharge_kopecks
        ),
        "cargo_loaders_surcharge_kopecks": (
            order.cargo_loaders_surcharge_kopecks
        ),
        "comment": order.comment,
        "created_at": order.created_at,
        "updated_at": order.updated_at,
        "diagnostics": order_diagnostics(db, order),
        "timeline": build_order_timeline(db, order),
        "feedback": feedback_data(db, order.id),
    }


def normalize_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def calculate_distance_meters(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    earth_radius_meters = 6_371_000

    lat1_rad = radians(lat1)
    lat2_rad = radians(lat2)

    delta_lat = radians(lat2 - lat1)
    delta_lon = radians(lon2 - lon1)

    a = (
        sin(delta_lat / 2) ** 2
        + cos(lat1_rad)
        * cos(lat2_rad)
        * sin(delta_lon / 2) ** 2
    )

    return (
        2
        * earth_radius_meters
        * asin(sqrt(min(1.0, a)))
    )


def validate_order_for_assignment(
    db: Session,
    order: Order,
) -> City:
    city = db.get(
        City,
        order.city_id,
    )

    if city is None or not city.is_active:
        raise HTTPException(
            409,
            "Город заказа недоступен",
        )

    if order.status != "accepted":
        raise HTTPException(
            409,
            "Заказ должен иметь статус accepted",
        )

    if order.driver_user_id is not None:
        raise HTTPException(
            409,
            "К заказу уже назначен водитель",
        )

    return city


def get_busy_driver_ids(
    db: Session,
) -> set[UUID]:
    rows = db.scalars(
        select(Order.driver_user_id).where(
            Order.driver_user_id.is_not(None),
            Order.status.in_(ACTIVE_ORDER_STATUSES),
        )
    ).all()

    return set(rows)


def get_eligible_branch_condition(
    order: Order,
):
    """
    Водители соответствующего таксопарка и самостоятельные
    водители участвуют в распределении на равных условиях.

    Водители других таксопарков не допускаются.
    """
    return or_(
        DriverProfile.branch_id == order.branch_id,
        DriverProfile.branch_id.is_(None),
    )


def get_available_driver_candidates(
    db: Session,
    order: Order,
    excluded_driver_ids: set[UUID] | None = None,
) -> list[tuple]:
    if (
        order.pickup_latitude is None
        or order.pickup_longitude is None
    ):
        raise HTTPException(
            409,
            "У заказа отсутствуют GPS-координаты подачи",
        )

    now = datetime.now(timezone.utc)
    oldest_allowed = now - GPS_MAX_AGE
    newest_allowed = now + GPS_FUTURE_TOLERANCE

    busy_driver_ids = get_busy_driver_ids(db)

    excluded_driver_ids = excluded_driver_ids or set()

    pending_rows = db.scalars(
        select(DriverOrderOffer.driver_user_id).where(
            DriverOrderOffer.status == "pending",
            DriverOrderOffer.expires_at > now,
        )
    ).all()

    drivers_with_pending_offers = set(pending_rows)

    driver_profiles = db.scalars(
        select(DriverProfile).where(
            DriverProfile.is_active.is_(True),
            DriverProfile.is_online.is_(True),
            DriverProfile.city_id == order.city_id,
            get_eligible_branch_condition(order),
        )
    ).all()

    candidates = []

    for driver_profile in driver_profiles:
        driver_id = driver_profile.user_id

        if driver_id in busy_driver_ids:
            continue

        if driver_id in excluded_driver_ids:
            continue

        if driver_id in drivers_with_pending_offers:
            continue

        driver_user = db.get(
            User,
            driver_id,
        )

        if driver_user is None or not driver_user.is_active:
            continue

        location = db.get(
            DriverLocation,
            driver_id,
        )

        if location is None:
            continue

        recorded_at = normalize_datetime(
            location.recorded_at
        )

        if recorded_at < oldest_allowed:
            continue

        if recorded_at > newest_allowed:
            continue

        vehicles = db.scalars(
            select(Vehicle)
            .where(
                Vehicle.driver_user_id == driver_id,
                Vehicle.city_id == order.city_id,
                Vehicle.is_active.is_(True),
            )
            .order_by(Vehicle.id)
        ).all()

        if not vehicles:
            continue

        # Prevent unverified drivers from receiving even an offer.
        vehicle = next((v for v in vehicles if legal_eligibility(
            db, driver_id, v.id, child_seats_required=bool(order.child_seat)
        )[0]), None)
        if vehicle is None:
            continue

        distance = calculate_distance_meters(
            order.pickup_latitude,
            order.pickup_longitude,
            location.latitude,
            location.longitude,
        )

        rating = float(driver_profile.rating or 0)

        candidates.append(
            (
                distance,
                -rating,
                str(driver_id),
                driver_profile,
                vehicle,
            )
        )

    candidates.sort(
        key=lambda item: (
            item[0],
            item[1],
            item[2],
        )
    )

    return candidates


def create_next_driver_offer(
    db: Session,
    order: Order,
) -> dict:
    """
    Создаёт следующее предложение заказа.

    Если действующее предложение уже существует,
    повторно его не создаёт.

    Истёкшие предложения переводятся в expired.
    Водители, которым заказ уже предлагался, повторно
    в рамках этого заказа не выбираются.
    """
    now = datetime.now(timezone.utc)

    pending_offer = db.scalar(
        select(DriverOrderOffer)
        .where(
            DriverOrderOffer.order_id == order.id,
            DriverOrderOffer.status == "pending",
        )
        .with_for_update()
    )

    if pending_offer is not None:
        expires_at = normalize_datetime(
            pending_offer.expires_at
        )

        if expires_at > now:
            return {
                "success": True,
                "offered": True,
                "offer_id": str(pending_offer.id),
                "order_id": str(order.id),
                "driver_user_id": str(
                    pending_offer.driver_user_id
                ),
                "vehicle_id": str(
                    pending_offer.vehicle_id
                ),
                "attempt_number": pending_offer.attempt_number,
                "response_timeout_seconds": (
                    pending_offer.response_timeout_seconds
                ),
                "expires_at": pending_offer.expires_at,
                "distance_to_pickup_meters": (
                    pending_offer.distance_meters
                ),
                "message": (
                    "Предложение заказа уже ожидает ответа водителя"
                ),
            }

        pending_offer.status = "expired"
        pending_offer.responded_at = now

    if order.status != "accepted":
        raise HTTPException(
            409,
            "Предлагать можно только принятый заказ",
        )

    if order.driver_user_id is not None:
        raise HTTPException(
            409,
            "К заказу уже назначен водитель",
        )

    automation = get_effective_dispatcher_automation(
        db,
        order.city_id,
        order.branch_id,
    )
    if not automation["enabled"]:
        # Preserve any expired-offer transition, but do not start another wave.
        db.commit()
        return {
            "success": True,
            "offered": False,
            "assigned": False,
            "automation_enabled": False,
            "message": "Автоматизация отключена. Требуется ручное назначение водителя.",
            "order_id": str(order.id),
            "public_number": order.public_number,
            "status": order.status,
        }

    previous_offers = db.scalars(
        select(DriverOrderOffer.driver_user_id).where(
            DriverOrderOffer.order_id == order.id,
        )
    ).all()

    excluded_driver_ids = set(previous_offers)

    candidates = get_available_driver_candidates(
        db=db,
        order=order,
        excluded_driver_ids=excluded_driver_ids,
    )

    if not candidates:
        try:
            db.commit()
        except Exception:
            db.rollback()
            raise

        raise HTTPException(
            409,
            NO_AVAILABLE_DRIVERS_MESSAGE,
        )

    distance, _, _, selected_driver, selected_vehicle = (
        candidates[0]
    )

    attempt_number = len(previous_offers) + 1

    offer = DriverOrderOffer(
        order_id=order.id,
        driver_user_id=selected_driver.user_id,
        vehicle_id=selected_vehicle.id,
        status="pending",
        attempt_number=attempt_number,
        response_timeout_seconds=(
            OFFER_RESPONSE_TIMEOUT_SECONDS
        ),
        distance_meters=int(round(distance)),
        offered_at=now,
        expires_at=(
            now
            + timedelta(
                seconds=OFFER_RESPONSE_TIMEOUT_SECONDS
            )
        ),
    )

    db.add(offer)

    try:
        db.commit()
        db.refresh(offer)
    except Exception:
        db.rollback()
        raise

    return {
        "success": True,
        "offered": True,
        "offer_id": str(offer.id),
        "order_id": str(order.id),
        "public_number": order.public_number,
        "status": order.status,
        "driver_user_id": str(offer.driver_user_id),
        "vehicle_id": str(offer.vehicle_id),
        "attempt_number": offer.attempt_number,
        "response_timeout_seconds": (
            offer.response_timeout_seconds
        ),
        "expires_at": offer.expires_at,
        "distance_to_pickup_meters": (
            offer.distance_meters
        ),
        "city_code": db.get(City, order.city_id).code,
        "message": (
            "Предложение заказа отправлено водителю"
        ),
    }


def process_expired_driver_offers(
    db: Session,
    limit: int = 100,
    *,
    advance_to_next: bool = True,
) -> int:
    """
    Обрабатывает просроченные предложения.

    Заказ блокируется перед изменением предложения, чтобы
    обработчик не конкурировал с принятием заказа водителем
    или ручным назначением диспетчера.
    """
    now = datetime.now(timezone.utc)

    expired_order_ids = db.scalars(
        select(DriverOrderOffer.order_id)
        .where(
            DriverOrderOffer.status == "pending",
            DriverOrderOffer.expires_at <= now,
        )
        .order_by(DriverOrderOffer.expires_at)
        .limit(limit)
    ).all()

    processed_orders = 0

    for order_id in dict.fromkeys(expired_order_ids):
        order = db.scalar(
            select(Order)
            .where(Order.id == order_id)
            .with_for_update()
        )

        if order is None:
            continue

        if order.status != "accepted" or order.driver_user_id is not None:
            stale_offers = db.scalars(
                select(DriverOrderOffer)
                .where(
                    DriverOrderOffer.order_id == order.id,
                    DriverOrderOffer.status == "pending",
                )
                .with_for_update()
            ).all()

            for offer in stale_offers:
                offer.status = "cancelled"
                offer.responded_at = now

            db.commit()
            processed_orders += 1
            continue

        if not advance_to_next:
            stale_offers = db.scalars(
                select(DriverOrderOffer).where(
                    DriverOrderOffer.order_id == order.id,
                    DriverOrderOffer.status == "pending",
                    DriverOrderOffer.expires_at <= now,
                ).with_for_update()
            ).all()
            for offer in stale_offers:
                offer.status = "expired"
                offer.responded_at = now
            db.commit()
            processed_orders += 1
            continue

        try:
            create_next_driver_offer(
                db=db,
                order=order,
            )
            processed_orders += 1
        except HTTPException as exc:
            if (
                exc.status_code == 409
                and exc.detail == NO_AVAILABLE_DRIVERS_MESSAGE
            ):
                # Истёкшее предложение уже сохранено как expired.
                # Заказ остаётся принятым и ждёт диспетчера.
                processed_orders += 1
                continue

            db.rollback()
            raise


    return processed_orders


def save_driver_assignment(
    db: Session,
    order: Order,
    driver_profile: DriverProfile,
    vehicle: Vehicle,
    dispatcher: User,
    city: City,
    distance_meters: float | None = None,
) -> dict:
    permitted, blockers = legal_eligibility(db, driver_profile.user_id, vehicle.id,
        child_seats_required=bool(order.child_seat))
    if not permitted:
        raise HTTPException(409, {"code": "LEGAL_DISPATCH_BLOCKED", "reasons": list(blockers)})
    old_status = order.status
    now = datetime.now(timezone.utc)

    pending_offers = db.scalars(
        select(DriverOrderOffer)
        .where(
            DriverOrderOffer.order_id == order.id,
            DriverOrderOffer.status == "pending",
        )
        .with_for_update()
    ).all()

    for offer in pending_offers:
        offer.status = "cancelled"
        offer.responded_at = now

    order.driver_user_id = driver_profile.user_id
    order.vehicle_id = vehicle.id
    order.status = "assigned"
    order.updated_at = now

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            old_status=old_status,
            new_status="assigned",
            changed_by_user_id=dispatcher.id,
        )
    )

    try:
        db.commit()
        db.refresh(order)

    except Exception:
        db.rollback()
        raise

    result = {
        "success": True,
        "message": "Водитель назначен на заказ",
        "order_id": str(order.id),
        "public_number": order.public_number,
        "status": order.status,
        "driver_user_id": str(order.driver_user_id),
        "vehicle_id": str(order.vehicle_id),
        "city_code": city.code,
    }

    if distance_meters is not None:
        result["distance_to_pickup_meters"] = round(
            distance_meters
        )

    return result


@router.get("/orders/{order_id}/available-drivers")
def list_available_drivers_for_order(
    order_id: UUID,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = get_dispatcher_profile(
        db,
        dispatcher,
    )

    order = db.get(
        Order,
        order_id,
    )

    if order is None:
        raise HTTPException(
            404,
            "Заказ не найден",
        )

    ensure_order_access(profile, order)

    if order.status != "accepted":
        raise HTTPException(
            409,
            "Список водителей доступен для принятого заказа",
        )

    if order.driver_user_id is not None:
        raise HTTPException(
            409,
            "К заказу уже назначен водитель",
        )

    city = db.get(
        City,
        order.city_id,
    )

    if city is None or not city.is_active:
        raise HTTPException(
            409,
            "Город заказа недоступен",
        )

    busy_driver_ids = get_busy_driver_ids(db)
    pending_offer_driver_ids = set(
        db.scalars(
            select(DriverOrderOffer.driver_user_id).where(
                DriverOrderOffer.status == "pending",
                DriverOrderOffer.expires_at > datetime.now(timezone.utc),
            )
        ).all()
    )

    driver_profiles = db.scalars(
        select(DriverProfile).where(
            DriverProfile.is_active.is_(True),
            DriverProfile.is_online.is_(True),
            DriverProfile.city_id == order.city_id,
            get_eligible_branch_condition(order),
        )
    ).all()

    drivers = []

    for driver_profile in driver_profiles:
        driver_id = driver_profile.user_id

        if driver_id in busy_driver_ids or driver_id in pending_offer_driver_ids:
            continue

        driver_user = db.get(
            User,
            driver_id,
        )

        if driver_user is None or not driver_user.is_active:
            continue

        vehicles = db.scalars(
            select(Vehicle)
            .where(
                Vehicle.driver_user_id == driver_id,
                Vehicle.city_id == order.city_id,
                Vehicle.is_active.is_(True),
            )
            .order_by(Vehicle.id)
        ).all()

        for vehicle in vehicles:
            location = db.get(
                DriverLocation,
                driver_id,
            )

            drivers.append(
                {
                    "driver_user_id": str(driver_id),
                    "username": driver_user.username,
                    "phone": driver_user.phone,
                    "rating": str(driver_profile.rating),
                    "is_online": driver_profile.is_online,
                    "location": (
                        {
                            "latitude": location.latitude,
                            "longitude": location.longitude,
                            "recorded_at": location.recorded_at,
                        }
                        if location is not None
                        else None
                    ),
                    "vehicle": {
                        "id": str(vehicle.id),
                        "make": vehicle.make,
                        "model": vehicle.model,
                        "color": vehicle.color,
                        "license_plate": vehicle.license_plate,
                    },
                }
            )

    drivers.sort(
        key=lambda item: (
            -float(item["rating"]),
            item["username"] or "",
        )
    )

    return {
        "order_id": str(order.id),
        "public_number": order.public_number,
        "city_code": city.code,
        "drivers_count": len(drivers),
        "drivers": drivers,
    }


@router.post("/orders/{order_id}/assign")
def assign_order_to_driver(
    order_id: UUID,
    payload: AssignDriverRequest,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = get_dispatcher_profile(
        db,
        dispatcher,
    )

    order = db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
    )

    if order is None:
        raise HTTPException(
            404,
            "Заказ не найден",
        )

    ensure_order_access(profile, order)

    city = validate_order_for_assignment(
        db,
        order,
    )

    driver_profile = db.get(
        DriverProfile,
        payload.driver_user_id,
    )

    if (
        driver_profile is None
        or not driver_profile.is_active
        or not driver_profile.is_online
    ):
        raise HTTPException(
            409,
            "Водитель неактивен или не находится на линии",
        )

    driver_user = db.get(
        User,
        payload.driver_user_id,
    )

    if driver_user is None or not driver_user.is_active:
        raise HTTPException(
            409,
            "Учётная запись водителя недоступна",
        )

    if driver_profile.city_id != order.city_id:
        raise HTTPException(
            409,
            "Водитель относится к другому городу",
        )

    branch_allowed = (
        driver_profile.branch_id == order.branch_id
        or driver_profile.branch_id is None
    )

    if not branch_allowed:
        raise HTTPException(
            409,
            "Водитель относится к другому таксопарку",
        )

    vehicle = db.get(
        Vehicle,
        payload.vehicle_id,
    )

    if (
        vehicle is None
        or not vehicle.is_active
        or vehicle.driver_user_id != payload.driver_user_id
        or vehicle.city_id != order.city_id
    ):
        raise HTTPException(
            409,
            "Автомобиль недоступен или не принадлежит водителю",
        )

    busy_driver_ids = get_busy_driver_ids(db)

    if payload.driver_user_id in busy_driver_ids:
        raise HTTPException(
            409,
            "У водителя уже есть активный заказ",
        )

    pending_offer = db.scalar(
        select(DriverOrderOffer.id).where(
            DriverOrderOffer.driver_user_id == payload.driver_user_id,
            DriverOrderOffer.status == "pending",
            DriverOrderOffer.expires_at > datetime.now(timezone.utc),
        ).limit(1)
    )
    if pending_offer is not None:
        raise HTTPException(
            409,
            "Водитель уже рассматривает другое предложение",
        )

    return save_driver_assignment(
        db=db,
        order=order,
        driver_profile=driver_profile,
        vehicle=vehicle,
        dispatcher=dispatcher,
        city=city,
    )


@router.post("/orders/{order_id}/auto-assign")
def auto_assign_order(
    order_id: UUID,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = get_dispatcher_profile(
        db,
        dispatcher,
    )

    order = db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
    )

    if order is None:
        raise HTTPException(
            404,
            "Заказ не найден",
        )

    ensure_order_access(profile, order)

    automation = get_effective_dispatcher_automation(
        db,
        order.city_id,
        order.branch_id,
    )
    if not automation["enabled"]:
        raise HTTPException(
            409,
            "Автоматизация отключена. Назначьте водителя вручную.",
        )

    validate_order_for_assignment(
        db,
        order,
    )

    return create_next_driver_offer(
        db=db,
        order=order,
    )


@router.post("/orders/{order_id}/accept")
def accept_order_and_assign_driver(
    order_id: UUID,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = get_dispatcher_profile(
        db,
        dispatcher,
    )

    order = db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
    )

    if order is None:
        raise HTTPException(
            404,
            "Заказ не найден",
        )

    ensure_order_access(profile, order)

    if order.status != "new":
        raise HTTPException(
            409,
            "Принять можно только новый заказ",
        )

    old_status = order.status
    order.status = "accepted"
    order.updated_at = datetime.now(timezone.utc)

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            old_status=old_status,
            new_status="accepted",
            changed_by_user_id=dispatcher.id,
        )
    )

    try:
        db.commit()
        db.refresh(order)
    except Exception:
        db.rollback()
        raise

    automation = get_effective_dispatcher_automation(
        db,
        order.city_id,
        order.branch_id,
    )
    if not automation["enabled"]:
        return {
            "success": True,
            "accepted": True,
            "offered": False,
            "assigned": False,
            "automation_enabled": False,
            "message": "Заказ принят. Автоматизация отключена — назначьте водителя вручную.",
            "order_id": str(order.id),
            "public_number": order.public_number,
            "status": "accepted",
            "driver_user_id": None,
            "vehicle_id": None,
        }

    try:
        assignment_result = auto_assign_order(
            order_id=order_id,
            dispatcher=dispatcher,
            db=db,
        )

        assignment_result["accepted"] = True
        assignment_result["message"] = (
            "Заказ принят. Предложение отправлено водителю."
        )

        return assignment_result

    except HTTPException as exc:
        if (
            exc.status_code == 409
            and exc.detail == NO_AVAILABLE_DRIVERS_MESSAGE
        ):
            return {
                "success": True,
                "accepted": True,
                "offered": False,
                "assigned": False,
                "message": (
                    "Заказ принят. Свободных водителей нет, "
                    "автопоиск продолжается."
                ),
                "order_id": str(order.id),
                "public_number": order.public_number,
                "status": "accepted",
                "driver_user_id": None,
                "vehicle_id": None,
            }

        raise

class FeedbackReply(BaseModel):
    turn: int | None = Field(default=None, ge=0)
    message: str = Field(min_length=1, max_length=1500)
    reply: str = Field(min_length=1, max_length=1500)


@router.put("/orders/{order_id}/feedback/reply")
def reply_to_feedback(order_id: UUID, data: FeedbackReply,
                      dispatcher: User = Depends(get_current_dispatcher), db: Session = Depends(get_db)):
    profile = get_dispatcher_profile(db, dispatcher)
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(404, "Заказ не найден")
    ensure_order_access(profile, order)
    row = db.get(TripFeedback, order_id)
    if data.turn is not None and feedback_data(db, order_id)["turn"] != data.turn:
        raise HTTPException(409, "Переписка обновилась. Откройте заказ повторно.")
    if row is None or row.message != data.message:
        raise HTTPException(409, "Обращение изменилось. Откройте заказ повторно.")
    reply = data.reply.strip()
    if not reply:
        raise HTTPException(422, "Введите ответ")
    if row.reply and row.reply != reply:
        raise HTTPException(409, "На обращение уже ответили. Откройте заказ повторно.")
    if not row.reply:
        row.reply_at = datetime.now(timezone.utc)
        row.reply_seen = False
    row.reply = reply
    db.commit()
    return feedback_data(db, order_id)

@router.get("/support/inbox")
def support_inbox(city_code: str, answered: bool = False, offset: int = Query(0, ge=0),
                  number: str = Query("", max_length=80),
                  dispatcher: User = Depends(get_current_dispatcher), db: Session = Depends(get_db)):
    profile = get_dispatcher_profile(db, dispatcher)
    query = (select(Order.id, Order.public_number, TripFeedback.message, TripFeedback.message_at, Order.created_at)
             .join(TripFeedback, TripFeedback.order_id == Order.id)
             .join(City, City.id == Order.city_id)
             .where(City.code == city_code, City.is_active.is_(True), TripFeedback.message.is_not(None)))
    if profile.role == "dispatcher":
        query = query.where(Order.branch_id == profile.branch_id)
    if number.strip():
        query = query.where(Order.public_number.contains(number.strip().upper(), autoescape=True))
    state = TripFeedback.reply.is_not(None) if answered else TripFeedback.reply.is_(None)
    rows = db.execute(query.where(state).order_by(func.coalesce(TripFeedback.message_at, Order.created_at), Order.id).offset(offset).limit(26)).all()
    return {"items": [{"id": row.id, "number": row.public_number, "message": row.message, "message_at": support_timestamp(row.message_at or row.created_at)}
                      for row in rows[:25]], "has_more": len(rows) > 25}

@router.get("/operations")
def support_operations(city_code: str, dispatcher: User = Depends(get_current_dispatcher),
                       db: Session = Depends(get_db)):
    profile = get_dispatcher_profile(db, dispatcher)
    city = db.scalar(select(City).where(City.code == city_code, City.is_active.is_(True)))
    if city is None:
        raise HTTPException(404, "Город не найден")
    return operational_snapshot(db, city_code, profile.branch_id,
                                restrict_branch=profile.role == "dispatcher")

@router.get("/analytics/summary")
def dispatch_analytics_summary(
    period_hours: int = Query(default=24, ge=1, le=168),
    city_code: str = Query(default="obolensk", min_length=2, max_length=80),
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    """Aggregated pilot operations KPIs; returns no passenger or driver PII."""
    profile = get_dispatcher_profile(db, dispatcher)
    city = db.scalar(
        select(City).where(
            City.code == city_code,
            City.is_active.is_(True),
        )
    )
    if city is None:
        raise HTTPException(404, "Город не найден или неактивен")

    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=period_hours)
    order_filters = [
        Order.city_id == city.id,
        Order.created_at >= since,
    ]
    if profile.role == "dispatcher":
        order_filters.append(Order.branch_id == profile.branch_id)

    status_rows = db.execute(
        select(Order.status, func.count(Order.id))
        .where(*order_filters)
        .group_by(Order.status)
    ).all()
    by_status = {status: int(count) for status, count in status_rows}
    total_orders = sum(by_status.values())
    cancelled_orders = by_status.get("cancelled", 0) + by_status.get("no_driver_found", 0)

    assignment_rows = db.execute(
        select(
            Order.created_at,
            func.min(OrderStatusHistory.created_at),
        )
        .join(OrderStatusHistory, OrderStatusHistory.order_id == Order.id)
        .where(
            *order_filters,
            OrderStatusHistory.new_status == "assigned",
        )
        .group_by(Order.id, Order.created_at)
    ).all()
    assignment_seconds = [
        max(0.0, (normalize_datetime(assigned_at) - normalize_datetime(created_at)).total_seconds())
        for created_at, assigned_at in assignment_rows
        if assigned_at is not None
    ]

    offer_rows = db.execute(
        select(
            DriverOrderOffer.status,
            DriverOrderOffer.offered_at,
            DriverOrderOffer.responded_at,
        )
        .join(Order, Order.id == DriverOrderOffer.order_id)
        .where(*order_filters)
    ).all()
    offer_counts = {"accepted": 0, "rejected": 0, "expired": 0, "cancelled": 0, "pending": 0}
    accepted_response_seconds = []
    for status, offered_at, responded_at in offer_rows:
        offer_counts[status] = offer_counts.get(status, 0) + 1
        if status == "accepted" and responded_at is not None:
            accepted_response_seconds.append(
                max(0.0, (normalize_datetime(responded_at) - normalize_datetime(offered_at)).total_seconds())
            )
    responded_offers = offer_counts["accepted"] + offer_counts["rejected"] + offer_counts["expired"]

    driver_filters = [
        DriverProfile.city_id == city.id,
        DriverProfile.is_active.is_(True),
        DriverProfile.is_online.is_(True),
    ]
    if profile.role == "dispatcher":
        driver_filters.append(
            or_(
                DriverProfile.branch_id == profile.branch_id,
                DriverProfile.branch_id.is_(None),
            )
        )
    online_profiles = db.scalars(
        select(DriverProfile)
        .join(User, User.id == DriverProfile.user_id)
        .where(User.is_active.is_(True), *driver_filters)
    ).all()
    online_driver_ids = {item.user_id for item in online_profiles}

    fresh_gps_ids = set()
    if online_driver_ids:
        fresh_gps_ids = set(db.scalars(
            select(DriverLocation.driver_user_id).where(
                DriverLocation.driver_user_id.in_(online_driver_ids),
                DriverLocation.recorded_at >= now - GPS_MAX_AGE,
                DriverLocation.recorded_at <= now + GPS_FUTURE_TOLERANCE,
            )
        ).all())

    # "Available" must follow the same minimum eligibility gate as dispatch:
    # active vehicle + current legal verification, not just online/GPS flags.
    eligible_driver_ids = set()
    if online_driver_ids:
        vehicle_rows = db.execute(
            select(Vehicle.driver_user_id, Vehicle.id).where(
                Vehicle.driver_user_id.in_(online_driver_ids),
                Vehicle.city_id == city.id,
                Vehicle.is_active.is_(True),
            )
        ).all()
        for driver_user_id, vehicle_id in vehicle_rows:
            eligible, _reasons = legal_eligibility(
                db,
                driver_user_id,
                vehicle_id,
                child_seats_required=False,
                now=now,
            )
            if eligible:
                eligible_driver_ids.add(driver_user_id)

    active_order_filters = [
        Order.city_id == city.id,
        Order.status.in_(ACTIVE_ORDER_STATUSES),
        Order.driver_user_id.is_not(None),
    ]
    if profile.role == "dispatcher":
        active_order_filters.append(Order.branch_id == profile.branch_id)
    busy_driver_ids = set(db.scalars(
        select(Order.driver_user_id).where(*active_order_filters).distinct()
    ).all())
    pending_driver_ids = set(db.scalars(
        select(DriverOrderOffer.driver_user_id).where(
            DriverOrderOffer.status == "pending",
            DriverOrderOffer.expires_at > now,
        ).distinct()
    ).all())

    return {
        "city_code": city.code,
        "period_hours": period_hours,
        "generated_at": now,
        "orders": {
            "total": total_orders,
            "by_status": by_status,
            "cancelled": cancelled_orders,
            "cancellation_rate_percent": round(cancelled_orders * 100 / total_orders, 1) if total_orders else 0.0,
            "assigned": len(assignment_seconds),
            "average_assignment_seconds": round(sum(assignment_seconds) / len(assignment_seconds), 1) if assignment_seconds else None,
        },
        "offers": {
            **offer_counts,
            "total": len(offer_rows),
            "responded": responded_offers,
            "acceptance_rate_percent": round(offer_counts["accepted"] * 100 / responded_offers, 1) if responded_offers else 0.0,
            "average_accepted_response_seconds": round(sum(accepted_response_seconds) / len(accepted_response_seconds), 1) if accepted_response_seconds else None,
        },
        "drivers": {
            "online": len(online_driver_ids),
            "gps_fresh": len(fresh_gps_ids),
            "gps_stale": len(online_driver_ids - fresh_gps_ids),
            "dispatch_eligible": len(eligible_driver_ids),
            "busy": len(online_driver_ids & busy_driver_ids),
            "pending_offer": len(online_driver_ids & pending_driver_ids),
            "available": len((eligible_driver_ids & fresh_gps_ids) - busy_driver_ids - pending_driver_ids),
        },
    }

