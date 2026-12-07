"""Wallet unit/contract tests; do not require bank keys, webhooks or jose."""
import ast
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import organization_models  # ensures registered FK metadata
from app.database import Base
from app.models import (
    City, User, DriverProfile, DriverFinanceTransaction, DriverWallet,
    DriverWalletTransaction, DriverPayoutMethod, DriverPayoutRequest,
    DriverSettlementProfile, Order, TripPaymentConfirmation,
)
from app.wallet_service import record_verified_electronic_payment, settle_demo_payout, get_locked_wallet, credit_confirmed_trip

API_PATH = Path(__file__).resolve().parents[1] / 'app' / 'driver_api.py'


def load_function(name, namespace):
    tree = ast.parse(API_PATH.read_text(encoding='utf-8'))
    func = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    func.decorator_list = []
    code = compile(ast.fix_missing_locations(ast.Module(body=[func], type_ignores=[])), str(API_PATH), 'exec')
    exec(code, namespace)
    return namespace[name]


@pytest.fixture
def scene():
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
    env = dict(User=User, Session=Session, Order=Order, DriverProfile=DriverProfile,
               DriverFinanceTransaction=DriverFinanceTransaction, DriverWalletTransaction=DriverWalletTransaction,
               select=select, Decimal=Decimal, ROUND_HALF_UP=ROUND_HALF_UP,
               datetime=datetime, timezone=timezone, HTTPException=HTTPException,
               get_or_create_driver_wallet=lambda db, profile, lock=False: get_locked_wallet(db, profile.user_id),
               get_driver_commission_rate=lambda rating: Decimal('10'),
               calculate_commission=lambda fare, rate: int((Decimal(fare) * rate / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)),
               credit_confirmed_trip=credit_confirmed_trip)
    finance = load_function('create_completed_trip_finance', env)
    order.status = 'completed'
    finance(db, order, user, profile)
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
    env = dict(DriverPayoutRequest=DriverPayoutRequest, DriverWalletTransaction=DriverWalletTransaction,
               DriverPayoutMethod=DriverPayoutMethod, DriverSettlementProfile=DriverSettlementProfile,
               User=User, Session=Session, Depends=lambda x: None, BaseModel=object,
               PayoutRequestCreate=SimpleNamespace, get_current_driver=None, get_db=None,
               get_driver_profile=lambda db, driver: profile, PAYOUT_PROVIDER_ENABLED=True,
               get_locked_wallet=get_locked_wallet, select=select, func=func, HTTPException=HTTPException,
               get_moscow_payout_day=lambda: (datetime(2000, 1, 1, tzinfo=timezone.utc), datetime(2100, 1, 1, tzinfo=timezone.utc)),
               DAILY_PAYOUT_LIMIT_KOPECKS=2000000)
    make_request = load_function('create_driver_payout_request', env)
    body = SimpleNamespace(amount_kopecks=50000,payout_method_id=method.id,idempotency_key='test-payout-unique')
    response = make_request(body, driver=user, db=db)
    assert response['status'] == 'pending'
    assert make_request(body, driver=user, db=db)['id'] == response['id']
    assert db.get(DriverWallet, user.id).reserved_kopecks == 50000
    with pytest.raises(HTTPException) as err:
        make_request(SimpleNamespace(amount_kopecks=50000,payout_method_id=method.id,idempotency_key='different-key-1'), driver=user, db=db)
        make_request(SimpleNamespace(amount_kopecks=50000,payout_method_id=method.id,idempotency_key='different-key-2'), driver=user, db=db)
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


def test_commission_is_default_ten_percent_even_for_high_rating():
    env = dict(Decimal=Decimal, settings=SimpleNamespace(wallet_commission_percent=10))
    commission = load_function('get_driver_commission_rate', env)
    assert commission(Decimal('5.00')) == Decimal('10')
    assert commission(Decimal('3.00')) == Decimal('10')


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
