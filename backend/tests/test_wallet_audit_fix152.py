"""Read-only per-operation audit on isolated SQLite, no authentication or bank stubs."""
from decimal import Decimal
from uuid import uuid4
import pytest
from sqlalchemy import select, event
from sqlalchemy.dialects import postgresql
from app.models import (City, Branch, User, DriverProfile, DriverFinanceTransaction,
                        DriverWalletTransaction, DriverPayoutRequest, DriverPayoutMethod)
from app.wallet_reconcile import reconcile, audit_exit_code, CRITICAL_COUNTERS, _uuid_text
from app.wallet_service import settle_demo_payout, create_mock_payout_request
import test_wallet_fix103 as fixtures


@pytest.fixture
def scene(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, 'wallet_commission_percent', 10)
    case = fixtures.WalletTests()
    case.setUp()
    try:
        yield case
    finally:
        case.doCleanups()


def clean(case):
    case.db.flush()
    report = reconcile(case.db)
    assert {k:v for k,v in report.items() if k in CRITICAL_COUNTERS and v} == {}
    assert audit_exit_code(report, 'mock') == 0
    return report


def finance(case, ride):
    return case.db.scalar(select(DriverFinanceTransaction).where(DriverFinanceTransaction.order_id == ride.id))


def entries(case, kind):
    return case.db.scalars(select(DriverWalletTransaction).where(DriverWalletTransaction.transaction_type == kind)).all()


def second_driver(case):
    user = User(username=str(uuid4()))
    case.db.add(user); case.db.flush()
    case.db.add(DriverProfile(user_id=user.id, city_id=case.city.id)); case.db.flush()
    return user


def funded(case):
    ride = case.ride(); case.complete(ride); case.confirm(ride)
    return ride


@pytest.mark.parametrize('final',[None,True,False])
def test_valid_cash_card_payout(scene, final):
    funded(scene)
    scene.complete(scene.ride(method='cash',amount=10005)) # half-up: 1001 kopecks
    p = scene.reserve(30000)
    if final is not None:
        settle_demo_payout(scene.db,p.id,succeeded=final)
    clean(scene)


def test_balanced_cash_corruption(scene):
    for _ in range(2): scene.complete(scene.ride(method='cash'))
    a,b = entries(scene,'commission_debit')
    a.balance_change_kopecks += 1; b.balance_change_kopecks -= 1
    scene.db.flush(); report = reconcile(scene.db)
    assert report['balance_ledger_mismatches'] == 0
    assert report['cash_finance_without_valid_debit'] == 2
    assert report['invalid_commission_debits'] == 2
    assert audit_exit_code(report,'mock') == 1


def test_missing_finance_and_wrong_driver(scene):
    scene.ride(method='cash')
    ride = scene.ride(method='cash'); scene.complete(ride)
    finance(scene,ride).driver_user_id = second_driver(scene).id
    scene.db.flush(); report = reconcile(scene.db)
    assert report['completed_orders_without_finance'] == 1
    assert report['finance_order_mismatches'] == 1


def test_historical_branch_and_rate(scene,monkeypatch):
    from app.config import settings
    branch = Branch(city_id=scene.city.id,name='other'); scene.db.add(branch);scene.db.flush()
    ride=scene.ride(method='cash');scene.complete(ride)
    scene.profile.branch_id=branch.id
    monkeypatch.setattr(settings,'wallet_commission_percent',15)
    clean(scene)
    finance(scene,ride).branch_id=branch.id
    scene.db.flush(); assert reconcile(scene.db)['finance_order_mismatches'] == 1


def test_wrong_commission_even_when_sum_balanced(scene):
    ride=scene.ride(method='cash');scene.complete(ride)
    f=finance(scene,ride);f.commission_kopecks+=1;f.driver_earning_kopecks-=1
    scene.db.flush(); assert reconcile(scene.db)['finance_arithmetic_mismatches']==1


