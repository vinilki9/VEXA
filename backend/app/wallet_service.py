"""VEXA accounting wallet. No real funds are held by this module.

Only a trusted payment adapter may invoke record_verified_electronic_payment.
Mock confirmations and payouts are development-only, with no HTTP confirmation endpoint.
"""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal, ROUND_HALF_UP
from app.config import settings
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.models import (
    DriverProfile, DriverWallet, DriverWalletTransaction,
    DriverFinanceTransaction, DriverPayoutRequest, Order,
    TripPaymentConfirmation, User, DriverPayoutMethod, DriverSettlementProfile,
)


def get_locked_wallet(db: Session, driver_id: UUID) -> DriverWallet:
    # Flush pending local changes before refreshing rows under lock. A cached
    # ORM identity must not overwrite a balance committed by another session.
    db.flush()
    profile = db.scalar(select(DriverProfile).where(DriverProfile.user_id == driver_id)
                        .with_for_update().execution_options(populate_existing=True))
    if profile is None:
        raise HTTPException(404, "Водитель не найден")
    wallet = db.scalar(select(DriverWallet).where(DriverWallet.driver_user_id == driver_id)
                       .with_for_update().execution_options(populate_existing=True))
    if wallet is None:
        wallet = DriverWallet(driver_user_id=driver_id, city_id=profile.city_id,
                              branch_id=profile.branch_id, balance_kopecks=0, reserved_kopecks=0)
        db.add(wallet)
        db.flush()
    return wallet


def record_verified_electronic_payment(db: Session, *, order_id: UUID,
                                       provider: str, provider_payment_id: str,
                                       amount_kopecks: int) -> bool:
    """Called after trusted gateway signature + final settlement status verified.

    Requires the caller to own transaction and commit. Returns False for an
    exact duplicate. Conflicting confirmations are rejected, never overwritten.
    """
    # No real adapter is configured in this release. Fail closed even if an
    # internal caller supplies an arbitrary provider name.
    if provider != "mock":
        raise HTTPException(503, "Платёжный провайдер не подключён")
    require_mock_mode()
    db.flush()
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update()
                      .execution_options(populate_existing=True))
    if order is None or order.payment_method not in ("card", "sbp"):
        raise HTTPException(409, "Заказ не допускает электронное подтверждение")
    expected = order.price_kopecks if order.price_kopecks is not None else (
        order.price_rub * 100 if order.price_rub is not None else None)
    if amount_kopecks <= 0 or expected != amount_kopecks:
        raise HTTPException(409, "Сумма подтверждения не совпадает со стоимостью заказа")
    if not provider or not provider_payment_id:
        raise HTTPException(422, "Нет идентификатора банковского платежа")
    existing = db.get(TripPaymentConfirmation, order_id)
    if existing is not None:
        if (existing.provider, existing.provider_payment_id, existing.amount_kopecks) != (
            provider, provider_payment_id, amount_kopecks):
            raise HTTPException(409, "Конфликт подтверждений оплаты")
        credit_confirmed_trip(db, order)
        return False
    duplicate = db.scalar(select(TripPaymentConfirmation.order_id).where(
        TripPaymentConfirmation.provider == provider,
        TripPaymentConfirmation.provider_payment_id == provider_payment_id))
    if duplicate is not None:
        raise HTTPException(409, "Платёж уже привязан к другому заказу")
    db.add(TripPaymentConfirmation(order_id=order.id, provider=provider,
                                   provider_payment_id=provider_payment_id,
                                   amount_kopecks=amount_kopecks))
    db.flush()
    credit_confirmed_trip(db, order)
    return True


