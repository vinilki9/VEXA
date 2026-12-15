from app.security import dispatch_scope_profile

from datetime import datetime, timezone, timedelta
from uuid import UUID
from decimal import Decimal, ROUND_HALF_UP
from app.platform_admin_router import router as platform_admin_router
from app.passenger_auth import router as passenger_auth_router
from app.legal_documents import router as legal_documents_router
from app.legal_account_api import router as legal_account_router
from app.driver_api import router as driver_router, get_driver_profile
from app.wallet_service import create_completed_trip_finance
from app.driver_profile_photo_api import router as driver_profile_photo_router
from app.driver_transfer_api import router as driver_transfer_router
from app.phone_utils import normalize_phone
from app.dispatch_order_api import router as dispatch_order_router
from app.dynamic_pricing_api import router as dynamic_pricing_router
from app.passenger_location_api import router as passenger_location_router
from app.dynamic_pricing_service import calculate_order_dynamic_pricing
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from jose import JWTError, jwt
from types import SimpleNamespace
from sqlalchemy import Uuid, bindparam, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.routing import RoutingError
from app.route_pricing import calculate_order_route_price
from app.price_breakdown import PriceBreakdownError, build_price_breakdown

from app.config import settings
from app.database import get_db
from app.dispatch_monitoring import live_driver_offer
from app.driver_order_offer_models import DriverOrderOffer
from app.models import (
    Branch,
    City,
    CityOrderCounter,
    DispatcherProfile,
    Order,
    OrderStatusHistory,
    TripPaymentConfirmation,
    Tariff,
    TariffChangeHistory,
    User,
)
from app.mobile_payment_status import passenger_payment_state
from app.schemas import (
    CityResponse,
    DispatcherLogin,
    DispatcherResponse,
    OrderCreate,
    OrderResponse,
    OrderPricePreviewResponse,
    TokenResponse,
    TariffCreate,
    TariffUpdate,
)
from app.login_guard import check_login_attempt
from app.tariff_permissions import current_pricing_actor, require_price, is_admin, can_price, PricingActor
from app.platform_admin_auth import get_current_platform_admin
from app.tariff_permissions_api import router as tariff_permissions_router
from app.security import (
    create_access_token,
    get_current_dispatcher,
    get_current_passenger,
    verify_password,
)


_production_mode = settings.environment.strip().lower() in {"production", "prod"}
app = FastAPI(
    title="VEXA API",
    version="0.3.12",
    docs_url=None if _production_mode else "/docs",
    redoc_url=None if _production_mode else "/redoc",
    openapi_url=None if _production_mode else "/openapi.json",
)
app.include_router(passenger_auth_router)
app.include_router(legal_documents_router)
app.include_router(legal_account_router)
app.include_router(driver_router)
from app.trip_feedback import TripFeedback, router as trip_feedback_router
app.include_router(trip_feedback_router)
app.include_router(driver_profile_photo_router)
app.include_router(driver_transfer_router)
app.include_router(dispatch_order_router)
app.include_router(passenger_location_router)
app.include_router(dynamic_pricing_router)
app.include_router(platform_admin_router)
app.include_router(tariff_permissions_router)
from app.own_live_api import router as own_live_router
app.include_router(own_live_router)
from app.driver_application_api import router as driver_application_router
app.include_router(driver_application_router)
from app.vehicle_catalog_api import router as vehicle_catalog_router
app.include_router(vehicle_catalog_router)
from app.session_api import router as session_router
app.include_router(session_router)

@app.middleware("http")
async def private_api_headers(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
    return response

ORDER_STATUSES = {
    "new": {"cancelled"},
    "accepted": {"cancelled"},
    "assigned": {"arrived", "cancelled"},
    "arrived": {"in_progress", "cancelled"},
    "in_progress": {"completed", "cancelled"},
    "completed": set(),
    "cancelled": set(),
    "no_driver_found": set(),
}


CITY_PREFIXES = {
    "obolensk": "OB",
}


CARGO_VEHICLES = {
    "Универсал",
    "Каблук / небольшой фургон",
    "Средний грузовой фургон",
    "Газель",
}


# ============================================================
# COMMON HELPERS
# ============================================================

def order_to_response(order: Order, city: City) -> dict:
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
        "waiting_charge_kopecks": order.waiting_charge_kopecks,
        "waiting_final_seconds": order.waiting_final_seconds,
        # Зафиксированный снимок динамического ценообразования.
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
        # Основная расшифровка стоимости.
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

        # Выбранные дополнительные услуги.
        "child_seat": order.child_seat,
        "animal_transport": order.animal_transport,

        # Параметры грузового заказа.
        "cargo_vehicle": order.cargo_vehicle,
        "cargo_description": order.cargo_description,
        "cargo_loaders": order.cargo_loaders,

        # Снимок стоимости дополнительных услуг.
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
    }


def is_cargo_tariff(tariff: Tariff) -> bool:
    """
    Определяет грузовой тариф по его коду,
    названию или классу автомобиля.
    """

    values = (
        tariff.code,
        tariff.name,
        tariff.vehicle_class,
    )

    for value in values:
        normalized = (value or "").strip().lower()

        if "cargo" in normalized or "груз" in normalized:
            return True

    return False


def idempotency_request_matches(
    existing: Order,
    payload: OrderCreate,
    passenger: User,
    city: City,
) -> bool:
    """
    Проверяет, что повторный запрос с тем же ключом
    содержит те же параметры, что и сохранённый заказ.
    """


    cargo_order = (
        existing.cargo_vehicle is not None
        or payload.cargo_vehicle is not None
        or bool((payload.cargo_description or "").strip())
        or payload.cargo_loaders > 0
    )

    expected_customer_name = payload.customer_name.strip()

    expected_cargo_vehicle = (
        payload.cargo_vehicle
        if cargo_order
        else None
    )
    expected_cargo_description = (
        payload.cargo_description
        if cargo_order
        else None
    )
    expected_cargo_loaders = (
        payload.cargo_loaders
        if cargo_order
        else 0
    )

    return all((
        existing.passenger_user_id == passenger.id,
        existing.city_id == city.id,
        existing.tariff_id == payload.tariff_id,
        existing.customer_name == expected_customer_name,
        existing.customer_phone == passenger.phone,
        existing.pickup_address == payload.pickup_address,
        existing.destination_address == payload.destination_address,
        existing.pickup_latitude == payload.pickup_latitude,
        existing.pickup_longitude == payload.pickup_longitude,
        existing.destination_latitude == payload.destination_latitude,
        existing.destination_longitude == payload.destination_longitude,
        existing.payment_method == payload.payment_method,
        existing.child_seat == payload.child_seat,
        existing.animal_transport == payload.animal_transport,
        existing.cargo_vehicle == expected_cargo_vehicle,
        existing.cargo_description == expected_cargo_description,
        existing.cargo_loaders == expected_cargo_loaders,
        existing.comment == payload.comment,
    ))


