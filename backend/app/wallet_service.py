"""VEXA accounting wallet. No real funds are held by this module.

Only a trusted payment adapter may invoke record_verified_electronic_payment.
The demo CLI deliberately has NO HTTP endpoint and is disabled in production.
"""
from datetime import datetime, timezone
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import (
    DriverProfile, DriverWallet, DriverWalletTransaction,
    DriverFinanceTransaction, DriverPayoutRequest, Order,
    TripPaymentConfirmation,
)


def get_locked_wallet(db: Session, driver_id: UUID) -> DriverWallet:
    wallet = db.scalar(select(DriverWallet).where(DriverWallet.driver_user_id == driver_id).with_for_update())
    if wallet is None:
        profile = db.get(DriverProfile, driver_id)
        if profile is None:
            raise HTTPException(404, "Водитель не найден")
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
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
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


def settle_demo_payout(db: Session, payout_id: UUID, *, succeeded: bool) -> None:
    """Trusted mock worker only. A real bank adapter must verify final status."""
    request = db.scalar(select(DriverPayoutRequest).where(DriverPayoutRequest.id == payout_id).with_for_update())
    if request is None:
        raise HTTPException(404, "Выплата не найдена")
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