def credit_confirmed_trip(db: Session, order: Order) -> bool:
    """Pay only after BOTH ride completion and a verified bank confirmation."""
    if order.status != "completed" or order.payment_method not in ("card", "sbp"):
        return False
    receipt = db.get(TripPaymentConfirmation, order.id)
    if receipt is None or order.driver_user_id is None:
        return False
    finance = db.scalar(select(DriverFinanceTransaction).where(
        DriverFinanceTransaction.order_id == order.id,
        DriverFinanceTransaction.transaction_type == "completed_trip",
    ))
    if finance is None:
        return False
    # Fare can change after an early payment confirmation. Do not credit a
    # different amount; leave the ride completed for manual reconciliation.
    if receipt.amount_kopecks != finance.fare_kopecks:
        return False
    if receipt.provider != "mock" or (settings.environment.strip().lower() != "development" or settings.wallet_provider != "mock"):
        return False
    if finance.driver_user_id != order.driver_user_id:
        raise HTTPException(409, "Получатель заказа и финансовой операции не совпадает")
    wallet = get_locked_wallet(db, order.driver_user_id)
    key = f"trip:{order.id}:paid"
    if db.scalar(select(DriverWalletTransaction.id).where(
            DriverWalletTransaction.driver_user_id == order.driver_user_id,
            DriverWalletTransaction.idempotency_key == key)) is not None:
        return False
    amount = finance.driver_earning_kopecks
    wallet.balance_kopecks += amount
    wallet.updated_at = datetime.now(timezone.utc)
    db.add(DriverWalletTransaction(
        driver_user_id=order.driver_user_id, order_id=order.id,
        transaction_type="electronic_earning_credit", payment_method=order.payment_method,
        balance_change_kopecks=amount, reserved_change_kopecks=0,
        balance_after_kopecks=wallet.balance_kopecks,
        reserved_after_kopecks=wallet.reserved_kopecks,
        idempotency_key=key,
        description=f"Подтверждённая оплата поездки №{order.public_number}",
    ))
    return True


def require_mock_mode() -> None:
    if settings.environment.strip().lower() != "development" or settings.wallet_provider != "mock":
        raise HTTPException(403, "Тестовые финансовые операции отключены")


def settle_demo_payout(db: Session, payout_id: UUID, *, succeeded: bool) -> None:
    """Trusted mock worker only. A real bank adapter must verify final status."""
    require_mock_mode()
    db.flush()
    request = db.scalar(select(DriverPayoutRequest).where(DriverPayoutRequest.id == payout_id)
                        .with_for_update().execution_options(populate_existing=True))
    if request is None:
        raise HTTPException(404, "Выплата не найдена")
    if request.provider != "mock":
        raise HTTPException(409, "Заявка не относится к тестовому провайдеру")
    if request.status in ("completed", "failed", "rejected"):
        return
    wallet = get_locked_wallet(db, request.driver_user_id)
    if request.status not in ("pending", "processing") or wallet.reserved_kopecks < request.amount_kopecks:
        raise HTTPException(409, "Некорректный резерв выплаты")
    amount = request.amount_kopecks
    wallet.reserved_kopecks -= amount
    if succeeded:
        wallet.balance_kopecks -= amount
    wallet.updated_at = datetime.now(timezone.utc)
    request.status = "completed" if succeeded else "failed"
    request.provider = "mock"
    request.provider_payout_id = f"demo-{payout_id}"
    request.processed_at = datetime.now(timezone.utc)
    request.completed_at = request.processed_at if succeeded else None
    db.add(DriverWalletTransaction(
        driver_user_id=request.driver_user_id, order_id=None,
        transaction_type="payout_completed" if succeeded else "payout_release",
        balance_change_kopecks=-amount if succeeded else 0,
        reserved_change_kopecks=-amount,
        balance_after_kopecks=wallet.balance_kopecks,
        reserved_after_kopecks=wallet.reserved_kopecks,
        idempotency_key=f"payout:{payout_id}:settled",
        description="Тестовая выплата: деньги не переводились" if succeeded else "Ошибка тестовой выплаты, резерв освобождён",
    ))