def test_fractional_historical_rate_half_up(scene):
    ride=scene.ride(method='cash',amount=10000);scene.complete(ride)
    f=finance(scene,ride);f.commission_rate_percent=Decimal('10.01')
    f.commission_kopecks=1001;f.driver_earning_kopecks=8999;f.balance_change_kopecks=-1001
    tx=entries(scene,'commission_debit')[0];tx.balance_change_kopecks=-1001;tx.balance_after_kopecks=-1001
    scene.wallet.balance_kopecks=-1001
    clean(scene)


def test_credit_metadata(scene):
    funded(scene);tx=entries(scene,'electronic_earning_credit')[0]
    tx.payment_method='cash';scene.db.flush();report=reconcile(scene.db)
    assert report['balance_ledger_mismatches']==0
    assert report['invalid_credit_metadata']==1


def test_confirmation_without_credit_is_critical(scene):
    ride=scene.ride(status='in_progress');scene.confirm(ride)
    ride.price_kopecks=200000;scene.complete(ride)
    report=reconcile(scene.db)
    assert report['confirmed_completed_awaiting_credit']==1
    assert audit_exit_code(report,'mock')==1


def test_no_confirmation_is_not_an_error(scene):
    ride=scene.ride();scene.complete(ride);clean(scene)


def test_two_reservations_compensating_errors(scene):
    funded(scene);first=scene.reserve(20000)
    create_mock_payout_request(scene.db,driver_id=scene.user.id,amount_kopecks=20000,
        payout_method_id=scene.method.id,idempotency_key=str(uuid4()))
    a,b=entries(scene,'payout_reserve');a.reserved_change_kopecks+=1;b.reserved_change_kopecks-=1
    scene.db.flush();r=reconcile(scene.db)
    assert r['reserve_ledger_mismatches']==r['reserve_request_mismatches']==0
    assert r['payout_reserve_entry_mismatches']==2


def test_payout_wrong_owner(scene):
    funded(scene);p=scene.reserve(20000);other=second_driver(scene)
    scene.method.driver_user_id=other.id;scene.db.flush()
    assert reconcile(scene.db)['payout_method_mismatches']==1


def test_payout_wrong_final_status(scene):
    funded(scene);p=scene.reserve(20000);settle_demo_payout(scene.db,p.id,succeeded=True)
    scene.db.flush();p.status='failed';scene.db.flush();r=reconcile(scene.db)
    assert r['balance_ledger_mismatches']==r['reserve_ledger_mismatches']==r['reserve_request_mismatches']==0
    assert r['payout_settlement_entry_mismatches']==1


def test_orphan_entry(scene):
    funded(scene);p=scene.reserve(20000)
    tx=entries(scene,'payout_reserve')[0];tx.idempotency_key=f'payout:{uuid4()}:reserve'
    scene.db.flush();r=reconcile(scene.db)
    assert r['orphan_payout_entries']==r['payout_reserve_entry_mismatches']==1


def test_audit_no_writes_or_autoflush(scene):
    funded(scene);scene.db.commit()
    scene.db.autoflush=True;scene.wallet.balance_kopecks+=1
    statements=[]
    def capture(conn,cursor,statement,parameters,context,executemany): statements.append(statement)
    event.listen(scene.engine,'before_cursor_execute',capture)
    try: r=reconcile(scene.db)
    finally: event.remove(scene.engine,'before_cursor_execute',capture)
    assert r['balance_ledger_mismatches']==0
    assert statements and all(s.lstrip().upper().startswith('SELECT') for s in statements)
    assert scene.wallet in scene.db.dirty


def test_no_mock_data_in_disabled_mode(scene):
    funded(scene);r=clean(scene)
    assert audit_exit_code(r,'disabled')==1


def test_postgres_uuid_expression_compiles():
    sql=str(select(_uuid_text(DriverPayoutRequest.id)).compile(dialect=postgresql.dialect()))
    assert '||' in sql and 'substr' in sql and 'CAST' in sql
