from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import User
from app.security import get_current_passenger
from app.platform_admin_auth import get_current_platform_admin
from app.driver_application_service import DriverApplication, create_application, review_application, as_dict

router = APIRouter(tags=['VEXA Driver onboarding'])

class ApplicationInput(BaseModel):
    city_id: UUID
    full_name: str = Field(min_length=1, max_length=160)
    payment_type: Literal['self_employed','sole_proprietor','fleet_driver']
    vehicle_make: str | None = Field(default=None,max_length=80)
    vehicle_model: str | None = Field(default=None,max_length=80)
    vehicle_year: int | None = Field(default=None,ge=1900,strict=True)

class ReviewInput(BaseModel):
    status: Literal['reviewing','needs_info','approved','rejected']
    note: str | None = Field(default=None, max_length=1000)

@router.post('/api/v1/driver-applications/me')
def submit(data: ApplicationInput, response: Response, user: User = Depends(get_current_passenger), db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'private, no-store'
    return as_dict(create_application(db, user.id, data.city_id, data.full_name, data.payment_type, data.vehicle_make, data.vehicle_model, data.vehicle_year))

@router.get('/api/v1/driver-applications/me')
def own(response: Response, user: User = Depends(get_current_passenger), db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'private, no-store'
    row = db.get(DriverApplication, user.id)
    if not row: raise HTTPException(404, 'Заявка не найдена')
    return as_dict(row)

@router.get('/api/v1/platform-admin/driver-applications')
def queue(response: Response, state: Literal['new','reviewing','needs_info','approved','rejected'] = 'new',
          limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
          admin: User = Depends(get_current_platform_admin), db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'private, no-store'
    rows = db.scalars(select(DriverApplication).where(DriverApplication.status == state)
                     .order_by(DriverApplication.created_at, DriverApplication.user_id).limit(limit).offset(offset)).all()
    return [as_dict(row) for row in rows]

@router.patch('/api/v1/platform-admin/driver-applications/{user_id}')
def review(user_id: UUID, data: ReviewInput, response: Response, admin: User = Depends(get_current_platform_admin), db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'private, no-store'
    return as_dict(review_application(db, user_id, admin.id, data.status, data.note))