def get_dispatcher_profile(
    db: Session,
    dispatcher: User,
) -> DispatcherProfile:
    profile = dispatch_scope_profile(db, dispatcher.id)

    if profile is None or not profile.is_active:
        raise HTTPException(
            403,
            "Доступ диспетчера запрещён",
        )

    if profile.role == "dispatcher":
        if profile.branch_id is None:
            raise HTTPException(
                403,
                "Диспетчер не привязан к филиалу",
            )

        branch = db.get(Branch, profile.branch_id)

        if branch is None or not branch.is_active:
            raise HTTPException(
                403,
                "Филиал диспетчера неактивен или не найден",
            )

    elif profile.role != "chief_dispatcher":
        raise HTTPException(
            403,
            "Неизвестная роль диспетчера",
        )

    return profile


def ensure_dispatcher_can_access_order(
    db: Session,
    dispatcher: User,
    order: Order,
) -> DispatcherProfile:
    profile = get_dispatcher_profile(db, dispatcher)

    if profile.role == "chief_dispatcher":
        return profile

    if profile.branch_id != order.branch_id:
        raise HTTPException(
            404,
            "Order not found",
        )

    branch = db.get(Branch, order.branch_id)

    if (
        branch is None
        or not branch.is_active
        or branch.city_id != order.city_id
    ):
        raise HTTPException(
            404,
            "Order not found",
        )

    return profile


# ============================================================
# TARIFF PERMISSIONS AND HISTORY
# ============================================================

def require_chief_dispatcher(
    db: Session,
    dispatcher: User,
) -> DispatcherProfile:
    profile = get_dispatcher_profile(db, dispatcher)

    if profile.role != "chief_dispatcher":
        raise HTTPException(
            403,
            "Изменять тарифы может только главный диспетчер",
        )

    return profile


def ensure_dispatcher_can_access_tariff(
    db: Session,
    dispatcher: User,
    tariff: Tariff,
) -> DispatcherProfile:
    profile = get_dispatcher_profile(db, dispatcher)

    if profile.role == "chief_dispatcher":
        return profile

    branch = db.get(Branch, profile.branch_id)

    if (
        branch is None
        or not branch.is_active
        or branch.city_id != tariff.city_id
    ):
        raise HTTPException(
            404,
            "Tariff not found",
        )

    return profile


def tariff_snapshot(tariff: Tariff) -> dict:
    """
    Полный снимок тарифа для неизменяемой истории.
    """

    return {
        "id": str(tariff.id),
        "city_id": str(tariff.city_id),
        "code": tariff.code,
        "name": tariff.name,
        "vehicle_class": tariff.vehicle_class,
        "base_price_kopecks": tariff.base_price_kopecks,
        "price_per_km_kopecks": (
            tariff.price_per_km_kopecks
        ),
        "price_per_minute_kopecks": (
            tariff.price_per_minute_kopecks
        ),
        # JSON audit history must serialize Decimal deterministically.
        "included_km": str(tariff.included_km),
        "included_minutes": str(tariff.included_minutes),
        "free_wait_minutes": str(tariff.free_wait_minutes),
        "waiting_price_per_minute_kopecks": tariff.waiting_price_per_minute_kopecks,
        "stop_price_kopecks": tariff.stop_price_kopecks,
        "minimum_fare_kopecks": (
            tariff.minimum_fare_kopecks
        ),
        "maximum_fare_kopecks": (
            tariff.maximum_fare_kopecks
        ),
        "child_seat_surcharge_kopecks": (
            tariff.child_seat_surcharge_kopecks
        ),
        "animal_transport_surcharge_kopecks": (
            tariff.animal_transport_surcharge_kopecks
        ),
        "cargo_vehicle_surcharges": (
            tariff.cargo_vehicle_surcharges or {}
        ),
        "cargo_loader_price_per_person_kopecks": (
            tariff.cargo_loader_price_per_person_kopecks
        ),
        "is_active": tariff.is_active,
    }


# ============================================================
# ORDER NUMBER GENERATION
# ============================================================

def next_order_number(db: Session, city: City) -> str:
    dialect = db.bind.dialect.name

    values = {
        "city_id": city.id,
        "last_number": 1,
    }

    if dialect == "postgresql":
        statement = pg_insert(
            CityOrderCounter
        ).values(**values)

    elif dialect == "sqlite":
        statement = sqlite_insert(
            CityOrderCounter
        ).values(**values)

    else:
        raise RuntimeError(
            "Unsupported database dialect for order counter"
        )

    statement = statement.on_conflict_do_update(
        index_elements=[CityOrderCounter.city_id],
        set_={
            "last_number": (
                CityOrderCounter.last_number + 1
            ),
            "updated_at": func.now(),
        },
    ).returning(
        CityOrderCounter.last_number
    )

    number = db.scalar(statement)

    prefix = CITY_PREFIXES.get(
        city.code,
        city.code[:2].upper(),
    )

    return f"VEXA-{prefix}-{number:06d}"


# ============================================================
# HEALTH
# ============================================================

@app.get("/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Database unavailable",
        )

    return {
        "status": "ok",
        "service": "vexa-api",
        "database": "connected",
        "utc": datetime.now(timezone.utc).isoformat(),
    }


# ============================================================
# CITIES
# ============================================================

@app.get("/api/v1/cities")
def list_cities(
    db: Session = Depends(get_db),
):
    cities = db.scalars(
        select(City)
        .where(City.is_active.is_(True))
        .order_by(City.name)
    ).all()

    return {
        "cities": [
            CityResponse.model_validate(
                city
            ).model_dump(mode="json")
            for city in cities
        ]
    }


# ============================================================
# PUBLIC TARIFFS
# ============================================================

@app.get("/api/v1/tariffs/{city_code}")
def get_tariffs(
    city_code: str,
    db: Session = Depends(get_db),
):
    city = db.scalar(
        select(City).where(
            City.code == city_code,
            City.is_active.is_(True),
        )
    )

    if city is None:
        raise HTTPException(
            404,
            "City is not enabled",
        )

    tariffs = db.scalars(
        select(Tariff)
        .where(
            Tariff.city_id == city.id,
            Tariff.is_active.is_(True),
        )
        .order_by(Tariff.name)
    ).all()

    return {
        "city_id": city.id,
        "city_code": city.code,
        "currency": "RUB",
        "configured": bool(tariffs),
        "tariffs": [
            {
                "id": tariff.id,
                "code": tariff.code,
                "name": tariff.name,
                "vehicle_class": tariff.vehicle_class,
                "base_price_kopecks": (
                    tariff.base_price_kopecks
                ),
                "price_per_km_kopecks": (
                    tariff.price_per_km_kopecks
                ),
                "price_per_minute_kopecks": (
                    tariff.price_per_minute_kopecks
                ),
                "included_km": tariff.included_km,
                "included_minutes": tariff.included_minutes,
                "free_wait_minutes": tariff.free_wait_minutes,
                "waiting_price_per_minute_kopecks": tariff.waiting_price_per_minute_kopecks,
                "stop_price_kopecks": tariff.stop_price_kopecks,
                "minimum_fare_kopecks": (
                    tariff.minimum_fare_kopecks
                ),
                "maximum_fare_kopecks": (
                    tariff.maximum_fare_kopecks
                ),
                "child_seat_surcharge_kopecks": (
                    tariff.child_seat_surcharge_kopecks
                ),
                "animal_transport_surcharge_kopecks": (
                    tariff.animal_transport_surcharge_kopecks
                ),
                "cargo_vehicle_surcharges": (
                    tariff.cargo_vehicle_surcharges or {}
                ),
                "cargo_loader_price_per_person_kopecks": (
                    tariff.cargo_loader_price_per_person_kopecks
                ),
            }
            for tariff in tariffs
        ],
    }


