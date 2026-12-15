from datetime import datetime
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import User
from app.platform_admin_auth import get_current_platform_admin
from app.finance_admin_service import demo_enabled, list_profiles, list_payouts, driver_report, review_demo_profile
from app.wallet_reconcile import reconcile
from app.config import settings

def no_cache(response: Response):
    response.headers['Cache-Control'] = 'no-store'


router=APIRouter(prefix='/api/v1/platform-admin/finance',tags=['Platform Finance'],
                 dependencies=[Depends(get_current_platform_admin), Depends(no_cache)])
PaymentType=Literal['self_employed','sole_proprietor','fleet_driver']
Verification=Literal['pending','verified','rejected','not_submitted']

@router.get('/profiles')
def profiles(city_id:UUID|None=None,branch_id:UUID|None=None,driver_id:UUID|None=None,
             payment_type:PaymentType|None=None,verification_status:Verification|None=None,
             limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0),db:Session=Depends(get_db)):
    return list_profiles(db,city_id=city_id,branch_id=branch_id,driver_id=driver_id,payment_type=payment_type,
                         verification_status=verification_status,limit=limit,offset=offset)

@router.get('/profiles/{driver_id}')
def report(driver_id:UUID,limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0),db:Session=Depends(get_db)):
    return driver_report(db,driver_id,limit=limit,offset=offset)

class Review(BaseModel):
    decision:Literal['verified','rejected']
    expected_type:PaymentType
    expected_fleet_id:UUID|None=None
    expected_updated_at:datetime
    reason:str=Field(min_length=5,max_length=500)

@router.post('/profiles/{driver_id}/demo-review')
def review(driver_id:UUID,payload:Review,actor:User=Depends(get_current_platform_admin),db:Session=Depends(get_db)):
    try:
        result=review_demo_profile(db,actor_id=actor.id,driver_id=driver_id,**payload.model_dump())
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise

@router.get('/payouts')
def payouts(driver_id:UUID|None=None,status:Literal['pending','processing','completed','rejected','failed']|None=None,
            limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0),db:Session=Depends(get_db)):
    return list_payouts(db,driver_id=driver_id,status=status,limit=limit,offset=offset)

@router.get('/reconciliation')
def reconciliation(db:Session=Depends(get_db)):
    # Multiple SELECTs: use an isolated read-only snapshot on PostgreSQL.
    from sqlalchemy import text
    if db.get_bind().dialect.name=='postgresql':
        with db.get_bind().connect().execution_options(isolation_level='REPEATABLE READ') as conn:
            with conn.begin():
                conn.execute(text('SET TRANSACTION READ ONLY'))
                with Session(bind=conn,autoflush=False) as snapshot:
                    counts=reconcile(snapshot)
    else:
        counts=reconcile(db)
    return {'demo_enabled':demo_enabled(),'real_payouts_enabled':False,
            'commission_percent':settings.wallet_commission_percent,'counts':counts}
