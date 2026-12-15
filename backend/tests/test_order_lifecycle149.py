"""Run actual endpoint bodies + accounting against SQLite; auth token parsing is out of scope."""
import ast
import runpy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import HTTPException
from sqlalchemy import Uuid, bindparam, create_engine, func, select, text
from sqlalchemy.orm import Session
from app import organization_models  # register FK tables
from app.database import Base
from app.config import settings
from app.driver_order_offer_models import DriverOrderOffer
from app.models import (Branch, City, DispatcherProfile, DriverFinanceTransaction,
                        DriverProfile, DriverWallet, DriverWalletTransaction, Order,
                        OrderStatusHistory, User, Vehicle)
from app.wallet_service import create_completed_trip_finance, record_verified_electronic_payment

ROOT = Path(__file__).resolve().parents[1]


def load_handlers():
    ns = dict(globals(), Depends=lambda x: None, get_db=lambda: None,
              get_current_dispatcher=lambda: None, get_current_driver=lambda: None,
              get_current_passenger=lambda: None, DriverOrderStatusRequest=SimpleNamespace,
              order_to_response=lambda o, c: {'status': o.status},
              driver_order_response=lambda o, v: {'status': o.status})
    for file, names, constants in [
        ('security.py', {'dispatch_scope_profile'}, set()),
        ('main.py', {'get_dispatcher_profile', 'ensure_dispatcher_can_access_order',
                     'update_order_status', 'cancel_passenger_order'}, {'ORDER_STATUSES'}),
        ('driver_api.py', {'get_driver_profile', 'update_driver_order_status'}, {'DRIVER_ORDER_STATUS_TRANSITIONS'}),
    ]:
        path = ROOT / 'app' / file
        nodes = []
        for n in ast.parse(path.read_text()).body:
            if isinstance(n, ast.FunctionDef) and n.name in names:
                n.decorator_list = []
                nodes.append(n)
            elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in constants for t in n.targets):
                nodes.append(n)
        exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), str(path), 'exec'), ns)
    return ns


@pytest.fixture
def ctx(monkeypatch):
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            runpy.run_path(str(ROOT/'migrations/versions/0029_passenger_shared_pickup_location.py'))['upgrade']()
    monkeypatch.setattr(settings, 'environment', 'development')
    monkeypatch.setattr(settings, 'wallet_provider', 'mock')
    monkeypatch.setattr(settings, 'wallet_commission_percent', 10)
    with Session(engine, autoflush=False) as db:
        city = City(code='test', name='Test')
        driver, passenger, support, outsider = [User(username=x) for x in ('driver','passenger','support','outsider')]
        db.add_all([city,driver,passenger,support,outsider]); db.flush()
        branch = Branch(city_id=city.id, name='A')
        other_branch = Branch(city_id=city.id, name='B')
        db.add_all([branch,other_branch]); db.flush()
        db.add_all([DriverProfile(user_id=driver.id, city_id=city.id, branch_id=branch.id),
                    DispatcherProfile(user_id=support.id, role='dispatcher', branch_id=branch.id),
                    DispatcherProfile(user_id=outsider.id, role='dispatcher', branch_id=other_branch.id)])
        db.commit()
        yield SimpleNamespace(db=db, city=city, branch=branch, driver=driver, passenger=passenger,
                              support=support, outsider=outsider, ns=load_handlers())
    engine.dispose()


def order(c, status='in_progress', method='cash', price=100000, assigned=True):
    o = Order(city_id=c.city.id, branch_id=c.branch.id, driver_user_id=c.driver.id if assigned else None,
              passenger_user_id=c.passenger.id, public_number=str(uuid4()), idempotency_key=str(uuid4()),
              customer_name='Test',customer_phone='000',pickup_address='A',destination_address='B',
              status=status,payment_method=method,price_kopecks=price)
    c.db.add(o); c.db.commit(); return o


def patch(c,o,status,actor=None):
    return c.ns['update_order_status'](o.id,status,dispatcher=actor or c.support,db=c.db)


def driver_post(c,o,status):
    return c.ns['update_driver_order_status'](o.id,SimpleNamespace(status=status),driver=c.driver,db=c.db)


def count(c,model,o):
    return c.db.scalar(select(func.count()).select_from(model).where(model.order_id==o.id))


def location(c,o):
    c.db.execute(text('INSERT INTO passenger_order_locations (order_id,passenger_user_id,driver_user_id,latitude,longitude,updated_at) VALUES (:o,:p,:d,1,1,:t)'),
                 dict(o=o.id.hex,p=c.passenger.id.hex,d=c.driver.id.hex,t=datetime.now(timezone.utc))); c.db.commit()


def location_count(c,o):
    return c.db.scalar(text('SELECT count(*) FROM passenger_order_locations WHERE order_id=:o'),dict(o=o.id.hex))


