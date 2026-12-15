
from datetime import datetime, timezone
from uuid import UUID
from decimal import Decimal
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Uuid, bindparam, func, or_, select, text
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.database import get_db
from app.config import settings
from app.wallet_service import (create_completed_trip_finance, get_driver_commission_rate, get_locked_wallet,
    create_mock_payout_request, get_moscow_payout_day, DAILY_PAYOUT_LIMIT_KOPECKS, MINIMUM_PAYOUT_KOPECKS)
from app.legal_dispatch_gate import legal_eligibility
from app.vehicle_catalog import vehicle_matches_order, vehicle_tariffs
from app.models import (
    Branch,
    City,
    DriverFinanceTransaction,
    DriverWallet,
    DriverWalletTransaction,
    DriverPayoutMethod,
    DriverPayoutRequest,
    DriverSettlementProfile,
    TripPaymentConfirmation,
    DriverLocation,
    DriverProfile,
    Order,
    OrderStatusHistory,
    User,
    Vehicle,
)
from app.driver_order_offer_models import DriverOrderOffer
from app.security import (
    create_driver_access_token,
    get_current_driver,
    verify_password,
)

from app.dispatch_driver_api import router as dispatch_driver_router
from app.dispatch_order_api import (
    NO_AVAILABLE_DRIVERS_MESSAGE,
    create_next_driver_offer,
    normalize_datetime,
    dispatch_location_fresh,
    dispatch_scope_open,
)


router = APIRouter(tags=["Driver"])
logger = logging.getLogger(__name__)


DRIVER_ORDER_STATUS_TRANSITIONS = {
    "assigned": "arrived",
    "arrived": "in_progress",
    "in_progress": "completed",
}


def payout_provider_enabled() -> bool:
    return settings.environment.strip().lower() == "development" and settings.wallet_provider == "mock"


def get_or_create_driver_wallet(
    db: Session,
    profile: DriverProfile,
    lock: bool = False,
) -> DriverWallet:
    statement = select(DriverWallet).where(DriverWallet.driver_user_id == profile.user_id)
    if lock:
        db.flush()
        statement = statement.with_for_update().execution_options(populate_existing=True)
    wallet = db.scalar(statement)
    if wallet is None:
        wallet = DriverWallet(driver_user_id=profile.user_id, city_id=profile.city_id, branch_id=profile.branch_id, balance_kopecks=0, reserved_kopecks=0)
        db.add(wallet)
        db.flush()
    return wallet


def driver_wallet_response(db: Session, driver: User, wallet: DriverWallet) -> dict:
    day_start_utc, next_reset_utc = get_moscow_payout_day()
    requested_today = db.scalar(select(func.coalesce(func.sum(DriverPayoutRequest.amount_kopecks), 0)).where(
        DriverPayoutRequest.driver_user_id == driver.id,
        DriverPayoutRequest.created_at >= day_start_utc,
        DriverPayoutRequest.created_at < next_reset_utc,
        DriverPayoutRequest.status.in_(["pending", "processing", "completed"]),
    ))
    requested_today = int(requested_today or 0)
    available_kopecks = max(wallet.balance_kopecks - wallet.reserved_kopecks, 0)
    return {
        "currency": "RUB",
        "balance_kopecks": wallet.balance_kopecks,
        "reserved_kopecks": wallet.reserved_kopecks,
        "available_kopecks": available_kopecks,
        "reservation_shortfall_kopecks": max(wallet.reserved_kopecks - max(wallet.balance_kopecks, 0), 0),
        "updated_at": wallet.updated_at,
        "payouts": {
            "enabled": payout_provider_enabled(),
            "provider_mode": settings.wallet_provider,
            "minimum_kopecks": MINIMUM_PAYOUT_KOPECKS,
            "daily_limit_kopecks": DAILY_PAYOUT_LIMIT_KOPECKS,
            "requested_today_kopecks": requested_today,
            "remaining_today_kopecks": max(DAILY_PAYOUT_LIMIT_KOPECKS - requested_today, 0),
            "fee_kopecks": 0,
            "daily_reset_at": next_reset_utc,
            "timezone": "Europe/Moscow",
        },
    }


def wallet_transaction_response(transaction: DriverWalletTransaction, order_public_number: str | None = None) -> dict:
    return {
        "id": str(transaction.id),
        "order_id": str(transaction.order_id) if transaction.order_id is not None else None,
        "order_public_number": order_public_number,
        "transaction_type": transaction.transaction_type,
        "payment_method": transaction.payment_method,
        "balance_change_kopecks": transaction.balance_change_kopecks,
        "reserved_change_kopecks": transaction.reserved_change_kopecks,
        "balance_after_kopecks": transaction.balance_after_kopecks,
        "reserved_after_kopecks": transaction.reserved_after_kopecks,
        "description": transaction.description,
        "created_at": transaction.created_at,
    }


class DriverLoginRequest(BaseModel):
    login: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=1, max_length=128)


class DriverOnlineRequest(BaseModel):
    is_online: bool


class DriverLocationRequest(BaseModel):
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    accuracy_meters: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    is_mock: bool = False


