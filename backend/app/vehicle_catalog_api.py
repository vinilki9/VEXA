"""Public vehicle reference and authenticated platform-admin fleet management."""
from uuid import UUID
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, StrictInt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import City, DriverProfile, Tariff, User, Vehicle
from app.organization_access_models import AuditLog
from app.platform_admin_auth import get_current_platform_admin
from app.vehicle_reference import assess_reference, reference_catalog
from app.vehicle_catalog import catalog, review_vehicle, set_policy, vehicle_details, vehicle_tariffs

router = APIRouter(tags=['VEXA Vehicles'])
BASE = '/api/v1/platform-admin/vehicle-catalog'

@router.get('/api/v1/vehicle-catalog')
def public_catalog(scope: Literal['moscow','russia'] = 'russia', city_id: UUID | None = None, db: Session = Depends(get_db)):
    return reference_catalog(resolve_scope(db, city_id, scope))

def resolve_scope(db, city_id, scope):
    if city_id is None: return scope
    city = db.get(City, city_id)
    if city is None: raise HTTPException(404, 'Город не найден')
    return city.vehicle_catalog_scope

@router.get('/api/v1/vehicle-catalog/check')
def check_reference(make: str = Query(..., min_length=1, max_length=80),
                    model: str = Query(..., min_length=1, max_length=80), year: int = Query(..., ge=1900), scope: Literal['moscow','russia'] = 'russia',
                    city_id: UUID | None = None, db: Session = Depends(get_db)):
    make, model, year = vehicle_details(make, model, year)
    return assess_reference(make, model, year, resolve_scope(db, city_id, scope))

class Review(BaseModel):
    tariff_id: UUID
    approved: bool
    reason: str = Field(min_length=5,max_length=500)
    manufacture_year: StrictInt | None = None

class Policy(BaseModel):
    required: bool
    reason: str = Field(min_length=5,max_length=500)

class NewVehicle(BaseModel):
    driver_id: UUID
    make: str = Field(min_length=1,max_length=80)
    model: str = Field(min_length=1,max_length=80)
    manufacture_year: StrictInt
    color: str = Field(min_length=1,max_length=50)
    license_plate: str = Field(min_length=1,max_length=20)
    reason: str = Field(min_length=5,max_length=500)

def car_view(db, car):
    return dict(id=str(car.id), driver_id=str(car.driver_user_id), make=car.make, model=car.model,
                color=car.color, license_plate=car.license_plate, manufacture_year=car.manufacture_year,
                active=car.is_active, tariffs=vehicle_tariffs(db,car))

@router.get(BASE)
def fleet(response: Response, city_id: UUID, offset: int = Query(0,ge=0), limit: int = Query(25,ge=1,le=100),
          admin: User=Depends(get_current_platform_admin), db: Session=Depends(get_db)):
    response.headers['Cache-Control']='private, no-store'
    if not db.get(City,city_id): raise HTTPException(404,'Город не найден')
    rows=db.scalars(select(Vehicle).where(Vehicle.city_id==city_id).order_by(Vehicle.id).offset(offset).limit(limit+1)).all()
    tariffs=db.scalars(select(Tariff).where(Tariff.city_id==city_id,Tariff.is_active.is_(True)).order_by(Tariff.name)).all()
    return dict(items=[car_view(db,v) for v in rows[:limit]],has_more=len(rows)>limit,
        tariffs=[dict(id=str(t.id),name=t.name,code=t.code,required=t.vehicle_approval_required,vehicle_class=t.vehicle_class) for t in tariffs])