@pytest.mark.parametrize('first',['support','driver'])
@pytest.mark.parametrize('method',['cash','driver_transfer','card','sbp'])
def test_completion_cross_actor_retry(ctx, first, method):
    c=ctx; o=order(c,method=method); location(c,o)
    if first=='support':
        patch(c,o,'completed'); driver_post(c,o,'completed')
    else:
        driver_post(c,o,'completed'); patch(c,o,'completed')
    patch(c,o,'completed')
    assert o.status=='completed' and location_count(c,o)==0
    assert count(c,OrderStatusHistory,o)==count(c,DriverFinanceTransaction,o)==1
    wallet=c.db.get(DriverWallet,c.driver.id)
    assert wallet.balance_kopecks==(-10000 if method in ('cash','driver_transfer') else 0)
    assert count(c,DriverWalletTransaction,o)==(1 if method in ('cash','driver_transfer') else 0)


@pytest.mark.parametrize('before',[True,False])
def test_confirmed_electronic_payment(ctx,before):
    c=ctx; o=order(c,method='card')
    def confirm():
        record_verified_electronic_payment(c.db,order_id=o.id,provider='mock',provider_payment_id='one',amount_kopecks=100000)
        c.db.commit()
    if before: confirm()
    patch(c,o,'completed'); confirm(); confirm(); driver_post(c,o,'completed')
    assert c.db.get(DriverWallet,c.driver.id).balance_kopecks==90000
    assert count(c,DriverFinanceTransaction,o)==count(c,DriverWalletTransaction,o)==1


def test_cancel_pending_offer_and_location(ctx):
    c=ctx; o=order(c,status='accepted',assigned=False); location(c,o)
    offer=DriverOrderOffer(order_id=o.id,driver_user_id=c.driver.id,vehicle_id=uuid4(),status='pending',attempt_number=1,response_timeout_seconds=13,expires_at=datetime.now(timezone.utc)+timedelta(seconds=13))
    c.db.add(offer); c.db.commit()
    patch(c,o,'cancelled'); patch(c,o,'cancelled')
    c.ns['cancel_passenger_order'](o.id,passenger=c.passenger,db=c.db)
    assert offer.status=='cancelled' and offer.responded_at is not None
    assert location_count(c,o)==0 and count(c,OrderStatusHistory,o)==1
    assert count(c,DriverFinanceTransaction,o)==0


@pytest.mark.parametrize('case',['foreign_branch','skip','missing_driver','missing_fare'])
def test_rejected_transition_is_atomic(ctx,case):
    c=ctx; o=order(c,status='assigned' if case=='skip' else 'in_progress',assigned=case!='missing_driver',price=None if case=='missing_fare' else 100000)
    location(c,o); initial=o.status
    with pytest.raises(HTTPException) as exc:
        patch(c,o,'completed',actor=c.outsider if case=='foreign_branch' else None)
    assert exc.value.status_code==(404 if case=='foreign_branch' else 409)
    assert o.status==initial and location_count(c,o)==1
    assert count(c,OrderStatusHistory,o)==count(c,DriverFinanceTransaction,o)==0


def test_wallet_failure_rolls_back_even_after_flush(ctx):
    c=ctx; o=order(c); location(c,o)
    def fail(**kw):
        create_completed_trip_finance(**kw)
        kw['db'].flush()
        raise RuntimeError('simulated failure after ledger write')
    c.ns['create_completed_trip_finance']=fail
    with pytest.raises(RuntimeError): patch(c,o,'completed')
    assert o.status=='in_progress' and location_count(c,o)==1
    assert count(c,OrderStatusHistory,o)==count(c,DriverFinanceTransaction,o)==count(c,DriverWalletTransaction,o)==0
    assert c.db.get(DriverWallet,c.driver.id).balance_kopecks==0


def test_mixed_actor_lifecycle(ctx):
    c=ctx; o=order(c,status='assigned'); location(c,o)
    driver_post(c,o,'arrived'); patch(c,o,'arrived')
    patch(c,o,'in_progress'); driver_post(c,o,'in_progress')
    driver_post(c,o,'completed'); patch(c,o,'completed')
    events=c.db.scalars(select(OrderStatusHistory).where(OrderStatusHistory.order_id==o.id)).all()
    assert {(e.old_status,e.new_status) for e in events}=={('assigned','arrived'),('arrived','in_progress'),('in_progress','completed')}
    assert len(events)==3 and count(c,DriverFinanceTransaction,o)==1 and location_count(c,o)==0


def test_locked_status_refreshes_cached_identity(ctx):
    c=ctx; o=order(c,status='assigned'); oid=o.id
    # SQLAlchemy identity stays cached in the first session until a locked
    # fresh read. SQLite demonstrates refresh semantics, not row locking.
    with Session(c.db.bind) as other:
        other.get(Order,oid).status='cancelled'; other.commit()
    assert o.status=='assigned'
    with pytest.raises(HTTPException) as exc: patch(c,o,'arrived')
    assert exc.value.status_code==409 and o.status=='cancelled'
    assert count(c,OrderStatusHistory,o)==0