class DriverOrderStatusRequest(BaseModel):
    status: str = Field(min_length=1, max_length=30)


def get_driver_profile(
    db: Session,
    driver: User,
) -> DriverProfile:
    profile = db.get(DriverProfile, driver.id)

    if profile is None or not profile.is_active:
        raise HTTPException(403, "Профиль водителя недоступен")

    city = db.get(City, profile.city_id)

    if city is None or not city.is_active:
        raise HTTPException(403, "Город водителя неактивен")

    if profile.branch_id is not None:
        branch = db.get(Branch, profile.branch_id)

        if (
            branch is None
            or not branch.is_active
            or branch.city_id != profile.city_id
        ):
            raise HTTPException(403, "Филиал водителя недоступен")

    return profile


def driver_profile_response(
    db: Session,
    driver: User,
    profile: DriverProfile,
) -> dict:
    city = db.get(City, profile.city_id)

    branch = (
        db.get(Branch, profile.branch_id)
        if profile.branch_id is not None
        else None
    )

    vehicles = db.scalars(
        select(Vehicle)
        .where(
            Vehicle.driver_user_id == driver.id,
            Vehicle.city_id == profile.city_id,
            Vehicle.is_active.is_(True),
        )
        .order_by(Vehicle.created_at.desc())
    ).all()

    return {
        "user_id": str(driver.id),
        "username": driver.username,
        "phone": driver.phone,
        "is_active": driver.is_active and profile.is_active,
        "is_online": profile.is_online,
        "rating": str(profile.rating),
        "city": {
            "id": str(city.id),
            "code": city.code,
            "name": city.name,
            "vehicle_catalog_scope": city.vehicle_catalog_scope,
        },
        "branch": (
            {
                "id": str(branch.id),
                "name": branch.name,
            }
            if branch is not None
            else None
        ),
        "vehicles": [
            {
                "id": str(vehicle.id),
                "make": vehicle.make,
                "model": vehicle.model,
                "color": vehicle.color,
                "license_plate": vehicle.license_plate,
                "manufacture_year": vehicle.manufacture_year,
                "tariffs": vehicle_tariffs(db, vehicle),
            }
            for vehicle in vehicles
        ],
    }


def driver_order_response(
    order: Order,
    vehicle: Vehicle | None,
    db: Session | None = None,
) -> dict:
    from app.trip_finance54 import waiting_preview
    finance = db.scalar(select(DriverFinanceTransaction).where(DriverFinanceTransaction.order_id == order.id, DriverFinanceTransaction.driver_user_id == order.driver_user_id, DriverFinanceTransaction.transaction_type == "completed_trip")) if db is not None and order.status == "completed" else None
    return {
        "waiting_preview": waiting_preview(db, order) if db is not None else None,
        "trip_finance": finance_transaction_response(finance) if finance is not None else None,
        "id": str(order.id),
        "public_number": order.public_number,
        "city_id": str(order.city_id),
        "branch_id": (
            str(order.branch_id)
            if order.branch_id is not None
            else None
        ),
        "status": order.status,
        "customer_name": order.customer_name,
        "customer_phone": order.customer_phone,
        "comment": order.comment,
        "child_seat": bool(order.child_seat),
        "animal_transport": bool(order.animal_transport),
        "child_seat_surcharge_kopecks": order.child_seat_surcharge_kopecks,
        "animal_transport_surcharge_kopecks": order.animal_transport_surcharge_kopecks,
        "pickup": {
            "address": order.pickup_address,
            "latitude": order.pickup_latitude,
            "longitude": order.pickup_longitude,
        },
        "destination": {
            "address": order.destination_address,
            "latitude": order.destination_latitude,
            "longitude": order.destination_longitude,
        },
        "route": {
            "distance_meters": order.route_distance_meters,
            "duration_seconds": order.route_duration_seconds,
        },
        "payment_method": order.payment_method,
        "price_rub": order.price_rub,
        "price_kopecks": order.price_kopecks,
        "waiting_charge_kopecks": order.waiting_charge_kopecks,
        "waiting_final_seconds": order.waiting_final_seconds,
        "cargo": (
            {
                "vehicle": order.cargo_vehicle,
                "description": order.cargo_description,
                "loaders": order.cargo_loaders,
                "vehicle_surcharge_kopecks": (
                    order.cargo_vehicle_surcharge_kopecks
                ),
                "loaders_surcharge_kopecks": (
                    order.cargo_loaders_surcharge_kopecks
                ),
            }
            if order.cargo_vehicle is not None
            else None
        ),
        "vehicle": (
            {
                "id": str(vehicle.id),
                "make": vehicle.make,
                "model": vehicle.model,
                "color": vehicle.color,
                "license_plate": vehicle.license_plate,
            }
            if vehicle is not None
            else None
        ),
        "created_at": order.created_at,
        "updated_at": order.updated_at,
    }


