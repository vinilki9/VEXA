"""Local simulation glue to the existing wallet journal. Caller owns transaction.

Not a generic live-bank worker: local in-memory adapter only, no public routes.
If a payout becomes unknown, leave the reserve intact and never resubmit it.
"""
from datetime import datetime, timezone
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DriverPayoutMethod, DriverPayoutRequest
from app.mock_payment_provider import MockPaymentProvider
from app.wallet_service import (record_verified_electronic_payment, require_mock_mode,
                                settle_demo_payout)


async def accept_mock_callback(db: Session, adapter: MockPaymentProvider,
                               body: bytes, headers: dict[str, str]) -> bool:
    require_mock_mode()
    if type(adapter) is not MockPaymentProvider:
        raise TypeError('Only local mock adapter is supported')
    event = await adapter.verify_callback(body, headers)
    return record_verified_electronic_payment(db, order_id=event.order_id,
        provider=event.provider, provider_payment_id=event.provider_payment_id,
        amount_kopecks=event.amount_kopecks)


async def advance_mock_payout(db: Session, adapter: MockPaymentProvider,
                              payout_id: UUID) -> str:
    require_mock_mode()
    if type(adapter) is not MockPaymentProvider:
        raise TypeError('Only local mock adapter is supported')
    db.flush()
    request = db.scalar(select(DriverPayoutRequest).where(DriverPayoutRequest.id == payout_id)
                        .with_for_update().execution_options(populate_existing=True))
    if request is None or request.provider != 'mock':
        raise HTTPException(404, 'Тестовая выплата не найдена')
    if request.status in {'completed', 'failed', 'rejected'}:
        return request.status
    if request.status == 'pending':
        method = db.get(DriverPayoutMethod, request.payout_method_id)
        if method is None or method.provider != 'mock' or method.driver_user_id != request.driver_user_id or not method.is_active:
            raise HTTPException(409, 'Некорректные тестовые реквизиты')
        result = await adapter.create_payout(payout_id=request.id,
                    recipient_token=method.provider_method_id, amount_kopecks=request.amount_kopecks)
        if result.external_id != f'demo-{request.id}':
            raise HTTPException(409, 'Неверный идентификатор тестовой выплаты')
        request.provider_payout_id = result.external_id
        request.status = 'processing'
        request.processed_at = datetime.now(timezone.utc)
        db.flush()
    elif request.status != 'processing':
        raise HTTPException(409, 'Некорректный статус тестовой выплаты')
    if not request.provider_payout_id or request.provider_payout_id != f'demo-{request.id}':
        return 'unknown'
    result = await adapter.get_payout(request.provider_payout_id)
    if result.status in {'completed', 'failed'}:
        settle_demo_payout(db, request.id, succeeded=result.status == 'completed')
        db.flush()
    return result.status