# Commission is a contracted platform rate, not affected by driver rating.
def get_driver_commission_rate(rating: Decimal) -> Decimal:
    return Decimal(settings.wallet_commission_percent)


def calculate_commission(fare_kopecks: int, rate: Decimal) -> int:
    amount = (
        Decimal(fare_kopecks)
        * rate
        / Decimal("100")
    )
    return int(
        amount.quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP,
        )
    )


def create_completed_trip_finance(db: Session, order: Order, driver: User, profile: DriverProfile) -> None:
    locked_profile = db.scalar(select(DriverProfile).where(DriverProfile.user_id == driver.id).with_for_update())
    if locked_profile is None or not locked_profile.is_active:
        raise HTTPException(409, "Профиль водителя недоступен")
    profile = locked_profile
    existing = db.scalar(select(DriverFinanceTransaction.id).where(
        DriverFinanceTransaction.order_id == order.id,
        DriverFinanceTransaction.transaction_type == "completed_trip",
    ))
    if existing is not None:
        return
    fare_kopecks = order.price_kopecks
    if fare_kopecks is None and order.price_rub is not None:
        fare_kopecks = order.price_rub * 100
    if fare_kopecks is None or fare_kopecks < 0:

        raise HTTPException(409, "Невозможно завершить поездку: стоимость заказа не указана")
    rating = Decimal(str(profile.rating))
    commission_rate = get_driver_commission_rate(rating)
    commission_kopecks = calculate_commission(fare_kopecks, commission_rate)
    driver_earning_kopecks = fare_kopecks - commission_kopecks
    if order.payment_method in ("cash", "driver_transfer"):
        balance_change_kopecks = -commission_kopecks
        wallet_transaction_type = "commission_debit"
        description = f"Комиссия VEXA за заказ №{order.public_number}"
    elif order.payment_method in ("card", "sbp"):
        # Electronic money is NOT credited just because the trip ended.
        # A trusted bank confirmation is required, regardless of event order.
        balance_change_kopecks = 0
        wallet_transaction_type = None
        description = "Ожидание подтверждения банковского платежа"
    else:
        raise HTTPException(409, "Неизвестный способ оплаты заказа")
    wallet = get_locked_wallet(db, driver.id)
    if wallet_transaction_type is not None:
        idempotency_key = f"trip:{order.id}:completed"
        if db.scalar(select(DriverWalletTransaction.id).where(
            DriverWalletTransaction.driver_user_id == driver.id,
            DriverWalletTransaction.idempotency_key == idempotency_key,
        )) is None:
            wallet.balance_kopecks += balance_change_kopecks
            wallet.updated_at = datetime.now(timezone.utc)
            db.add(DriverWalletTransaction(
                driver_user_id=driver.id, order_id=order.id,
                transaction_type=wallet_transaction_type,
                payment_method=order.payment_method,
                balance_change_kopecks=balance_change_kopecks,
                reserved_change_kopecks=0,
                balance_after_kopecks=wallet.balance_kopecks,
                reserved_after_kopecks=wallet.reserved_kopecks,
                idempotency_key=idempotency_key, description=description,
            ))
    db.add(DriverFinanceTransaction(
        driver_user_id=driver.id,
        order_id=order.id,
        city_id=order.city_id,
        branch_id=order.branch_id,
        transaction_type="completed_trip",
        payment_method=order.payment_method,
        driver_rating=rating,
        fare_kopecks=fare_kopecks,
        commission_rate_percent=commission_rate,
        commission_kopecks=commission_kopecks,
        driver_earning_kopecks=driver_earning_kopecks,
        balance_change_kopecks=balance_change_kopecks,
        description=f"Завершённая поездка №{order.public_number}",
    ))
    db.flush()
    credit_confirmed_trip(db, order)




MOSCOW_TZ = ZoneInfo("Europe/Moscow")
DAILY_PAYOUT_LIMIT_KOPECKS = 2_000_000
MINIMUM_PAYOUT_KOPECKS = 1_000