def finance_transaction_response(
    transaction: DriverFinanceTransaction,
) -> dict:
    return {
        "id": str(transaction.id),
        "order_id": (
            str(transaction.order_id)
            if transaction.order_id is not None
            else None
        ),
        "transaction_type": transaction.transaction_type,
        "payment_method": transaction.payment_method,
        "driver_rating": (
            str(transaction.driver_rating)
            if transaction.driver_rating is not None
            else None
        ),
        "fare_kopecks": transaction.fare_kopecks,
        "commission_rate_percent": str(
            transaction.commission_rate_percent
        ),
        "commission_kopecks": transaction.commission_kopecks,
        "driver_earning_kopecks": (
            transaction.driver_earning_kopecks
        ),
        "balance_change_kopecks": transaction.balance_change_kopecks,
        "description": transaction.description,
        "created_at": transaction.created_at,
    }


@router.post("/api/v1/driver/auth/login")
def driver_login(
    payload: DriverLoginRequest,
    db: Session = Depends(get_db),
):
    login_value = payload.login.strip()
    from app.login_guard import check_login_attempt
    check_login_attempt("driver", login_value)

    driver = db.scalar(
        select(User).where(
            or_(
                User.username == login_value,
                User.phone == login_value,
            )
        )
    )

    if (
        driver is None
        or not driver.is_active
        or not driver.password_hash
        or not verify_password(
            payload.password,
            driver.password_hash,
        )
    ):
        raise HTTPException(401, "Неверный логин или пароль")

    profile = db.get(DriverProfile, driver.id)

    if profile is None or not profile.is_active:
        raise HTTPException(
            401,
            "Учётная запись водителя недоступна",
        )

    get_driver_profile(db, driver)

    return {
        "access_token": create_driver_access_token(driver.id, db),
        "token_type": "bearer",
    }


@router.get("/api/v1/driver/me")
def driver_me(
    driver: User = Depends(get_current_driver),
    db: Session = Depends(get_db),
):
    profile = get_driver_profile(db, driver)

    return driver_profile_response(db, driver, profile)


@router.get("/api/v1/driver/orders/active")
def driver_active_orders(
    driver: User = Depends(get_current_driver),
    db: Session = Depends(get_db),
):
    profile = get_driver_profile(db, driver)

    orders = db.scalars(
        select(Order)
        .where(
            Order.driver_user_id == driver.id,
            Order.city_id == profile.city_id,
            Order.status.in_(
                ["assigned", "arrived", "in_progress"]
            ),
        )
        .order_by(Order.created_at.asc())
    ).all()

    result = []

    for order in orders:
        vehicle = (
            db.get(Vehicle, order.vehicle_id)
            if order.vehicle_id is not None
            else None
        )

        result.append(driver_order_response(order, vehicle, db))

    return {
        "orders_count": len(result),
        "orders": result,
    }


@router.post("/api/v1/driver/orders/{order_id}/status")
def update_driver_order_status(
    order_id: UUID,
    payload: DriverOrderStatusRequest,
    driver: User = Depends(get_current_driver),
    db: Session = Depends(get_db),
):
    profile = get_driver_profile(db, driver)

    order = db.scalar(
        select(Order)
        .where(
            Order.id == order_id,
            Order.driver_user_id == driver.id,
            Order.city_id == profile.city_id,
        )
        .with_for_update().execution_options(populate_existing=True)
    )

    if order is None:
        raise HTTPException(
            404,
            "Активный заказ водителя не найден",
        )

    # Повторный POST после потери сетевого ответа не должен создавать
    # второй журнал события или повторно начислять деньги водителю.
    if payload.status == order.status and payload.status in DRIVER_ORDER_STATUS_TRANSITIONS.values():
        vehicle = db.get(Vehicle, order.vehicle_id) if order.vehicle_id is not None else None
        return {
            "success": True,
            "message": "Статус уже установлен",
            "order": driver_order_response(order, vehicle, db),
        }

    expected_status = DRIVER_ORDER_STATUS_TRANSITIONS.get(
        order.status
    )

    if expected_status is None:
        raise HTTPException(
            409,
            "Для этого заказа изменение статуса водителем запрещено",
        )

    if payload.status != expected_status:
        raise HTTPException(
            409,
            (
                f"Недопустимый переход статуса: "
                f"{order.status} -> {payload.status}. "
                f"Следующий статус: {expected_status}"
            ),
        )

    old_status = order.status
    now = datetime.now(timezone.utc)

    if old_status == "arrived" and payload.status == "in_progress":
        from app.trip_finance54 import finalize_waiting
        finalize_waiting(db, order, now)
    order.status = payload.status
    order.updated_at = now

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            old_status=old_status,
            new_status=payload.status,
            changed_by_user_id=driver.id,
        )
    )

    if payload.status in {"completed", "cancelled"}:
        db.execute(text("DELETE FROM passenger_order_locations WHERE order_id = :order_id").bindparams(
            bindparam("order_id", type_=Uuid())), {"order_id": order.id})

    if payload.status == "completed":
        create_completed_trip_finance(
            db=db,
            order=order,
            driver=driver,
            profile=profile,
        )

    try:
        db.commit()
        db.refresh(order)
    except Exception:
        db.rollback()
        raise

    vehicle = (
        db.get(Vehicle, order.vehicle_id)
        if order.vehicle_id is not None
        else None
    )

    return {
        "success": True,
        "message": "Статус заказа обновлён",
        "order": driver_order_response(order, vehicle, db),
    }