# ============================================================
# DISPATCHER TARIFF MANAGEMENT
# ============================================================

@app.get("/api/v1/dispatch/tariffs")
def list_dispatch_tariffs(
    city_code: str | None = None,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = get_dispatcher_profile(
        db,
        dispatcher,
    )

    query = (
        select(Tariff)
        .join(
            City,
            City.id == Tariff.city_id,
        )
        .where(
            City.is_active.is_(True)
        )
    )

    if profile.role == "dispatcher":
        branch = db.get(
            Branch,
            profile.branch_id,
        )

        if branch is None or not branch.is_active:
            raise HTTPException(
                403,
                "Филиал недоступен",
            )

        if city_code:
            city = db.get(
                City,
                branch.city_id,
            )

            if city is None or city.code != city_code:
                raise HTTPException(
                    404,
                    "City not found",
                )

        query = query.where(
            Tariff.city_id == branch.city_id
        )

    elif city_code:
        city = db.scalar(
            select(City).where(
                City.code == city_code,
                City.is_active.is_(True),
            )
        )

        if city is None:
            raise HTTPException(
                404,
                "City not found",
            )

        query = query.where(
            Tariff.city_id == city.id
        )

    tariffs = db.scalars(
        query.order_by(
            Tariff.city_id,
            Tariff.name,
        )
    ).all()

    return {
        "tariffs": [
            tariff_snapshot(tariff)
            for tariff in tariffs
        ]
    }


def validate_active_tariff(tariff):
    if tariff.is_active and (tariff.vehicle_approval_required or tariff.code in ('economy','comfort','comfort_plus','child','business','premier','elite','ultima_xl','minivan')) and (max(tariff.base_price_kopecks,tariff.minimum_fare_kopecks or 0)<=0 or tariff.maximum_fare_kopecks==0):
        raise HTTPException(422,'Для активации укажите положительную стоимость подачи или минимальную стоимость')

@app.get('/api/v1/pricing/tariffs')
def pricing_tariffs(city_id: UUID, actor: PricingActor=Depends(current_pricing_actor),db: Session=Depends(get_db)):
    from app.tariff_permissions import eligible
    if not is_admin(actor) and not eligible(db,actor.id,city_id): raise HTTPException(403,'Нет доступа к городу')
    city=db.get(City,city_id)
    if city is None: raise HTTPException(404,'Город не найден')
    rows=db.scalars(select(Tariff).where(Tariff.city_id==city_id).order_by(Tariff.name)).all()
    return {'can_edit':city.is_active and can_price(db,actor,city_id),'admin':is_admin(actor),'tariffs':[tariff_snapshot(t) for t in rows]}

@app.get('/api/v1/pricing/cities')
def pricing_cities(actor: PricingActor=Depends(current_pricing_actor),db: Session=Depends(get_db)):
    from app.tariff_permissions import eligible
    rows=db.scalars(select(City).where(City.is_active.is_(True)).order_by(City.name)).all()
    return {'items':[{'id':str(c.id),'name':c.name} for c in rows if is_admin(actor) or eligible(db,actor.id,c.id)]}

@app.post(
    "/api/v1/dispatch/tariffs",
    status_code=201,
)
def create_tariff(
    payload: TariffCreate,
    dispatcher: PricingActor = Depends(current_pricing_actor),
    db: Session = Depends(get_db),
):

    city = db.scalar(
        select(City).where(
            City.code == payload.city_code,
            City.is_active.is_(True),
        )
    )

    if city is None:
        raise HTTPException(
            404,
            "City not found",
        )

    if not is_admin(dispatcher):
        raise HTTPException(403,"Создавать тарифы может только администратор")
    require_price(db,dispatcher,city.id)

    if (
        payload.minimum_fare_kopecks is not None
        and payload.maximum_fare_kopecks is not None
        and payload.maximum_fare_kopecks
        < payload.minimum_fare_kopecks
    ):
        raise HTTPException(
            422,
            "Максимальная стоимость меньше минимальной",
        )

    data = payload.model_dump(
        exclude={"city_code"}
    )

    tariff = Tariff(
        city_id=city.id,
        **data,
    )
    validate_active_tariff(tariff)

    db.add(tariff)

    try:
        db.flush()

        db.add(
            TariffChangeHistory(
                tariff_id=tariff.id,
                city_id=city.id,
                changed_by_user_id=dispatcher.id,
                action="created",
                old_values=None,
                new_values=tariff_snapshot(tariff),
            )
        )

        db.commit()
        db.refresh(tariff)

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            409,
            "Тариф с таким кодом уже существует в городе",
        )

    return tariff_snapshot(tariff)


@app.patch(
    "/api/v1/dispatch/tariffs/{tariff_id}"
)
def update_tariff(
    tariff_id: UUID,
    payload: TariffUpdate,
    dispatcher: PricingActor = Depends(current_pricing_actor),
    db: Session = Depends(get_db),
):

    tariff = db.get(
        Tariff,
        tariff_id,
    )

    if tariff is None:
        raise HTTPException(
            404,
            "Tariff not found",
        )

    require_price(db,dispatcher,tariff.city_id)
    tariff=db.scalar(select(Tariff).where(Tariff.id==tariff_id).with_for_update().execution_options(populate_existing=True))
    if tariff is None: raise HTTPException(404,"Тариф не найден")
    old_values = tariff_snapshot(tariff)

    changes = payload.model_dump(
        exclude_unset=True
    )

    if not is_admin(dispatcher) and set(changes) & {"code","name","vehicle_class","is_active"}:
        raise HTTPException(403,"Изменение названия, класса и активности доступно только администратору")
    if not changes:
        raise HTTPException(
            400,
            "Нет данных для изменения",
        )

    required_fields = {
        "code",
        "name",
        "vehicle_class",
        "base_price_kopecks",
        "price_per_km_kopecks",
        "price_per_minute_kopecks",
        "included_km",
        "included_minutes",
        "free_wait_minutes",
        "waiting_price_per_minute_kopecks",
        "stop_price_kopecks",
        "child_seat_surcharge_kopecks",
        "animal_transport_surcharge_kopecks",
        "cargo_loader_price_per_person_kopecks",
        "cargo_vehicle_surcharges",
        "is_active",
    }

    for field in required_fields:
        if field in changes and changes[field] is None:
            raise HTTPException(
                422,
                f"Поле {field} не может быть пустым",
            )

    for field, value in changes.items():
        setattr(
            tariff,
            field,
            value,
        )

    if (
        tariff.minimum_fare_kopecks is not None
        and tariff.maximum_fare_kopecks is not None
        and tariff.maximum_fare_kopecks
        < tariff.minimum_fare_kopecks
    ):
        db.rollback()

        raise HTTPException(
            422,
            "Максимальная стоимость меньше минимальной",
        )

    validate_active_tariff(tariff)
    new_values = tariff_snapshot(tariff)

    db.add(
        TariffChangeHistory(
            tariff_id=tariff.id,
            city_id=tariff.city_id,
            changed_by_user_id=dispatcher.id,
            action="updated",
            old_values=old_values,
            new_values=new_values,
        )
    )

    try:
        db.commit()
        db.refresh(tariff)

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            409,
            "Не удалось сохранить изменения тарифа",
        )

    return tariff_snapshot(tariff)