def get_moscow_payout_day(now: datetime | None = None):
    current = now or datetime.now(timezone.utc)
    local_now = current.astimezone(MOSCOW_TZ)
    local_start = datetime.combine(local_now.date(), time.min, tzinfo=MOSCOW_TZ)
    local_reset = local_start + timedelta(days=1)
    return local_start.astimezone(timezone.utc), local_reset.astimezone(timezone.utc)


def create_mock_payout_request(db: Session, *, driver_id: UUID, amount_kopecks: int,
                               payout_method_id: UUID, idempotency_key: str) -> dict:
    """Reserve atomically; the caller owns commit/rollback. No real transfers."""
    require_mock_mode()
    if amount_kopecks < MINIMUM_PAYOUT_KOPECKS or not 8 <= len(idempotency_key) <= 128:
        raise HTTPException(422, "Некорректная сумма или ключ запроса")
    wallet = get_locked_wallet(db, driver_id)
    previous = db.scalar(select(DriverPayoutRequest).where(
        DriverPayoutRequest.idempotency_key == idempotency_key))
    if previous is not None:
        if (previous.driver_user_id != driver_id or previous.amount_kopecks != amount_kopecks
                or previous.payout_method_id != payout_method_id):
            raise HTTPException(409, "Ключ запроса уже использован с другими параметрами")
        return {"id": str(previous.id), "status": previous.status,
                "amount_kopecks": previous.amount_kopecks}
    profile = db.get(DriverSettlementProfile, driver_id)
    if profile is None or profile.verification_status != "verified":
        raise HTTPException(403, "Для выплат требуется проверенный финансовый профиль")
    if profile.payment_type == "fleet_driver":
        raise HTTPException(403, "Выплаты водителям таксопарков требуют согласованной схемы расчётов")
    method = db.scalar(select(DriverPayoutMethod).where(
        DriverPayoutMethod.id == payout_method_id,
        DriverPayoutMethod.driver_user_id == driver_id,
        DriverPayoutMethod.is_active.is_(True)))
    if method is None or method.provider != "mock":
        raise HTTPException(422, "Неподтверждённый способ выплаты")
    if amount_kopecks > wallet.balance_kopecks - wallet.reserved_kopecks:
        raise HTTPException(409, "Недостаточно доступных средств")
    day_start_utc, next_reset_utc = get_moscow_payout_day()
    used = int(db.scalar(select(func.coalesce(func.sum(DriverPayoutRequest.amount_kopecks), 0)).where(
        DriverPayoutRequest.driver_user_id == driver_id,
        DriverPayoutRequest.created_at >= day_start_utc,
        DriverPayoutRequest.created_at < next_reset_utc,
        DriverPayoutRequest.status.in_(["pending", "processing", "completed"]))) or 0)
    if used + amount_kopecks > DAILY_PAYOUT_LIMIT_KOPECKS:
        raise HTTPException(409, "Превышен дневной лимит выплат")
    request = DriverPayoutRequest(driver_user_id=driver_id, payout_method_id=method.id,
                                  amount_kopecks=amount_kopecks, status="pending",
                                  provider="mock", idempotency_key=idempotency_key)
    db.add(request)
    db.flush()
    wallet.reserved_kopecks += amount_kopecks
    wallet.updated_at = datetime.now(timezone.utc)
    db.add(DriverWalletTransaction(
        driver_user_id=driver_id, transaction_type="payout_reserve",
        balance_change_kopecks=0, reserved_change_kopecks=amount_kopecks,
        balance_after_kopecks=wallet.balance_kopecks,
        reserved_after_kopecks=wallet.reserved_kopecks,
        idempotency_key=f"payout:{request.id}:reserve",
        description="Тестовая заявка на вывод средств",
    ))
    db.flush()
    return {"id": str(request.id), "status": "pending", "amount_kopecks": amount_kopecks}