@router.get("/api/v1/driver/finance")
def driver_finance_summary(driver: User = Depends(get_current_driver), db: Session = Depends(get_db)):
    profile = get_driver_profile(db, driver)
    totals = db.execute(select(
        func.coalesce(func.sum(DriverFinanceTransaction.fare_kopecks), 0),
        func.coalesce(func.sum(DriverFinanceTransaction.commission_kopecks), 0),
        func.coalesce(func.sum(DriverFinanceTransaction.driver_earning_kopecks), 0),
        func.count(DriverFinanceTransaction.id).filter(DriverFinanceTransaction.transaction_type == "completed_trip"),
    ).where(
        DriverFinanceTransaction.driver_user_id == driver.id,
        DriverFinanceTransaction.city_id == profile.city_id,
    )).one()
    locked_profile = db.scalar(select(DriverProfile).where(DriverProfile.user_id == driver.id).with_for_update())
    if locked_profile is None or not locked_profile.is_active:
        raise HTTPException(403, "Профиль водителя недоступен")
    wallet = get_or_create_driver_wallet(db, locked_profile, lock=True)
    # Completed electronic rides not yet credited (including mismatched receipts).
    pending_electronic = db.scalar(select(func.coalesce(func.sum(
        DriverFinanceTransaction.driver_earning_kopecks), 0)).outerjoin(
        DriverWalletTransaction,
        (DriverWalletTransaction.order_id == DriverFinanceTransaction.order_id)
        & (DriverWalletTransaction.driver_user_id == DriverFinanceTransaction.driver_user_id)
        & (DriverWalletTransaction.transaction_type == "electronic_earning_credit"),
    ).where(
        DriverFinanceTransaction.driver_user_id == driver.id,
        DriverFinanceTransaction.transaction_type == "completed_trip",
        DriverFinanceTransaction.payment_method.in_(["card", "sbp"]),
        DriverWalletTransaction.id.is_(None),
    ))
    db.commit()
    db.refresh(wallet)
    return {
        "currency": "RUB",
        "awaiting_electronic_payment_kopecks": int(pending_electronic or 0),
        "fare_total_kopecks": int(totals[0]),
        "commission_total_kopecks": int(totals[1]),
        "earnings_total_kopecks": int(totals[2]),
        "completed_trips": int(totals[3]),
        "current_rating": str(locked_profile.rating),
        "current_commission_rate_percent": str(get_driver_commission_rate(Decimal(str(locked_profile.rating)))),
        "wallet": driver_wallet_response(db, driver, wallet),
    }


@router.get("/api/v1/driver/wallet")
def driver_wallet(driver: User = Depends(get_current_driver), db: Session = Depends(get_db)):
    get_driver_profile(db, driver)
    locked_profile = db.scalar(select(DriverProfile).where(DriverProfile.user_id == driver.id).with_for_update())
    if locked_profile is None or not locked_profile.is_active:
        raise HTTPException(403, "Профиль водителя недоступен")
    wallet = get_or_create_driver_wallet(db, locked_profile, lock=True)
    db.commit()
    db.refresh(wallet)
    return driver_wallet_response(db, driver, wallet)


@router.get("/api/v1/driver/wallet/transactions")
def driver_wallet_transactions(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    driver: User = Depends(get_current_driver),
    db: Session = Depends(get_db),
):
    profile = get_driver_profile(db, driver)
    rows = db.execute(select(DriverWalletTransaction, Order.public_number)
        .outerjoin(Order, Order.id == DriverWalletTransaction.order_id)
        .where(DriverWalletTransaction.driver_user_id == driver.id)
        .order_by(DriverWalletTransaction.created_at.desc(), DriverWalletTransaction.id.desc())
        .limit(limit).offset(offset)).all()
    return {
        "items": [wallet_transaction_response(tx, number) for tx, number in rows],
        "limit": limit,
        "offset": offset,
        "city_id": str(profile.city_id),
    }


@router.get("/api/v1/driver/payout-methods")
def driver_payout_methods(driver: User = Depends(get_current_driver), db: Session = Depends(get_db)):
    get_driver_profile(db, driver)
    methods = db.scalars(select(DriverPayoutMethod).where(
        DriverPayoutMethod.driver_user_id == driver.id,
        DriverPayoutMethod.is_active.is_(True),
    ).order_by(DriverPayoutMethod.is_default.desc(), DriverPayoutMethod.created_at.asc())).all()
    return {
        "items": [{
            "id": str(method.id),
            "method_type": method.method_type,
            "masked_details": method.masked_details,
            "display_label": method.display_label,
            "is_default": method.is_default,
            "created_at": method.created_at,
        } for method in methods],
        "management_enabled": payout_provider_enabled(),
        "message": "Только тестовые реквизиты; реальный банк не подключён",
    }


