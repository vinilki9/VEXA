"""VEXA reference catalogue is informational; only explicit staff approvals affect dispatch."""
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
import json
from fastapi import HTTPException
from sqlalchemy import select
from app.models import Vehicle, Tariff, VehicleTariffApproval, now_utc
from app.organization_access_models import AuditLog

@lru_cache(maxsize=1)
def catalog():
    return json.loads(Path(__file__).with_name('vehicle_catalog.json').read_text(encoding='utf-8'))

def vehicle_details(make=None, model=None, year=None):
    if make is None and model is None and year is None:
        return None, None, None
    if not isinstance(make,str) or not isinstance(model,str) or not make.strip() or not model.strip() or len(make.strip())>80 or len(model.strip())>80 or type(year) is not int or not 1900<=year<=datetime.now(timezone.utc).year+1:
        raise HTTPException(422,'Укажите марку, модель и корректный год выпуска')
    return make.strip(), model.strip(), year

def approved_for(vehicle, tariff, grant):
    return bool(vehicle.is_active and tariff.is_active and vehicle.city_id==tariff.city_id and grant and grant.approved
        and vehicle.manufacture_year is not None and (grant.make,grant.model,grant.manufacture_year,grant.vehicle_class)==
        (vehicle.make,vehicle.model,vehicle.manufacture_year,tariff.vehicle_class))

def vehicle_matches_order(db, order, vehicle, *, lock=False):
    if vehicle.city_id != order.city_id or not vehicle.is_active: return False
    if order.tariff_id is None: return True  # legacy order without tariff
    if lock:
        # Same lock order as administrator reviews; a concurrent revocation waits
        # until assignment commits, or is observed before the assignment.
        tariff=db.scalar(select(Tariff).where(Tariff.id==order.tariff_id).with_for_update(read=True).execution_options(populate_existing=True))
        vehicle=db.scalar(select(Vehicle).where(Vehicle.id==vehicle.id).with_for_update(read=True).execution_options(populate_existing=True))
        if vehicle is None or not vehicle.is_active or vehicle.city_id!=order.city_id: return False
    else:
        tariff=db.get(Tariff,order.tariff_id,populate_existing=True)
    if tariff is None or tariff.city_id != order.city_id: return False
    # Preserve previously configured tariffs until staff explicitly activate admission.
    if not tariff.vehicle_approval_required: return True
    grant=db.get(VehicleTariffApproval,(vehicle.id,tariff.id),populate_existing=True)
    return approved_for(vehicle,tariff,grant)

def review_vehicle(db, vehicle_id, tariff_id, actor_id, approved, reason, year=None):
    # Serialize same vehicle reviews and tariff policy edits. Never grant across cities.
    tariff=db.scalar(select(Tariff).where(Tariff.id==tariff_id).with_for_update().execution_options(populate_existing=True))
    car=db.scalar(select(Vehicle).where(Vehicle.id==vehicle_id).with_for_update().execution_options(populate_existing=True))
    if car is None or tariff is None or car.city_id!=tariff.city_id: raise HTTPException(404,'Автомобиль или тариф не найден в городе')
    reason=reason.strip()
    if not 5<=len(reason)<=500: raise HTTPException(422,'Укажите основание решения')
    old=db.get(VehicleTariffApproval,(vehicle_id,tariff_id),populate_existing=True)
    before=dict(approved=old.approved if old else False,year=car.manufacture_year)
    if approved:
        _,_,year=vehicle_details(car.make,car.model,year if year is not None else car.manufacture_year)
        if not car.is_active or not tariff.is_active: raise HTTPException(409,'Автомобиль или тариф неактивен')
        if car.manufacture_year!=year: car.manufacture_year=year
    else:
        # Revocation must work even when the vehicle details are no longer correct.
        year=car.manufacture_year
        if old is None: return False
    values=dict(approved=approved,make=car.make,model=car.model,manufacture_year=year or (old.manufacture_year if old else 1900),vehicle_class=tariff.vehicle_class,updated_by=actor_id,updated_at=now_utc())
    if old is None: db.add(VehicleTariffApproval(vehicle_id=vehicle_id,tariff_id=tariff_id,**values))
    else:
        for k,v in values.items(): setattr(old,k,v)
    db.add(AuditLog(actor_user_id=actor_id,action='vehicle.tariff_review',entity_type='vehicle',entity_id=str(vehicle_id),before_data=before,after_data=dict(approved=approved,year=year,tariff_id=str(tariff_id),reason=reason)))
    db.flush()
    return approved

def set_policy(db, tariff_id, actor_id, required, reason):
    tariff=db.scalar(select(Tariff).where(Tariff.id==tariff_id).with_for_update().execution_options(populate_existing=True))
    if tariff is None: raise HTTPException(404,'Тариф не найден')
    reason=reason.strip()
    if not 5<=len(reason)<=500: raise HTTPException(422,'Укажите основание решения')
    before=tariff.vehicle_approval_required
    tariff.vehicle_approval_required=required
    db.add(AuditLog(actor_user_id=actor_id,action='vehicle.tariff_policy',entity_type='tariff',entity_id=str(tariff_id),before_data={'required':before},after_data={'required':required,'reason':reason}))
    db.flush()
    return tariff

def vehicle_tariffs(db, vehicle):
    pairs=db.execute(select(Tariff,VehicleTariffApproval).outerjoin(VehicleTariffApproval,(VehicleTariffApproval.tariff_id==Tariff.id)&(VehicleTariffApproval.vehicle_id==vehicle.id)).where(Tariff.city_id==vehicle.city_id,Tariff.is_active.is_(True)).order_by(Tariff.name)).all()
    return [dict(id=str(t.id),name=t.name,code=t.code,required=t.vehicle_approval_required,approved=approved_for(vehicle,t,g)) for t,g in pairs]
