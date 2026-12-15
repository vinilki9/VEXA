"""Platform finance oversight. No bank calls, no manual balance editing."""
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.config import settings
from app.models import (DriverProfile, DriverSettlementProfile, DriverWallet,
                        DriverPayoutRequest, DriverWalletTransaction, DriverFinanceTransaction)
from app.organization_access_models import AuditLog
from app.organization_models import Organization, OrganizationBranch
from app.wallet_service import get_locked_wallet, require_mock_mode


def demo_enabled():
    return settings.environment.strip().lower() == 'development' and settings.wallet_provider == 'mock'


def profile_view(driver, profile, wallet):
    balance = wallet.balance_kopecks if wallet else None
    reserved = wallet.reserved_kopecks if wallet else None
    return dict(driver_id=driver.user_id, city_id=driver.city_id, branch_id=driver.branch_id,
                payment_type=profile.payment_type if profile else None,
                fleet_organization_id=profile.fleet_organization_id if profile else None,
                verification_status=profile.verification_status if profile else 'not_submitted',
                active=driver.is_active, balance_kopecks=balance, reserved_kopecks=reserved,
                available_kopecks=max(0, balance-reserved) if wallet else None,
                profile_updated_at=profile.updated_at if profile else None)


def list_profiles(db: Session, *, city_id=None, branch_id=None, driver_id=None,
                  verification_status=None, payment_type=None, limit=50, offset=0):
    d,p,w = DriverProfile,DriverSettlementProfile,DriverWallet
    stmt = select(d,p,w).outerjoin(p,p.driver_user_id==d.user_id).outerjoin(w,w.driver_user_id==d.user_id)
    for value,column in [(city_id,d.city_id),(branch_id,d.branch_id),(driver_id,d.user_id),(payment_type,p.payment_type)]:
        if value is not None: stmt=stmt.where(column==value)
    if verification_status == 'not_submitted': stmt=stmt.where(p.driver_user_id.is_(None))
    elif verification_status: stmt=stmt.where(p.verification_status==verification_status)
    rows=db.execute(stmt.order_by(d.user_id).offset(offset).limit(limit+1)).all()
    return {'items':[profile_view(*row) for row in rows[:limit]],'has_more':len(rows)>limit}


def get_profile(db: Session, driver_id: UUID):
    result=list_profiles(db,driver_id=driver_id,limit=1)['items']
    if not result: raise HTTPException(404,'Водитель не найден')
    return result[0]


def review_demo_profile(db: Session, *, actor_id: UUID, driver_id: UUID, decision: str,
                        expected_type: str, expected_fleet_id: UUID | None,
                        expected_updated_at, reason: str):
    """Only pending profiles, explicit demo mode, audit in same transaction.
    Caller owns transaction. No payout or provider token manipulation.
    """
    require_mock_mode()
    if decision not in ('verified','rejected') or not 5 <= len(reason.strip()) <= 500:
        raise HTTPException(422,'Укажите решение и причину проверки')
    get_locked_wallet(db,driver_id)
    d=db.get(DriverProfile,driver_id)
    p=db.scalar(select(DriverSettlementProfile).where(DriverSettlementProfile.driver_user_id==driver_id)
                .with_for_update().execution_options(populate_existing=True))
    if p is None or p.verification_status != 'pending':
        raise HTTPException(409,'Профиль не ожидает проверки')
    if (p.payment_type,p.fleet_organization_id)!=(expected_type,expected_fleet_id):
        raise HTTPException(409,'Профиль изменился, обновите данные')
    # SQLite returns naive UTC; normalize to compare the same instant.
    from datetime import timezone
    def utc(dt): return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    if utc(p.updated_at)!=utc(expected_updated_at):
        raise HTTPException(409,'Профиль изменился, обновите данные')
    org_id=db.scalar(select(OrganizationBranch.organization_id).where(
        OrganizationBranch.branch_id==d.branch_id, OrganizationBranch.is_active.is_(True))) if d.branch_id else None
    if decision=='verified':
        if not d.is_active: raise HTTPException(409,'Водитель не активен')
        if p.payment_type=='fleet_driver' and (not org_id or org_id!=p.fleet_organization_id or
                db.scalar(select(Organization.status).where(Organization.id==org_id))!='active'):
            raise HTTPException(409,'Таксопарк не соответствует активному филиалу водителя')
    p.verification_status=decision
    db.add(AuditLog(actor_user_id=actor_id,organization_id=org_id,action='finance.demo_profile_review',
        entity_type='driver_settlement_profile',entity_id=str(driver_id),
        before_data={'verification_status':'pending','payment_type':p.payment_type},
        after_data={'verification_status':decision,'reason':reason.strip(),'mode':'mock'}))
    db.flush()
    return get_profile(db,driver_id)


def list_payouts(db: Session, *, driver_id=None, status=None, limit=50, offset=0):
    p=DriverPayoutRequest
    stmt=select(p)
    if driver_id: stmt=stmt.where(p.driver_user_id==driver_id)
    if status: stmt=stmt.where(p.status==status)
    rows=db.scalars(stmt.order_by(p.created_at.desc(),p.id.desc()).offset(offset).limit(limit+1)).all()
    return {'items':[dict(id=x.id,driver_id=x.driver_user_id,amount_kopecks=x.amount_kopecks,
        status=x.status,provider=x.provider,created_at=x.created_at,processed_at=x.processed_at,
        completed_at=x.completed_at) for x in rows[:limit]],'has_more':len(rows)>limit}


def driver_report(db: Session, driver_id: UUID, *, limit=50, offset=0):
    profile=get_profile(db,driver_id)
    f,t,a=DriverFinanceTransaction,DriverWalletTransaction,AuditLog
    totals=db.execute(select(func.count(f.id),func.coalesce(func.sum(f.fare_kopecks),0),
        func.coalesce(func.sum(f.commission_kopecks),0),func.coalesce(func.sum(f.driver_earning_kopecks),0))
        .where(f.driver_user_id==driver_id,f.transaction_type=='completed_trip')).one()
    rows=db.scalars(select(t).where(t.driver_user_id==driver_id).order_by(t.created_at.desc(),t.id.desc()).offset(offset).limit(limit+1)).all()
    audits=db.scalars(select(a).where(a.entity_type=='driver_settlement_profile',a.entity_id==str(driver_id),
        a.action=='finance.demo_profile_review').order_by(a.created_at.desc(),a.id.desc()).limit(50)).all()
    return {'profile':profile,'trip_count':totals[0],'fare_kopecks':totals[1],'commission_kopecks':totals[2],
        'calculated_earning_kopecks':totals[3], 'ledger':[dict(id=x.id,order_id=x.order_id,kind=x.transaction_type,
        balance_change_kopecks=x.balance_change_kopecks,reserved_change_kopecks=x.reserved_change_kopecks,
        balance_after_kopecks=x.balance_after_kopecks,reserved_after_kopecks=x.reserved_after_kopecks,
        created_at=x.created_at) for x in rows[:limit]],'has_more':len(rows)>limit,
        'audit':[dict(id=x.id,actor_id=x.actor_user_id,created_at=x.created_at,before=x.before_data,after=x.after_data) for x in audits]}