@router.get("/api/v1/driver/payout-requests")
def driver_payout_requests(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    driver: User = Depends(get_current_driver),
    db: Session = Depends(get_db),
):
    get_driver_profile(db, driver)
    requests = db.scalars(select(DriverPayoutRequest)
        .where(DriverPayoutRequest.driver_user_id == driver.id)
        .order_by(DriverPayoutRequest.created_at.desc(), DriverPayoutRequest.id.desc())
        .limit(limit).offset(offset)).all()
    return {
        "items": [{
            "id": str(item.id),
            "amount_kopecks": item.amount_kopecks,
            "status": item.status,
            "created_at": item.created_at,
            "processed_at": item.processed_at,
            "completed_at": item.completed_at,
        } for item in requests],
        "limit": limit,
        "offset": offset,
    }

class SettlementProfileUpdate(BaseModel):
    payment_type: str = Field(pattern="^(self_employed|sole_proprietor|fleet_driver)$")
    fleet_organization_id: UUID | None = None


@router.get("/api/v1/driver/settlement-profile")
def get_settlement_profile(driver: User = Depends(get_current_driver), db: Session = Depends(get_db)):
    get_driver_profile(db, driver)
    item = db.get(DriverSettlementProfile, driver.id)
    return {"payment_type": item.payment_type if item else None,
            "fleet_organization_id": str(item.fleet_organization_id) if item and item.fleet_organization_id else None,
            "verification_status": item.verification_status if item else "not_submitted"}


@router.put("/api/v1/driver/settlement-profile")
def update_settlement_profile(payload: SettlementProfileUpdate,
                              driver: User = Depends(get_current_driver), db: Session = Depends(get_db)):
    get_driver_profile(db, driver)
    get_locked_wallet(db, driver.id)  # Serialize profile changes and payout creation.
    if payload.payment_type == "fleet_driver" and payload.fleet_organization_id is None:
        raise HTTPException(422, "Для водителя парка нужна организация")
    if payload.payment_type != "fleet_driver" and payload.fleet_organization_id is not None:
        raise HTTPException(422, "Организация допустима только для таксопарка")
    if payload.fleet_organization_id is not None:
        from app.organization_models import Organization
        if db.get(Organization, payload.fleet_organization_id) is None:
            raise HTTPException(422, "Организация таксопарка не найдена")
    item = db.scalar(select(DriverSettlementProfile).where(
        DriverSettlementProfile.driver_user_id == driver.id).with_for_update())
    if item is not None and item.verification_status == "verified":
        raise HTTPException(409, "Смена подтверждённых реквизитов требует повторной проверки оператором")
    if item is None:
        item = DriverSettlementProfile(driver_user_id=driver.id, payment_type=payload.payment_type,
                                       fleet_organization_id=payload.fleet_organization_id)
        db.add(item)
    else:
        item.payment_type = payload.payment_type
        item.fleet_organization_id = payload.fleet_organization_id
        item.verification_status = "pending"
    db.commit()
    return {"payment_type": item.payment_type, "verification_status": "pending"}


class PayoutRequestCreate(BaseModel):
    amount_kopecks: int = Field(ge=1000)
    payout_method_id: UUID
    idempotency_key: str = Field(min_length=8, max_length=128)


@router.post("/api/v1/driver/payout-requests", status_code=201)
def create_driver_payout_request(payload: PayoutRequestCreate,
                                 driver: User = Depends(get_current_driver), db: Session = Depends(get_db)):
    get_driver_profile(db, driver)
    if not payout_provider_enabled():
        raise HTTPException(503, "Банковские выплаты пока не подключены")
    result = create_mock_payout_request(db, driver_id=driver.id,
        amount_kopecks=payload.amount_kopecks, payout_method_id=payload.payout_method_id,
        idempotency_key=payload.idempotency_key)
    db.commit()
    return result


@router.post("/api/v1/driver/payout-methods/mock", status_code=201)
def create_mock_payout_method(driver: User = Depends(get_current_driver), db: Session = Depends(get_db)):
    get_driver_profile(db, driver)
    if not payout_provider_enabled():
        raise HTTPException(404, "Тестовые реквизиты недоступны")
    get_locked_wallet(db, driver.id)  # Serialize concurrent creation of mock methods.
    method = db.scalar(select(DriverPayoutMethod).where(
        DriverPayoutMethod.driver_user_id == driver.id,
        DriverPayoutMethod.provider == "mock",
        DriverPayoutMethod.is_active.is_(True)))
    if method is None:
        from uuid import uuid4
        method = DriverPayoutMethod(driver_user_id=driver.id, method_type="card",
                                    provider="mock", provider_method_id=f"mock-{uuid4()}",
                                    masked_details="Тестовый счёт ···· 0000",
                                    display_label="Тестовый способ вывода (без перевода денег)", is_default=True)
        db.add(method)
        db.commit()
    return {"id": str(method.id), "display_label": method.display_label}


