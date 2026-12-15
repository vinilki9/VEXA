"""Catalogue, explicit admissions, city isolation and dispatch regression (SQLite)."""
from uuid import uuid4
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from app.models import Tariff, City, User, VehicleTariffApproval
from app.vehicle_catalog import catalog, vehicle_details, vehicle_matches_order, review_vehicle, set_policy
from app.driver_application_service import create_application, review_application
from app.dispatch_order_api import get_available_driver_candidates, create_next_driver_offer
from app.driver_api import accept_driver_order_offer
from test_automatic_dispatch import state, make_driver, make_order, offers


def tariff_for(db, city, code='comfort', required=True):
    row=Tariff(city_id=city.id,code=code,name=code,vehicle_class=code,vehicle_approval_required=required)
    db.add(row);db.commit();return row


def test_catalog_is_reference_not_automatic_approval():
    c=catalog(); assert not c['complete'] and c['reference_city']=='Москва'
    assert c['main_table_complete'] and len(c['items'])==397
    assert len({(x['make'],x['model']) for x in c['items']})==397
    assert next(x for x in c['items'] if (x['make'],x['model'])==('Toyota','Camry'))['reference_min_year']['comfort_plus']==2022
    assert vehicle_details('  X ',' custom ',2020)==('X','custom',2020)
    for details in [('X',None,2020),('X','Y',1800),('X','Y',True),('X','Y',3000)]:
        with pytest.raises(HTTPException): vehicle_details(*details)


def test_policy_activation_and_review(state):
    db,city,branch,actor=state
    driver,_,car=make_driver(db,city,branch)
    order=make_order(db,city,branch,actor,status='accepted')
    tariff=tariff_for(db,city,required=False)
    order.tariff_id=tariff.id; db.commit()
    assert vehicle_matches_order(db,order,car)
    set_policy(db,tariff.id,actor.id,True,'test activation');db.commit()
    assert not vehicle_matches_order(db,order,car)
    assert get_available_driver_candidates(db,order)==[]
    review_vehicle(db,car.id,tariff.id,actor.id,True,'checked fixture',2020);db.commit()
    assert vehicle_matches_order(db,order,car)
    assert get_available_driver_candidates(db,order)[0][-1].id==car.id
    car.manufacture_year=2021;db.commit();assert not vehicle_matches_order(db,order,car)
    review_vehicle(db,car.id,tariff.id,actor.id,True,'checked again',2021);db.commit()
    assert vehicle_matches_order(db,order,car)
    tariff.vehicle_class='business';db.commit();assert not vehicle_matches_order(db,order,car)
    review_vehicle(db,car.id,tariff.id,actor.id,False,'revoked fixture');db.commit()
    assert not vehicle_matches_order(db,order,car)


def test_cross_city_grant_denied(state):
    db,city,branch,actor=state
    _,_,car=make_driver(db,city,branch)
    other=City(code='other-'+str(uuid4()),name='Other');db.add(other);db.commit()
    t=tariff_for(db,other)
    with pytest.raises(HTTPException) as e: review_vehicle(db,car.id,t.id,actor.id,True,'test attempt',2020)
    assert e.value.status_code==404
    assert db.get(VehicleTariffApproval,(car.id,t.id)) is None


def test_application_carries_details_and_old_client_preserves(state):
    db,city,branch,actor=state
    applicant=User(username='applicant-'+str(uuid4()));db.add(applicant);db.commit()
    row=create_application(db,applicant.id,city.id,'Applicant','self_employed','Toyota','Camry',2022)
    assert row.vehicle_year==2022
    assert create_application(db,applicant.id,city.id,'Applicant','self_employed').vehicle_model=='Camry'
    with pytest.raises(HTTPException): create_application(db,applicant.id,city.id,'Applicant','self_employed','Kia','Rio',2018)
    review_application(db,applicant.id,actor.id,'needs_info','Please update')
    row=create_application(db,applicant.id,city.id,'Applicant','self_employed','Kia','Rio',2018)
    assert row.vehicle_model=='Rio' and row.status=='new'


def test_revoke_after_offer_blocks_acceptance(state):
    db,city,branch,actor=state
    d,_,car=make_driver(db,city,branch)
    t=tariff_for(db,city)
    o=make_order(db,city,branch,actor,status='accepted');o.tariff_id=t.id;db.commit()
    review_vehicle(db,car.id,t.id,actor.id,True,'test approval',2020);db.commit()
    create_next_driver_offer(db,o)
    offer=offers(db,o)[0]
    review_vehicle(db,car.id,t.id,actor.id,False,'test revocation');db.commit()
    result=accept_driver_order_offer(offer.id,driver=d,db=db)
    assert not result['success'] and result['reason_code']=='VEHICLE_TARIFF_BLOCKED'


def test_migration_adds_and_removes_without_granting():
    from sqlalchemy import create_engine, text, inspect
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from importlib import import_module
    engine=create_engine('sqlite://')
    migration=import_module('migrations.versions.0035_vehicle_catalog')
    with engine.begin() as conn:
        for table in ('vehicles','tariffs','users','driver_join_applications'):
            conn.execute(text(f'CREATE TABLE {table} (id VARCHAR(32) PRIMARY KEY)'))
        conn.execute(text("INSERT INTO tariffs VALUES ('old')"))
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            assert conn.execute(text('SELECT vehicle_approval_required FROM tariffs')).scalar()==0
            assert conn.execute(text('SELECT COUNT(*) FROM vehicle_tariff_approvals')).scalar()==0
            assert 'vehicle_year' in [x['name'] for x in inspect(conn).get_columns('driver_join_applications')]
            migration.downgrade()
        assert 'vehicle_tariff_approvals' not in inspect(conn).get_table_names()
    engine.dispose()


def test_manual_assignment_blocked_before_legal_or_order_mutations(state):
    from app.dispatch_order_api import save_driver_assignment
    db,city,branch,actor=state
    _,profile,car=make_driver(db,city,branch)
    t=tariff_for(db,city)
    order=make_order(db,city,branch,actor,status='accepted');order.tariff_id=t.id;db.commit()
    with pytest.raises(HTTPException) as e: save_driver_assignment(db,order,profile,car,actor,city)
    assert e.value.status_code==409 and order.driver_user_id is None


def test_admin_creation_and_inactive_guard(state):
    from app.vehicle_catalog_api import create_vehicle, NewVehicle, activate, ActiveInput
    db,city,branch,actor=state
    d,_,_=make_driver(db,city,branch)
    v=create_vehicle(NewVehicle(driver_id=d.id,make='Test',model='New',manufacture_year=2020,color='Белый',license_plate='X123AA77',reason='Checked request'),admin=actor,db=db)
    assert not v['active'] and v['license_plate']=='Х123АА77'
    from uuid import UUID
    with pytest.raises(HTTPException) as e: activate(UUID(v['id']),ActiveInput(active=True,reason='test activation'),admin=actor,db=db)
    assert e.value.status_code==409
