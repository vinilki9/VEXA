from uuid import UUID
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import City, DispatcherProfile, TariffPricePermission, User
from app.organization_access_models import AuditLog
from app.platform_admin_auth import get_current_platform_admin
from app.tariff_permissions import set_grant, eligible

router=APIRouter(prefix='/api/v1/platform-admin/permissions',dependencies=[Depends(get_current_platform_admin)])
class Grant(BaseModel):
    user_id: UUID
    city_id: UUID
    granted: bool
    reason: str=Field(min_length=5,max_length=500)

@router.get('')
def list_permissions(db: Session=Depends(get_db)):
    staff=db.execute(select(User,DispatcherProfile).join(DispatcherProfile,User.id==DispatcherProfile.user_id).order_by(User.username)).all()
    grants=db.scalars(select(TariffPricePermission).order_by(TariffPricePermission.updated_at.desc())).all()
    return {'staff':[{'id':str(u.id),'username':u.username or str(u.id),'role':p.role,'active':u.is_active and p.is_active} for u,p in staff], 'items':[{'user_id':str(g.user_id),'city_id':str(g.city_id),'granted':g.granted,'effective':g.granted and bool(db.get(City,g.city_id) and db.get(City,g.city_id).is_active) and eligible(db,g.user_id,g.city_id),'updated_by':str(g.updated_by),'updated_at':g.updated_at} for g in grants]}

@router.post('')
def change_permission(data: Grant, admin: User=Depends(get_current_platform_admin),db: Session=Depends(get_db)):
    granted=set_grant(db,admin.id,data.user_id,data.city_id,data.granted,data.reason);db.commit();return {'granted':granted}

@router.get('/history')
def history(offset: int=Query(0,ge=0),limit: int=Query(50,ge=1,le=100),db: Session=Depends(get_db)):
    rows=db.scalars(select(AuditLog).where(AuditLog.action=='permission.tariff_prices').order_by(AuditLog.created_at.desc(),AuditLog.id.desc()).offset(offset).limit(limit+1)).all()
    return {'items':[{'id':str(r.id),'actor_id':str(r.actor_user_id),'user_id':r.entity_id,'before':r.before_data,'after':r.after_data,'created_at':r.created_at} for r in rows[:limit]],'has_more':len(rows)>limit}