@router.get("/api/v1/driver/finance/transactions")
def driver_finance_transactions(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    driver: User = Depends(get_current_driver),
    db: Session = Depends(get_db),
):
    profile = get_driver_profile(db, driver)

    transactions = db.scalars(
        select(DriverFinanceTransaction)
        .where(
            DriverFinanceTransaction.driver_user_id == driver.id,
            DriverFinanceTransaction.city_id == profile.city_id,
        )
        .order_by(
            DriverFinanceTransaction.created_at.desc(),
            DriverFinanceTransaction.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    ).all()

    return {
        "items": [
            finance_transaction_response(item)
            for item in transactions
        ],
        "limit": limit,
        "offset": offset,
    }

@router.post("/api/v1/driver/online")
def set_driver_online(
    payload: DriverOnlineRequest,
    driver: User = Depends(get_current_driver),
    db: Session = Depends(get_db),
):
    profile = get_driver_profile(db, driver)

    profile.is_online = payload.is_online

    db.commit()
    db.refresh(profile)

    return {
        "success": True,
        "is_online": profile.is_online,
    }


@router.post("/api/v1/driver/location")
def update_driver_location(
    payload: DriverLocationRequest,
    driver: User = Depends(get_current_driver),
    db: Session = Depends(get_db),
):
    get_driver_profile(db, driver)
    if payload.is_mock:
        raise HTTPException(422, "Тестовые координаты не принимаются")

    now = datetime.now(timezone.utc)

    location = db.get(DriverLocation, driver.id)

    if location is None:
        location = DriverLocation(
            driver_user_id=driver.id,
            latitude=payload.latitude,
            longitude=payload.longitude,
            accuracy_meters=payload.accuracy_meters,
            recorded_at=now,
            updated_at=now,
        )
        db.add(location)
    else:
        location.latitude = payload.latitude
        location.longitude = payload.longitude
        location.accuracy_meters = payload.accuracy_meters
        location.recorded_at = now
        location.updated_at = now

    db.commit()
    db.refresh(location)

    return {
        "success": True,
        "latitude": location.latitude,
        "longitude": location.longitude,
        "accuracy_meters": location.accuracy_meters,
        "recorded_at": location.recorded_at,
    }


# Подключаем диспетчерские маршруты GPS водителей.
router.include_router(dispatch_driver_router)


# ============================================================
# DRIVER ORDER OFFERS
# ============================================================

DRIVER_OFFER_ACTIVE_ORDER_STATUSES = (
    "assigned",
    "arrived",
    "in_progress",
)


def _advance_after_driver_offer(
    db: Session,
    order_id: UUID,
) -> dict:
    """
    После отказа, истечения срока или отмены предложения
    создаёт предложение следующему подходящему водителю.
    """
    # The driver's decision is already committed. A failed fast retry must
    # not turn that decision into an HTTP failure; the worker owns the queue.
    try:
        order = db.scalar(select(Order).where(Order.id == order_id)
                          .with_for_update().execution_options(populate_existing=True))
        if order is None or order.status != "accepted" or order.driver_user_id is not None:
            return {"success": True, "offered": False, "search_in_progress": False}
        from app.dispatch_engine import mark_no_driver_found
        now = datetime.now(timezone.utc)
        if (now - normalize_datetime(order.created_at)).total_seconds() >= settings.dispatch_search_timeout_seconds:
            finished = mark_no_driver_found(db, order, now)
            return {"success": True, "offered": False, "no_driver_found": finished,
                    "search_in_progress": not finished}
        result = create_next_driver_offer(db=db, order=order)
        # Never disclose the next driver's ID, vehicle, offer ID, location or
        # response deadline to the driver who just lost/declined this offer.
        offered = bool(result.get("offered"))
        finished = bool(result.get("no_driver_found"))
        return {"success": True, "offered": offered, "no_driver_found": finished,
                "search_in_progress": not finished}
    except HTTPException as exc:
        if exc.status_code != 409 or exc.detail != NO_AVAILABLE_DRIVERS_MESSAGE:
            logger.warning("Immediate redispatch rejected for order %s (HTTP %s)", order_id, exc.status_code)
    except Exception as exc:
        # Do not log SQL parameters or customer data from the exception.
        logger.error("Immediate redispatch failed for order %s (%s); worker will retry", order_id, type(exc).__name__)
    finally:
        # Do not keep order/driver locks after a no-op or failed retry.
        if db.in_transaction():
            db.rollback()
    return {"success": True, "offered": False, "search_in_progress": True}


@router.get("/api/v1/driver/orders/offers")
def driver_order_offers(
    driver: User = Depends(get_current_driver),
    db: Session = Depends(get_db),
):
    profile = get_driver_profile(db, driver)

    if not profile.is_online:
        return {
            "offers_count": 0,
            "offers": [],
        }

    now = datetime.now(timezone.utc)

    offers = db.scalars(
        select(DriverOrderOffer)
        .where(
            DriverOrderOffer.driver_user_id == driver.id,
            DriverOrderOffer.status == "pending",
            DriverOrderOffer.expires_at > now,
        )
        .order_by(
            DriverOrderOffer.offered_at.asc(),
            DriverOrderOffer.created_at.asc(),
        )
    ).all()

    result = []

    for offer in offers:
        order = db.get(Order, offer.order_id)

        if (
            order is None
            or order.status != "accepted"
            or order.driver_user_id is not None
            or order.city_id != profile.city_id
        ):
            continue

        vehicle = db.get(Vehicle, offer.vehicle_id)

        if (
            vehicle is None
            or not vehicle.is_active
            or vehicle.driver_user_id != driver.id
            or vehicle.city_id != profile.city_id
        ):
            continue

        result.append(
            {
                "offer_id": str(offer.id),
                "attempt_number": offer.attempt_number,
                "response_timeout_seconds": (
                    offer.response_timeout_seconds
                ),
                "offered_at": offer.offered_at,
                "expires_at": offer.expires_at,
                "distance_to_pickup_meters": (
                    offer.distance_meters
                ),
                "order": driver_order_response(
                    order,
                    vehicle,
                ),
            }
        )

    return {
        "offers_count": len(result),
        "offers": result,
    }


@router.get("/api/v1/driver/orders/{order_id}")
def driver_order_details(
    order_id: UUID,
    driver: User = Depends(get_current_driver),
    db: Session = Depends(get_db),
):
    profile = get_driver_profile(db, driver)
    order = db.scalar(
        select(Order).where(
            Order.id == order_id,
            Order.driver_user_id == driver.id,
            Order.city_id == profile.city_id,
        )
    )

    if order is None:
        raise HTTPException(404, "Заказ не найден")

    vehicle = (
        db.get(Vehicle, order.vehicle_id)
        if order.vehicle_id is not None
        else None
    )

    return {
        "order": driver_order_response(
            order,
            vehicle,
            db,
        )
    }


@router.post(
    "/api/v1/driver/orders/offers/{offer_id}/accept"
)
def accept_driver_order_offer(
    offer_id: UUID,
    driver: User = Depends(get_current_driver),
    db: Session = Depends(get_db),
):
    get_driver_profile(db, driver)

    # Единый порядок блокировок: сначала заказ, затем предложение.
    offer_order_id = db.scalar(
        select(DriverOrderOffer.order_id).where(
            DriverOrderOffer.id == offer_id,
            DriverOrderOffer.driver_user_id == driver.id,
        )
    )

    if offer_order_id is None:
        raise HTTPException(404, "Предложение заказа не найдено")

    order = db.scalar(
        select(Order)
        .where(Order.id == offer_order_id)
        .with_for_update()
    )

    if order is None:
        raise HTTPException(404, "Заказ не найден")

    offer = db.scalar(
        select(DriverOrderOffer)
        .where(
            DriverOrderOffer.id == offer_id,
            DriverOrderOffer.driver_user_id == driver.id,
        )
        .with_for_update()
    )

    if offer is None:
        raise HTTPException(404, "Предложение заказа не найдено")

    if offer.status == "accepted" and order.driver_user_id == driver.id and order.status in DRIVER_OFFER_ACTIVE_ORDER_STATUSES:
        vehicle = db.get(Vehicle, order.vehicle_id) if order.vehicle_id else None
        return {"success": True, "accepted": True, "message": "Заказ уже принят",
                "order": driver_order_response(order, vehicle, db)}

    if offer.status != "pending":
        raise HTTPException(
            409,
            "Предложение больше не ожидает ответа",
        )

    now = datetime.now(timezone.utc)

    expires_at = offer.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if expires_at <= now:
        offer.status = "expired"
        offer.responded_at = now
        db.commit()

        next_offer = _advance_after_driver_offer(
            db,
            order.id,
        )

        return {
            "success": False,
            "expired": True,
            "message": "Время принятия заказа истекло",
            "next_offer": next_offer,
        }

    if (
        order.status != "accepted"
        or order.driver_user_id is not None
    ):
        offer.status = "cancelled"
        offer.responded_at = now
        db.commit()

        return {
            "success": False,
            "cancelled": True,
            "message": "Заказ уже недоступен для принятия",
        }

    locked_profile = db.scalar(
        select(DriverProfile)
        .where(DriverProfile.user_id == driver.id)
        .with_for_update().execution_options(populate_existing=True)
    )

    if (
        locked_profile is None
        or not locked_profile.is_active
        or not locked_profile.is_online
        or locked_profile.city_id != order.city_id
    ):
        offer.status = "cancelled"
        offer.responded_at = now
        db.commit()

        next_offer = _advance_after_driver_offer(
            db,
            order.id,
        )

        return {
            "success": False,
            "cancelled": True,
            "message": "Водитель больше не может принять заказ",
            "next_offer": next_offer,
        }

    branch_is_eligible = (
        locked_profile.branch_id == order.branch_id
        or locked_profile.branch_id is None
    )

    vehicle = db.get(Vehicle, offer.vehicle_id, populate_existing=True)
    now = datetime.now(timezone.utc)

    if (
        not branch_is_eligible
        or not dispatch_scope_open(db, order)
        or not dispatch_location_fresh(db.get(DriverLocation, driver.id, populate_existing=True), now)
        or normalize_datetime(offer.expires_at) <= now
        or vehicle is None
        or not vehicle.is_active
        or vehicle.driver_user_id != driver.id
        or vehicle.city_id != order.city_id
    ):
        offer.status = "cancelled"
        offer.responded_at = now
        db.commit()

        next_offer = _advance_after_driver_offer(
            db,
            order.id,
        )

        return {
            "success": False,
            "cancelled": True,
            "message": "Автомобиль или водитель больше не подходят для заказа",
            "next_offer": next_offer,
        }

    if not vehicle_matches_order(db, order, vehicle, lock=True):
        offer.status = "cancelled"
        offer.responded_at = now
        db.commit()
        return {"success":False,"cancelled":True,"message":"Автомобиль не допущен к тарифу","reason_code":"VEHICLE_TARIFF_BLOCKED",
                "next_offer": _advance_after_driver_offer(db, order.id)}
    # Re-check at acceptance: eligibility can expire after the offer was created.
    permitted, blockers = legal_eligibility(db, driver.id, vehicle.id,
        child_seats_required=bool(order.child_seat))
    if not permitted:
        offer.status = "cancelled"
        offer.responded_at = now
        db.commit()
        return {"success": False, "cancelled": True,
                "message": "Допуск к заказу не подтверждён",
                "reason_code": "LEGAL_DISPATCH_BLOCKED", "reasons": list(blockers),
                "next_offer": _advance_after_driver_offer(db, order.id)}

    busy_order_id = db.scalar(
        select(Order.id)
        .where(
            or_(Order.driver_user_id == driver.id, Order.vehicle_id == vehicle.id),
            Order.status.in_(
                DRIVER_OFFER_ACTIVE_ORDER_STATUSES
            ),
            Order.id != order.id,
        )
        .limit(1)
    )

    if busy_order_id is not None:
        offer.status = "cancelled"
        offer.responded_at = now
        db.commit()

        next_offer = _advance_after_driver_offer(
            db,
            order.id,
        )

        return {
            "success": False,
            "cancelled": True,
            "message": "У водителя уже есть активный заказ",
            "next_offer": next_offer,
        }

    old_status = order.status

    offer.status = "accepted"
    offer.responded_at = now

    order.driver_user_id = driver.id
    order.vehicle_id = vehicle.id
    order.status = "assigned"
    order.updated_at = now

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            old_status=old_status,
            new_status="assigned",
            changed_by_user_id=driver.id,
        )
    )

    other_pending_offers = db.scalars(
        select(DriverOrderOffer)
        .where(
            DriverOrderOffer.order_id == order.id,
            DriverOrderOffer.id != offer.id,
            DriverOrderOffer.status == "pending",
        )
        .with_for_update()
    ).all()

    for other_offer in other_pending_offers:
        other_offer.status = "cancelled"
        other_offer.responded_at = now

    try:
        db.commit()
        db.refresh(order)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Назначение конфликтует с другим активным заказом")
    except Exception:
        db.rollback()
        raise

    return {
        "success": True,
        "accepted": True,
        "message": "Заказ принят водителем",
        "order": driver_order_response(
            order,
            vehicle,
            db,
        ),
    }

