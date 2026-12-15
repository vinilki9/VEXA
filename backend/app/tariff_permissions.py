"""Explicit, city-scoped pricing grants. No role-based implicit grants."""
from dataclasses import dataclass
from uuid import UUID
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Branch, City, DispatcherProfile, TariffPricePermission, User, now_utc
from app.organization_access_models import AuditLog
from app.security import bearer, _decode_token, get_current_dispatcher
from app.platform_admin_auth import get_current_platform_admin

@dataclass(frozen=True)
class PricingActor:
    user: User
    admin: bool = False
    @property
    def id(self): return self.user.id

def current_pricing_actor(credentials: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(get_db)):
    _, role = _decode_token(credentials, db)
    if role == 'platform_admin': return PricingActor(get_current_platform_admin(credentials, db), True)
    if role == 'dispatcher': return PricingActor(get_current_dispatcher(credentials, db), False)
    raise HTTPException(403, 'Недостаточно прав')

def is_admin(actor): return isinstance(actor, PricingActor) and actor.admin

def eligible(db, user_id, city_id):
    user=db.get(User,user_id,populate_existing=True)
    profile=db.get(DispatcherProfile,user_id,populate_existing=True)
    if not user or not user.is_active or not profile or not profile.is_active: return False
    if profile.role=='chief_dispatcher': return True
    branch=db.get(Branch,profile.branch_id,populate_existing=True) if profile.branch_id else None
    return bool(profile.role=='dispatcher' and branch and branch.is_active and branch.city_id==city_id)

def lock_city(db, city_id):
    city=db.scalar(select(City).where(City.id==city_id).with_for_update().execution_options(populate_existing=True))
    if not city: raise HTTPException(404,'Город не найден')
    return city

def can_price(db, actor, city_id):
    if is_admin(actor): return True
    if not eligible(db,actor.id,city_id): return False
    row=db.get(TariffPricePermission,(actor.id,city_id),populate_existing=True)
    return bool(row and row.granted)

def require_price(db, actor, city_id):
    # Same lock order as grant/revoke. Revocation is serialized with price writes.
    city=lock_city(db,city_id)
    if not city.is_active or not can_price(db,actor,city_id): raise HTTPException(403,'Нет разрешения администратора на изменение цен в этом городе')
    return city

def set_grant(db, admin_id, user_id, city_id, granted, reason):
    city=lock_city(db,city_id)
    reason=reason.strip()
    if len(reason)<5 or len(reason)>500: raise HTTPException(422,'Укажите основание')
    if granted and (not city.is_active or not eligible(db,user_id,city_id)): raise HTTPException(422,'Сотрудник не имеет доступа к этому городу')
    row=db.get(TariffPricePermission,(user_id,city_id),populate_existing=True)
    before=bool(row and row.granted)
    if row is None:
        if not granted: return False
        row=TariffPricePermission(user_id=user_id,city_id=city_id,granted=True,updated_by=admin_id);db.add(row)
    row.granted=granted;row.updated_by=admin_id;row.updated_at=now_utc()
    db.add(AuditLog(actor_user_id=admin_id,action='permission.tariff_prices',entity_type='tariff_price_permission',entity_id=str(user_id),before_data={'granted':before},after_data={'granted':granted,'city_id':str(city_id),'reason':reason}))
    db.flush();return granted
