"""Wallet unit/contract tests; do not require bank keys, webhooks or jose."""
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import organization_models  # ensures registered FK metadata
from app.database import Base
from app.config import settings
from app.models import (
    City, User, DriverProfile, DriverWallet,
    DriverWalletTransaction, DriverPayoutMethod, DriverPayoutRequest,
    DriverSettlementProfile, Order, TripPaymentConfirmation,
)
from app.wallet_service import (record_verified_electronic_payment, settle_demo_payout,
    create_completed_trip_finance, create_mock_payout_request, get_driver_commission_rate)


@pytest.fixture
def scene(monkeypatch):
    monkeypatch.setattr(settings, "environment", "development")
    monkeypatch.setattr(settings, "wallet_provider", "mock")
    monkeypatch.setattr(settings, "wallet_commission_percent", 10)
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine, autoflush=False) as db:
        city = City(code='m', name='Москва'); user = User(username='test-driver')
        db.add_all([city, user]); db.flush()
        profile = DriverProfile(user_id=user.id, city_id=city.id, rating=Decimal('5.00'))
        db.add(profile); db.flush()
        order = Order(id=uuid4(), city_id=city.id, driver_user_id=user.id,
                      public_number='VEXA-TEST-PAYMENT', customer_name='Test', customer_phone='79990000000',
                      pickup_address='A', destination_address='B', payment_method='card',
                      price_kopecks=100000, status='in_progress', idempotency_key='wallet-test-1')
        db.add(order); db.commit()
        yield db, user, profile, order
    engine.dispose()


def finish_trip(db, user, profile, order):
    order.status = 'completed'
    create_completed_trip_finance(db, order, user, profile)
    db.commit()


def test_wallet_created_automatically(scene):
    db, user, *_ = scene
    wallet = db.get(DriverWallet, user.id)
    assert wallet is not None and wallet.balance_kopecks == 0 and wallet.reserved_kopecks == 0


def test_card_waits_for_bank_confirm_and_deduplicates(scene):
    db, user, profile, order = scene
    finish_trip(db, user, profile, order)
    assert db.get(DriverWallet, user.id).balance_kopecks == 0
    record_verified_electronic_payment(db, order_id=order.id, provider='mock',
                                       provider_payment_id='unique-1', amount_kopecks=100000)
    db.commit()
    assert db.get(DriverWallet, user.id).balance_kopecks == 90000
    assert record_verified_electronic_payment(db, order_id=order.id, provider='mock',
                                             provider_payment_id='unique-1', amount_kopecks=100000) is False
    db.commit()
    assert db.get(DriverWallet, user.id).balance_kopecks == 90000
    assert db.scalar(select(func.count(DriverWalletTransaction.id))) == 1
    with pytest.raises(HTTPException) as err:
        record_verified_electronic_payment(db, order_id=order.id, provider='mock',
                                           provider_payment_id='different', amount_kopecks=100000)
    assert err.value.status_code == 409
    with pytest.raises(HTTPException):
        record_verified_electronic_payment(db, order_id=order.id, provider='mock',
                                           provider_payment_id='unique-1', amount_kopecks=50000)


def test_bank_can_confirm_before_trip_completed(scene):
    db, user, profile, order = scene
    record_verified_electronic_payment(db, order_id=order.id, provider='mock',
                                       provider_payment_id='prepay-1', amount_kopecks=100000)
    db.commit()
    assert db.get(DriverWallet, user.id).balance_kopecks == 0
    finish_trip(db, user, profile, order)
    assert db.get(DriverWallet, user.id).balance_kopecks == 90000


def test_mock_payout_reservation_and_failure_release(scene):
    db, user, profile, order = scene
    finish_trip(db, user, profile, order)
    record_verified_electronic_payment(db, order_id=order.id, provider='mock',
                                       provider_payment_id='payout-payment-1', amount_kopecks=100000)
    settlement = DriverSettlementProfile(driver_user_id=user.id, payment_type='self_employed',
                                        verification_status='verified')
    method = DriverPayoutMethod(driver_user_id=user.id, method_type='card', provider='mock',
                                provider_method_id='mock-123', masked_details='•••• 0000')
    db.add_all([settlement, method]);db.commit()
    def make_request(key):
        result = create_mock_payout_request(db, driver_id=user.id, amount_kopecks=50000,
                                            payout_method_id=method.id, idempotency_key=key)
        db.commit()
        return result
    response = make_request('test-payout-unique')
    assert response['status'] == 'pending'
    assert make_request('test-payout-unique')['id'] == response['id']
    assert db.get(DriverWallet, user.id).reserved_kopecks == 50000
    with pytest.raises(HTTPException) as err:
        make_request('different-key-1')
    assert err.value.status_code == 409
    db.rollback()
    settle_demo_payout(db, UUID(response['id']), succeeded=False)
    db.commit()
    wallet = db.get(DriverWallet,user.id)
    assert wallet.reserved_kopecks == 0 and wallet.balance_kopecks == 90000
    assert db.get(DriverPayoutRequest,UUID(response['id'])).status == 'failed'


def test_mock_payout_succeeds_only_once(scene):
    db, user, *_ = scene
    wallet = db.get(DriverWallet, user.id)
    method = DriverPayoutMethod(driver_user_id=user.id, method_type='card', provider='mock',
                               provider_method_id='mock-456', masked_details='•••• 0000')
    db.add(method);db.flush()
    wallet.balance_kopecks=90000;wallet.reserved_kopecks=50000
    request = DriverPayoutRequest(driver_user_id=user.id, payout_method_id=method.id,
                                  amount_kopecks=50000,status='pending',provider='mock',idempotency_key='payout-unique-2')
    db.add(request);db.commit()
    settle_demo_payout(db,request.id,succeeded=True)
    db.commit()
    settle_demo_payout(db,request.id,succeeded=True)
    db.commit()
    wallet=db.get(DriverWallet,user.id)
    assert wallet.balance_kopecks == 40000 and wallet.reserved_kopecks == 0
    assert db.scalar(select(func.count(DriverWalletTransaction.id))) == 1


def test_commission_is_default_ten_percent_even_for_high_rating(monkeypatch):
    monkeypatch.setattr(settings, "wallet_commission_percent", 10)
    assert get_driver_commission_rate(Decimal('5.00')) == Decimal('10')
    assert get_driver_commission_rate(Decimal('3.00')) == Decimal('10')


def test_cash_trip_records_commission_debt_but_not_electronic_credit(scene):
    db,user,profile,order = scene
    order.payment_method='cash'
    finish_trip(db,user,profile,order)
    wallet=db.get(DriverWallet,user.id)
    assert wallet.balance_kopecks == -10000
    assert db.scalar(select(func.count(TripPaymentConfirmation.order_id))) == 0
    with pytest.raises(HTTPException) as err:
        record_verified_electronic_payment(db,order_id=order.id,provider='mock',
                                           provider_payment_id='invalid-cash',amount_kopecks=100000)
    assert err.value.status_code == 409