@router.post(
    "/api/v1/driver/orders/offers/{offer_id}/reject"
)
def reject_driver_order_offer(
    offer_id: UUID,
    driver: User = Depends(get_current_driver),
    db: Session = Depends(get_db),
):
    get_driver_profile(db, driver)

    offer_order_id = db.scalar(
        select(DriverOrderOffer.order_id).where(
            DriverOrderOffer.id == offer_id,
            DriverOrderOffer.driver_user_id == driver.id,
        )
    )

    if offer_order_id is None:
        raise HTTPException(404, "Предложение заказа не найдено")

    # Единый порядок блокировок: сначала заказ, затем предложение.
    order = db.scalar(
        select(Order)
        .where(Order.id == offer_order_id)
        .with_for_update()
    )

    if order is None:
        raise HTTPException(404, "Заказ не найден")

    offer = db.scalar(
        select(DriverOrderOffer)
        .where(
            DriverOrderOffer.id == offer_id,
            DriverOrderOffer.driver_user_id == driver.id,
        )
        .with_for_update()
    )

    if offer is None:
        raise HTTPException(404, "Предложение заказа не найдено")

    if offer.status == "rejected":
        return {"success": True, "rejected": True, "expired": False, "message": "Отказ уже зарегистрирован"}

    if offer.status != "pending":
        raise HTTPException(
            409,
            "Предложение больше не ожидает ответа",
        )

    now = datetime.now(timezone.utc)

    expires_at = offer.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if expires_at <= now:
        offer.status = "expired"
        message = "Время принятия заказа истекло"
        expired = True
    else:
        offer.status = "rejected"
        message = "Вы отказались от заказа"
        expired = False

    offer.responded_at = now

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    next_offer = _advance_after_driver_offer(
        db,
        order.id,
    )

    return {
        "success": True,
        "rejected": not expired,
        "expired": expired,
        "message": message,
        "next_offer": next_offer,
    }


# Offer expiry now belongs to app.dispatch_worker, not the HTTP API.