@app.get(
    "/api/v1/dispatch/tariffs/{tariff_id}/history"
)
def get_tariff_history(
    tariff_id: UUID,
    limit: int = Query(
        default=50,
        ge=1,
        le=100,
    ),
    offset: int = Query(
        default=0,
        ge=0,
    ),
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    tariff = db.get(
        Tariff,
        tariff_id,
    )

    if tariff is None:
        raise HTTPException(
            404,
            "Tariff not found",
        )

    ensure_dispatcher_can_access_tariff(
        db,
        dispatcher,
        tariff,
    )

    rows = db.execute(
        select(
            TariffChangeHistory,
            User.username,
        )
        .join(
            User,
            User.id == TariffChangeHistory.changed_by_user_id,
        )
        .where(
            TariffChangeHistory.tariff_id == tariff.id,
            TariffChangeHistory.city_id == tariff.city_id,
        )
        .order_by(
            TariffChangeHistory.changed_at.desc(),
            TariffChangeHistory.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    ).all()

    return {
        "tariff_id": str(tariff.id),
        "history": [
            {
                "id": str(history.id),
                "action": history.action,
                "changed_by_user_id": str(
                    history.changed_by_user_id
                ),
                "changed_by_username": username,
                "old_values": history.old_values,
                "new_values": history.new_values,
                "changed_at": history.changed_at,
            }
            for history, username in rows
        ],
    }


PRICE_QUOTE_TTL_MINUTES = 2


def build_price_quote_fingerprint(
    payload: OrderCreate,
) -> dict:
    """
    Параметры заказа, от которых зависит рассчитанная стоимость.
    """

    return {
        "city_code": payload.city_code,
        "tariff_id": str(payload.tariff_id),
        "pickup_address": payload.pickup_address.strip(),
        "destination_address": payload.destination_address.strip(),
        "pickup_latitude": payload.pickup_latitude,
        "pickup_longitude": payload.pickup_longitude,
        "destination_latitude": payload.destination_latitude,
        "destination_longitude": payload.destination_longitude,
        "child_seat": bool(payload.child_seat),
        "animal_transport": bool(payload.animal_transport),
        "cargo_vehicle": payload.cargo_vehicle,
        "cargo_description": (
            (payload.cargo_description or "").strip() or None
        ),
        "cargo_loaders": payload.cargo_loaders,
    }


def create_price_quote_token(
    passenger: User,
    city: City,
    branch: Branch,
    payload: OrderCreate,
    quote: dict,
) -> tuple[str, datetime]:
    expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=PRICE_QUOTE_TTL_MINUTES
    )

    claims = {
        "sub": str(passenger.id),
        "token_type": "price_quote",
        "city_id": str(city.id),
        "branch_id": str(branch.id),
        "request": build_price_quote_fingerprint(
            payload,
        ),
        "quote": jsonable_encoder(quote),
        "exp": expires_at,
    }

    token = jwt.encode(
        claims,
        settings.secret_key,
        algorithm="HS256",
    )

    return token, expires_at

# ============================================================
# CREATE ORDER
# ============================================================

@app.post(
    "/api/v1/orders/price-preview",
    response_model=OrderPricePreviewResponse,
)
def preview_order_price(
    payload: OrderCreate,
    passenger: User = Depends(get_current_passenger),
    db: Session = Depends(get_db),
):
    if not passenger.phone:
        raise HTTPException(
            403,
            "У аккаунта пассажира не подтверждён номер телефона",
        )

    request_phone = normalize_phone(
        payload.customer_phone
    )

    if request_phone != passenger.phone:
        raise HTTPException(
            403,
            "Номер заказа не совпадает с подтверждённым номером аккаунта",
        )

    city = db.scalar(
        select(City).where(
            City.code == payload.city_code,
            City.is_active.is_(True),
        )
    )

    if city is None:
        raise HTTPException(
            400,
            "City is not enabled",
        )

    if payload.tariff_id is None:
        raise HTTPException(
            400,
            "Необходимо выбрать тариф",
        )

    tariff = db.scalar(
        select(Tariff).where(
            Tariff.id == payload.tariff_id,
            Tariff.city_id == city.id,
            Tariff.is_active.is_(True),
        )
    )

    if tariff is None:
        raise HTTPException(
            400,
            "Выбранный тариф не найден или неактивен",
        )

    branches = db.scalars(
        select(Branch).where(
            Branch.city_id == city.id,
            Branch.is_active.is_(True),
        )
    ).all()

    if not branches:
        raise HTTPException(
            503,
            "Для города не настроен активный филиал",
        )

    if len(branches) > 1:
        raise HTTPException(
            409,
            "Для города требуется настройка выбора филиала",
        )

    branch = branches[0]

    cargo_order = is_cargo_tariff(tariff)

    if cargo_order:
        if payload.child_seat or payload.animal_transport:
            raise HTTPException(
                422,
                "Детское кресло и перевозка животного "
                "не применяются к грузовому тарифу",
            )

        if payload.cargo_vehicle is None:
            raise HTTPException(
                422,
                "Для грузового заказа необходимо выбрать автомобиль",
            )

        if payload.cargo_vehicle not in CARGO_VEHICLES:
            raise HTTPException(
                422,
                "Недопустимый тип грузового автомобиля",
            )

    else:
        if (
            payload.cargo_vehicle is not None
            or (payload.cargo_description or "").strip()
            or payload.cargo_loaders > 0
        ):
            raise HTTPException(
                422,
                "Параметры грузового заказа доступны "
                "только для грузового тарифа",
            )

    coordinates = (
        payload.pickup_latitude,
        payload.pickup_longitude,
        payload.destination_latitude,
        payload.destination_longitude,
    )

    if any(value is None for value in coordinates):
        raise HTTPException(
            400,
            "Для расчёта стоимости необходимы координаты "
            "подачи и назначения",
        )

    try:
        route_pricing = calculate_order_route_price(
            pickup_latitude=payload.pickup_latitude,
            pickup_longitude=payload.pickup_longitude,
            destination_latitude=payload.destination_latitude,
            destination_longitude=payload.destination_longitude,
            base_price_kopecks=tariff.base_price_kopecks,
            price_per_km_kopecks=tariff.price_per_km_kopecks,
            price_per_minute_kopecks=tariff.price_per_minute_kopecks,
            minimum_fare_kopecks=tariff.minimum_fare_kopecks,
            maximum_fare_kopecks=tariff.maximum_fare_kopecks,
            included_km=tariff.included_km,
            included_minutes=tariff.included_minutes,
        )

        dynamic_pricing = calculate_order_dynamic_pricing(
            db,
            city=city,
            branch=branch,
            pickup_latitude=payload.pickup_latitude,
            pickup_longitude=payload.pickup_longitude,
        )

    except RoutingError as exc:
        raise HTTPException(
            status_code=503,
            detail="Не удалось рассчитать маршрут. Попробуйте позже.",
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    fare = route_pricing.fare

    dynamic_multiplier = Decimal(
        str(dynamic_pricing["total_multiplier"])
    )

    trip_subtotal_kopecks = (
        fare.base_price_kopecks
        + fare.distance_price_kopecks
        + fare.time_price_kopecks
        + fare.fare_limit_adjustment_kopecks
    )

    dynamic_adjustment = int(
        (
            Decimal(trip_subtotal_kopecks)
            * (dynamic_multiplier - Decimal("1"))
        ).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP,
        )
    )

    child_seat_surcharge = (
        tariff.child_seat_surcharge_kopecks
        if payload.child_seat
        else 0
    )

    animal_transport_surcharge = (
        tariff.animal_transport_surcharge_kopecks
        if payload.animal_transport
        else 0
    )

    cargo_vehicle_surcharge = 0

    if cargo_order:
        cargo_prices = tariff.cargo_vehicle_surcharges or {}

        cargo_vehicle_surcharge = cargo_prices.get(
            payload.cargo_vehicle,
            0,
        )

    cargo_loaders_surcharge = (
        payload.cargo_loaders
        * tariff.cargo_loader_price_per_person_kopecks
    )

    total_kopecks = (
        fare.total_price_kopecks
        + dynamic_adjustment
        + child_seat_surcharge
        + animal_transport_surcharge
        + cargo_vehicle_surcharge
        + cargo_loaders_surcharge
    )

    total_rubles = (
        total_kopecks + 50
    ) // 100

    result = {
        "city_code": city.code,
        "tariff_id": tariff.id,
        "wait_free_minutes_snapshot": str(tariff.free_wait_minutes),
        "wait_rate_snapshot": tariff.waiting_price_per_minute_kopecks,
        "route_distance_meters": int(
            route_pricing.route.distance_meters.to_integral_value()
        ),
        "route_duration_seconds": int(
            route_pricing.route.duration_seconds.to_integral_value()
        ),
        "routing_provider": route_pricing.provider_name,

        "fare_base_price_kopecks": fare.base_price_kopecks,
        "fare_distance_price_kopecks": fare.distance_price_kopecks,
        "fare_time_price_kopecks": fare.time_price_kopecks,
        "fare_allowances": {
            "included_km": str(fare.included_km),
            "included_minutes": str(fare.included_minutes),
            "charged_distance_km": str(fare.charged_distance_km),
            "charged_duration_minutes": str(fare.charged_duration_minutes),
        },
        "fare_limit_adjustment_kopecks": (
            fare.fare_limit_adjustment_kopecks
        ),

        "dynamic_pricing_settings_id": (
            dynamic_pricing["settings_id"]
        ),
        "dynamic_pricing_multiplier": dynamic_multiplier,
        "dynamic_driver_distance_km": (
            dynamic_pricing["driver_distance_km"]
        ),
        "fare_dynamic_adjustment_kopecks": dynamic_adjustment,
        "dynamic_pricing_breakdown": (
            dynamic_pricing["breakdown"]
        ),

        "child_seat_surcharge_kopecks": child_seat_surcharge,
        "animal_transport_surcharge_kopecks": (
            animal_transport_surcharge
        ),
        "cargo_vehicle_surcharge_kopecks": (
            cargo_vehicle_surcharge
        ),
        "cargo_loaders_surcharge_kopecks": (
            cargo_loaders_surcharge
        ),

        "price_kopecks": total_kopecks,
        "price_rub": total_rubles,
    }

    price_quote_token, price_quote_expires_at = (
        create_price_quote_token(
            passenger=passenger,
            city=city,
            branch=branch,
            payload=payload,
            quote=result,
        )
    )

    result["price_quote_token"] = price_quote_token
    result["price_quote_expires_at"] = price_quote_expires_at

    # Пассажир получает те же суммы, что подписаны сервером.
    result["price_breakdown"] = build_price_breakdown(result)

    return result


@app.post(
    "/api/v1/orders",
    response_model=OrderResponse,
    status_code=201,
)
def create_order(
    payload: OrderCreate,
    idempotency_key: str = Header(
        ...,
        alias="Idempotency-Key",
        min_length=1,
        max_length=128,
    ),
    passenger: User = Depends(get_current_passenger),
    db: Session = Depends(get_db),
):
    if not passenger.phone:
        raise HTTPException(
            403,
            "У аккаунта пассажира не подтверждён номер телефона",
        )

    request_phone = normalize_phone(
        payload.customer_phone
    )

    if request_phone != passenger.phone:
        raise HTTPException(
            403,
            "Номер заказа не совпадает с подтверждённым номером аккаунта",
        )

    city = db.scalar(
        select(City).where(
            City.code == payload.city_code,
            City.is_active.is_(True),
        )
    )

    if city is None:
        raise HTTPException(
            400,

            "City is not enabled",
        )

    # Защита от повторного создания одного заказа.
    existing = db.scalar(
        select(Order).where(
            Order.city_id == city.id,
            Order.idempotency_key == idempotency_key,
        )
    )

    if existing is not None:
        if existing.passenger_user_id != passenger.id:
            raise HTTPException(
                404,
                "Заказ не найден",
            )

        if not idempotency_request_matches(
            existing,
            payload,
            passenger,
            city,
        ):
            raise HTTPException(
                409,
                "Ключ идемпотентности уже использован "
                "для другого заказа. Создайте новый расчёт стоимости.",
            )

        return order_to_response(
            existing,
            city,
        )

    if payload.tariff_id is None:
        raise HTTPException(
            400,
            "Необходимо выбрать тариф",
        )

    selected_tariff = db.scalar(
        select(Tariff).where(
            Tariff.id == payload.tariff_id,
            Tariff.city_id == city.id,
            Tariff.is_active.is_(True),
        )
    )

    if selected_tariff is None:
        raise HTTPException(
            400,
            "Выбранный тариф не найден или неактивен",
        )

    # Для города должен быть настроен активный филиал.
    branches = db.scalars(
        select(Branch).where(
            Branch.city_id == city.id,
            Branch.is_active.is_(True),
        )
    ).all()

    if not branches:
        raise HTTPException(
            503,
            "Для города не настроен активный филиал",
        )

    if len(branches) > 1:
        raise HTTPException(
            409,
            "Для города требуется настройка выбора филиала",
        )

    selected_branch = branches[0]

    cargo_order = is_cargo_tariff(
        selected_tariff
    )

    # Проверка совместимости параметров заказа с тарифом.
    if cargo_order:
        if payload.child_seat or payload.animal_transport:
            raise HTTPException(
                422,
                "Детское кресло и перевозка животного "
                "не применяются к грузовому тарифу",
            )

        if payload.cargo_vehicle is None:
            raise HTTPException(
                422,
                "Для грузового заказа необходимо выбрать автомобиль",
            )

        if payload.cargo_vehicle not in CARGO_VEHICLES:
            raise HTTPException(
                422,
                "Недопустимый тип грузового автомобиля",
            )

    else:
        if (
            payload.cargo_vehicle is not None
            or (payload.cargo_description or "").strip()
            or payload.cargo_loaders > 0
        ):
            raise HTTPException(
                422,
                "Параметры грузового заказа доступны "
                "только для грузового тарифа",
            )

    coordinates = (
        payload.pickup_latitude,
        payload.pickup_longitude,
        payload.destination_latitude,
        payload.destination_longitude,
    )

    if any(value is None for value in coordinates):
        raise HTTPException(
            400,
            (
                "Для расчёта стоимости необходимы координаты "
                "подачи и назначения"
            ),
        )

    # Проверяем подписанное сервером ценовое предложение.
    if not payload.price_quote_token:
        raise HTTPException(
            422,
            "Необходимо заново рассчитать стоимость заказа",
        )

    try:
        quote_claims = jwt.decode(
            payload.price_quote_token,
            settings.secret_key,
            algorithms=["HS256"],
        )
    except JWTError as exc:
        raise HTTPException(
            409,
            "Ценовое предложение недействительно или истекло. "
            "Рассчитайте стоимость повторно.",
        ) from exc

    if (
        quote_claims.get("token_type") != "price_quote"
        or quote_claims.get("sub") != str(passenger.id)
    ):
        raise HTTPException(
            409,
            "Ценовое предложение не принадлежит этому пассажиру",
        )

    expected_fingerprint = build_price_quote_fingerprint(
        payload,
    )

    if quote_claims.get("request") != expected_fingerprint:
        raise HTTPException(
            409,
            "Параметры заказа изменились. Рассчитайте стоимость повторно.",
        )

    if (
        quote_claims.get("city_id") != str(city.id)
        or quote_claims.get("branch_id") != str(selected_branch.id)
    ):
        raise HTTPException(
            409,
            "Город или филиал ценового предложения изменился",
        )

    quote = quote_claims.get("quote")

    if not isinstance(quote, dict):
        raise HTTPException(
            409,
            "Некорректное ценовое предложение",
        )

    if (
        quote.get("city_code") != city.code
        or quote.get("tariff_id") != str(selected_tariff.id)
    ):
        raise HTTPException(
            409,
            "Тариф ценового предложения не совпадает с заказом",
        )

    try:
        # Восстанавливаем расчёт исключительно из подписанного снимка.
        # Повторного обращения к маршрутизатору и динамическим тарифам нет.
        fare = SimpleNamespace(
            base_price_kopecks=quote["fare_base_price_kopecks"],
            distance_price_kopecks=quote["fare_distance_price_kopecks"],
            time_price_kopecks=quote["fare_time_price_kopecks"],
            fare_limit_adjustment_kopecks=(
                quote["fare_limit_adjustment_kopecks"]
            ),
            total_price_kopecks=(
                quote["fare_base_price_kopecks"]
                + quote["fare_distance_price_kopecks"]
                + quote["fare_time_price_kopecks"]
                + quote["fare_limit_adjustment_kopecks"]
            ),
        )

        route_pricing = SimpleNamespace(
            route=SimpleNamespace(
                distance_meters=Decimal(
                    str(quote["route_distance_meters"])
                ),
                duration_seconds=Decimal(
                    str(quote["route_duration_seconds"])
                ),
            ),
            provider_name=quote["routing_provider"],
        )

        dynamic_pricing = {
            "settings_id": quote["dynamic_pricing_settings_id"],
            "driver_distance_km": (
                quote["dynamic_driver_distance_km"]
            ),
            "breakdown": quote["dynamic_pricing_breakdown"],
        }

        dynamic_multiplier = Decimal(
            str(quote["dynamic_pricing_multiplier"])
        )

        fare_dynamic_adjustment_kopecks = (
            quote["fare_dynamic_adjustment_kopecks"]
        )

        child_seat_surcharge = (
            quote["child_seat_surcharge_kopecks"]
        )
        animal_transport_surcharge = (
            quote["animal_transport_surcharge_kopecks"]
        )
        cargo_vehicle_surcharge = (
            quote["cargo_vehicle_surcharge_kopecks"]
        )
        cargo_loaders_surcharge = (
            quote["cargo_loaders_surcharge_kopecks"]
        )

        total_kopecks = quote["price_kopecks"]
        total_rubles = quote["price_rub"]

    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        raise HTTPException(
            409,
            "Не удалось проверить снимок ценового предложения",
        ) from exc

    try:
        # Запрещаем создание заказа из противоречивой расшифровки цены.
        # Источник суммы — исключительно подписанный серверный снимок.
        build_price_breakdown(quote)
    except PriceBreakdownError as exc:
        raise HTTPException(
            409,
            "Некорректная детализация ценового предложения",
        ) from exc

    if (
        not isinstance(total_kopecks, int)
        or total_kopecks < 0
        or not isinstance(total_rubles, int)
        or total_rubles < 0
    ):
        raise HTTPException(
            409,
            "Некорректная стоимость в ценовом предложении",
        )

    route_distance_meters = int(
        route_pricing.route.distance_meters
    )
    route_duration_seconds = int(
        route_pricing.route.duration_seconds
    )

    order = Order(
        public_number=next_order_number(
            db,
            city,
        ),
        city_id=city.id,
        tariff_id=selected_tariff.id,
        branch_id=selected_branch.id,
        passenger_user_id=passenger.id,

        customer_name=payload.customer_name.strip(),
        customer_phone=passenger.phone,

        pickup_address=payload.pickup_address,
        destination_address=payload.destination_address,

        pickup_latitude=payload.pickup_latitude,
        pickup_longitude=payload.pickup_longitude,
        destination_latitude=payload.destination_latitude,
        destination_longitude=payload.destination_longitude,

        route_distance_meters=route_distance_meters,
        route_duration_seconds=route_duration_seconds,
        routing_provider=route_pricing.provider_name,

        status="new",
        payment_method=payload.payment_method,

        price_rub=total_rubles,
        price_kopecks=total_kopecks,
        wait_free_minutes_snapshot=Decimal(quote["wait_free_minutes_snapshot"]) if "wait_free_minutes_snapshot" in quote else None,
        wait_rate_snapshot=quote.get("wait_rate_snapshot"),

        # Снимок динамического ценообразования на момент заказа.
        dynamic_pricing_settings_id=(
            UUID(str(dynamic_pricing["settings_id"]))
            if dynamic_pricing["settings_id"]
            else None
        ),
        dynamic_pricing_multiplier=dynamic_multiplier,
        dynamic_driver_distance_km=(
            dynamic_pricing["driver_distance_km"]
        ),
        fare_dynamic_adjustment_kopecks=(
            fare_dynamic_adjustment_kopecks
        ),
        dynamic_pricing_breakdown=(
            dynamic_pricing["breakdown"]
        ),

        # Основная расшифровка маршрута.
        fare_base_price_kopecks=(
            fare.base_price_kopecks
        ),
        fare_distance_price_kopecks=(
            fare.distance_price_kopecks
        ),
        fare_time_price_kopecks=(
            fare.time_price_kopecks
        ),
        fare_limit_adjustment_kopecks=(
            fare.fare_limit_adjustment_kopecks
        ),

        # Выбранные дополнительные услуги.
        child_seat=payload.child_seat,
        animal_transport=payload.animal_transport,

        # Параметры грузового заказа.
        cargo_vehicle=(
            payload.cargo_vehicle
            if cargo_order
            else None
        ),
        cargo_description=(
            payload.cargo_description
            if cargo_order
            else None
        ),
        cargo_loaders=(
            payload.cargo_loaders
            if cargo_order
            else 0
        ),

        # Фиксируем суммы дополнительных услуг.
        # Изменение тарифа в будущем не повлияет на этот заказ.
        child_seat_surcharge_kopecks=(
            child_seat_surcharge
        ),
        animal_transport_surcharge_kopecks=(
            animal_transport_surcharge
        ),
        cargo_vehicle_surcharge_kopecks=(
            cargo_vehicle_surcharge
        ),
        cargo_loaders_surcharge_kopecks=(
            cargo_loaders_surcharge
        ),

        comment=payload.comment,
        idempotency_key=idempotency_key,
    )

    db.add(order)

    try:
        db.commit()
        db.refresh(order)

    except IntegrityError:
        db.rollback()

        # Повторная проверка нужна на случай одновременных запросов
        # с одним и тем же ключом идемпотентности.
        existing = db.scalar(
            select(Order).where(
                Order.city_id == city.id,
                Order.idempotency_key == idempotency_key,
            )
        )

        if existing is not None:
            if existing.passenger_user_id != passenger.id:
                raise HTTPException(
                    404,
                    "Заказ не найден",
                )

            if not idempotency_request_matches(
                existing,
                payload,
                passenger,
                city,
            ):
                raise HTTPException(
                    409,
                    "Ключ идемпотентности уже использован "
                    "для другого заказа. Создайте новый расчёт стоимости.",
                )

            return order_to_response(
                existing,
                city,
            )

        raise HTTPException(
            409,
            "Не удалось создать заказ",
        )

    return order_to_response(
        order,
        city,
    )


# ============================================================
# DISPATCHER AUTHENTICATION
# ============================================================

@app.post(
    "/api/v1/dispatch/auth/login",
    response_model=TokenResponse,
)
def dispatcher_login(
    payload: DispatcherLogin,
    db: Session = Depends(get_db),
):
    check_login_attempt("dispatcher", payload.username)
    user = db.scalar(
        select(User).where(
            User.username == payload.username
        )
    )

    if (
        user is None
        or not user.is_active
        or not user.password_hash
        or not verify_password(
            payload.password,
            user.password_hash,
        )
    ):
        raise HTTPException(
            401,
            "Неверный логин или пароль",
        )

    profile = db.get(
        DispatcherProfile,
        user.id,
    )

    if profile is None or not profile.is_active:
        raise HTTPException(
            401,
            "Неверный логин или пароль",
        )

    return TokenResponse(
        access_token=create_access_token(
            user.id, db
        )
    )


@app.get(
    "/api/v1/dispatch/auth/me",
    response_model=DispatcherResponse,
)
def dispatcher_me(
    user: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = get_dispatcher_profile(
        db,
        user,
    )

    return {
        "id": user.id,
        "username": user.username,
        "is_active": (
            user.is_active and profile.is_active
        ),
        "role": profile.role,
        "branch_id": profile.branch_id,
        "created_at": user.created_at,
    }


# ============================================================
# PASSENGER ORDER HISTORY
# ============================================================

@app.get(
    "/api/v1/passenger/orders",
    response_model=list[OrderResponse],
)
def list_passenger_orders(
    limit: int = Query(
        default=50,
        ge=1,
        le=100,
    ),
    offset: int = Query(
        default=0,
        ge=0,
    ),
    support_only: bool = False,
    active_only: bool = False,
    passenger: User = Depends(get_current_passenger),
    db: Session = Depends(get_db),
):
    query = (select(Order, City, TripFeedback.message, TripFeedback.reply, TripFeedback.reply_seen, TripPaymentConfirmation).select_from(Order)
             .join(City, City.id == Order.city_id)
             .outerjoin(TripFeedback, TripFeedback.order_id == Order.id)
             .outerjoin(TripPaymentConfirmation, TripPaymentConfirmation.order_id == Order.id)
             .where(Order.passenger_user_id == passenger.id))
    if active_only:
        query = query.where(Order.status.in_(("new", "accepted", "assigned", "arrived", "in_progress")))
    if support_only:
        query = query.where(TripFeedback.message.is_not(None))
    rows = db.execute(query.order_by(Order.created_at.desc(), Order.id.desc())
                      .limit(limit).offset(offset))
    result = []
    for order, city, message, reply, seen, receipt in rows:
        item = order_to_response(order, city)
        item["payment_status"] = passenger_payment_state(order, receipt)
        item["support_state"] = ("answered" if seen else "new_reply") if reply else "waiting" if message else None
        result.append(item)

    return result


@app.get("/api/v1/passenger/order-requests/{request_key}", response_model=OrderResponse)
def passenger_order_by_request(request_key: str, city_code: str,
                               passenger: User = Depends(get_current_passenger), db: Session = Depends(get_db)):
    if not request_key or len(request_key) > 128:
        raise HTTPException(404, "Заказ не найден")
    row = db.execute(select(Order, City).join(City, City.id == Order.city_id).where(
        Order.passenger_user_id == passenger.id, City.code == city_code,
        Order.idempotency_key == request_key,
    )).first()
    if row is None:
        raise HTTPException(404, "Заказ не найден")
    order, city = row
    result = order_to_response(order, city)
    result["payment_status"] = passenger_payment_state(order, db.get(TripPaymentConfirmation, order.id))
    return result


@app.get(
    "/api/v1/passenger/orders/{order_identifier}",
    response_model=OrderResponse,
)
def get_passenger_order(
    order_identifier: str,
    passenger: User = Depends(get_current_passenger),
    db: Session = Depends(get_db),
):
    """Fetch one passenger order, including when it is older than history page 1."""
    if len(order_identifier) > 80 or not order_identifier:
        raise HTTPException(404, "Заказ не найден")

    try:
        order_uuid = UUID(order_identifier)
    except ValueError:
        order_uuid = None

    if order_uuid is not None:
        identifier_filter = Order.id == order_uuid
    else:
        identifier_filter = Order.public_number == order_identifier

    order = db.scalar(
        select(Order).where(
            identifier_filter,
            Order.passenger_user_id == passenger.id,
        )
    )
    if order is None:
        raise HTTPException(404, "Заказ не найден")

    city = db.get(City, order.city_id)
    if city is None:
        raise HTTPException(404, "Заказ не найден")

    response = order_to_response(order, city)
    response["payment_status"] = passenger_payment_state(order, db.get(TripPaymentConfirmation, order.id))
    if order.status == "arrived":
        from app.trip_wait53 import waiting_elapsed
        response["waiting_elapsed_seconds"] = waiting_elapsed(db, order.id)
        from app.trip_finance54 import waiting_preview
        response["waiting_preview"] = waiting_preview(db, order)
    if order.status == "accepted":
        live_offer = live_driver_offer(db, order.id, datetime.now(timezone.utc))
        response["search_phase"] = "awaiting_driver" if live_offer is not None else "searching"
    return response


@app.post(
    "/api/v1/passenger/orders/{order_id}/cancel",
    response_model=OrderResponse,
)
def cancel_passenger_order(
    order_id: UUID,
    passenger: User = Depends(get_current_passenger),
    db: Session = Depends(get_db),
):
    """Cancel an unassigned order belonging to the logged-in passenger.

    Assigned/arrived trips need a separate cancellation policy that can
    notify the driver and reconcile fees; avoid silently ending those trips.
    """
    order = db.scalar(
        select(Order)
        .where(
            Order.id == order_id,
            Order.passenger_user_id == passenger.id,
        )
        .with_for_update().execution_options(populate_existing=True)
    )
    if order is None:
        raise HTTPException(404, "Заказ не найден")

    city = db.get(City, order.city_id)
    if city is None:
        raise HTTPException(404, "Заказ не найден")

    # Repeated cancellation must not create additional history records.
    if order.status == "cancelled":
        return order_to_response(order, city)

    if order.status not in {"new", "accepted"}:
        raise HTTPException(
            409,
            "На этом этапе отмена из приложения недоступна",
        )

    now = datetime.now(timezone.utc)
    previous_status = order.status
    order.status = "cancelled"
    order.updated_at = now
    db.execute(text("DELETE FROM passenger_order_locations WHERE order_id = :order_id").bindparams(
        bindparam("order_id", type_=Uuid())), {"order_id": order.id})

    offers = db.scalars(
        select(DriverOrderOffer)
        .where(
            DriverOrderOffer.order_id == order.id,
            DriverOrderOffer.status == "pending",
        )
        .with_for_update()
    ).all()
    for offer in offers:
        offer.status = "cancelled"
        offer.responded_at = now

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            old_status=previous_status,
            new_status="cancelled",
            changed_by_user_id=passenger.id,
        )
    )
    db.commit()
    db.refresh(order)
    return order_to_response(order, city)