@router.post(BASE+'/vehicles')
def create_vehicle(data: NewVehicle, admin: User=Depends(get_current_platform_admin), db: Session=Depends(get_db)):
    make,model,year=vehicle_details(data.make,data.model,data.manufacture_year)
    plate=''.join(data.license_plate.upper().split())
    # Normalize visually identical Latin/Cyrillic characters in Russian plates.
    plate=plate.translate(str.maketrans('ABCEHKMOPTXY','АВСЕНКМОРТХУ'))
    color=data.color.strip(); reason=data.reason.strip()
    if not plate or not color or len(reason)<5 or not all(c.isalnum() or c=='-' for c in plate):
        raise HTTPException(422,'Проверьте госномер, цвет и основание')
    d=db.scalar(select(DriverProfile).where(DriverProfile.user_id==data.driver_id).with_for_update().execution_options(populate_existing=True))
    if not d or not d.is_active: raise HTTPException(404,'Активный водитель не найден')
    car=Vehicle(driver_user_id=d.user_id,city_id=d.city_id,make=make,model=model,color=color,license_plate=plate,manufacture_year=year,is_active=False)
    try:
        db.add(car);db.flush()
        db.add(AuditLog(actor_user_id=admin.id,action='vehicle.catalog_create',entity_type='vehicle',entity_id=str(car.id),after_data={'reason':reason,'active':False}))
        db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Автомобиль с таким госномером уже существует')
    return car_view(db,car)

@router.post(BASE+'/vehicles/{vehicle_id}/review')
def review(vehicle_id: UUID,data: Review,admin: User=Depends(get_current_platform_admin),db: Session=Depends(get_db)):
    result=review_vehicle(db,vehicle_id,data.tariff_id,admin.id,data.approved,data.reason,data.manufacture_year)
    db.commit();return {'approved':result}

@router.post(BASE+'/tariffs/{tariff_id}/policy')
def policy(tariff_id: UUID,data: Policy,admin: User=Depends(get_current_platform_admin),db: Session=Depends(get_db)):
    row=set_policy(db,tariff_id,admin.id,data.required,data.reason)
    db.commit();return {'required':row.vehicle_approval_required}

class ActiveInput(BaseModel):
    active: bool
    reason: str = Field(min_length=5,max_length=500)

@router.post(BASE+'/vehicles/{vehicle_id}/active')
def activate(vehicle_id: UUID,data: ActiveInput,admin: User=Depends(get_current_platform_admin),db: Session=Depends(get_db)):
    from app.legal_dispatch_gate import legal_eligibility
    car=db.scalar(select(Vehicle).where(Vehicle.id==vehicle_id).with_for_update().execution_options(populate_existing=True))
    if car is None: raise HTTPException(404,'Автомобиль не найден')
    if len(data.reason.strip())<5: raise HTTPException(422,'Укажите основание')
    if data.active:
        vehicle_details(car.make,car.model,car.manufacture_year)
        allowed, _ = legal_eligibility(db,car.driver_user_id,car.id)
        if not allowed: raise HTTPException(409,'Сначала подтвердите юридический допуск автомобиля')
    before=car.is_active
    car.is_active=data.active
    db.add(AuditLog(actor_user_id=admin.id,action='vehicle.catalog_active',entity_type='vehicle',entity_id=str(car.id),before_data={'active':before},after_data={'active':data.active,'reason':data.reason.strip()}))
    db.commit();return {'active':data.active}


class RegionChange(BaseModel):
    region: Literal['moscow','russia'] | None
    reason: str = Field(min_length=5,max_length=500)

@router.post(BASE+'/cities/{city_id}/region')
def change_catalog_region(city_id: UUID, data: RegionChange, admin: User=Depends(get_current_platform_admin), db: Session=Depends(get_db)):
    city = db.scalar(select(City).where(City.id==city_id).with_for_update())
    if city is None: raise HTTPException(404,'Город не найден')
    reason = data.reason.strip()
    if len(reason)<5: raise HTTPException(422,'Укажите основание')
    before = {'region': city.vehicle_catalog_region, 'scope': city.vehicle_catalog_scope}
    city.vehicle_catalog_region = data.region
    after = {'region': data.region, 'scope': city.vehicle_catalog_scope, 'reason':reason}
    db.add(AuditLog(actor_user_id=admin.id,action='city.vehicle_catalog_region',entity_type='city',entity_id=str(city.id),before_data=before,after_data=after))
    db.commit()
    return after