# ============================================================
# DISPATCHER ORDERS
# ============================================================

@app.get(
    "/api/v1/dispatch/orders",
    response_model=list[OrderResponse],
)
def list_orders(
    city_code: str = "obolensk",
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = get_dispatcher_profile(
        db,
        dispatcher,
    )

    query = select(Order).order_by(
        Order.created_at.desc()
    )

    if profile.role == "dispatcher":
        query = query.where(
            Order.branch_id == profile.branch_id
        )

    elif profile.role == "chief_dispatcher":
        if city_code:
            city = db.scalar(
                select(City).where(
                    City.code == city_code,
                    City.is_active.is_(True),
                )
            )

            if city is None:
                raise HTTPException(
                    404,
                    "City is not enabled",
                )

            query = query.where(
                Order.city_id == city.id
            )

    orders = db.scalars(query).all()

    result = []

    for order in orders:
        city = db.get(
            City,
            order.city_id,
        )

        if city is not None:
            result.append(
                order_to_response(
                    order,
                    city,
                )
            )

    return result


@app.patch(
    "/api/v1/dispatch/orders/{order_id}/status",
    response_model=OrderResponse,
)
def update_order_status(
    order_id: UUID,
    new_status: str,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    # Same lock order as driver acceptance/completion and payment confirmation.
    order = db.scalar(select(Order).where(Order.id == order_id)
                      .with_for_update().execution_options(populate_existing=True))

    if order is None:
        raise HTTPException(
            404,
            "Order not found",
        )

    ensure_dispatcher_can_access_order(
        db,
        dispatcher,
        order,
    )

    city = db.get(
        City,
        order.city_id,
    )

    if city is None or not city.is_active:
        raise HTTPException(
            404,
            "Order not found",
        )

    # Retrying a terminal action must not create another history or ledger row.
    if new_status == order.status and new_status in {"arrived", "in_progress", "completed", "cancelled"}:
        return order_to_response(order, city)

    allowed = ORDER_STATUSES.get(
        order.status,
        set(),
    )

    if new_status not in allowed:
        raise HTTPException(
            409,
            (
                f"Invalid status transition: "
                f"{order.status} -> {new_status}"
            ),
        )

    # Resolve the assigned driver before changing the status. Completion by
    # support uses the same accounting path as completion by the driver.
    driver = None
    profile = None
    if new_status == "completed":
        driver = db.get(User, order.driver_user_id) if order.driver_user_id is not None else None
        if driver is None:
            raise HTTPException(409, "Невозможно завершить заказ без водителя")
        profile = get_driver_profile(db, driver)
        if profile.city_id != order.city_id:
            raise HTTPException(409, "Город водителя не совпадает с городом заказа")

    old_status = order.status
    now = datetime.now(timezone.utc)
    try:
        if old_status == "arrived" and new_status == "in_progress":
            from app.trip_finance54 import finalize_waiting
            finalize_waiting(db, order, now)
        order.status = new_status
        order.updated_at = now
        if new_status in {"completed", "cancelled", "no_driver_found"}:
            db.execute(text("DELETE FROM passenger_order_locations WHERE order_id = :order_id").bindparams(
                bindparam("order_id", type_=Uuid())), {"order_id": order.id})
            offers = db.scalars(select(DriverOrderOffer).where(
                DriverOrderOffer.order_id == order.id,
                DriverOrderOffer.status == "pending",
            ).with_for_update().execution_options(populate_existing=True)).all()
            for offer in offers:
                offer.status = "cancelled"
                offer.responded_at = now

        db.add(OrderStatusHistory(
            order_id=order.id,
            old_status=old_status,
            new_status=new_status,
            changed_by_user_id=dispatcher.id,
        ))
        if new_status == "completed":
            create_completed_trip_finance(db=db, order=order, driver=driver, profile=profile)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(order)

    return order_to_response(
        order,
        city,
    )
