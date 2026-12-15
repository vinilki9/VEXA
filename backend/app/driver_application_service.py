"""Manual onboarding queue. Approval does not create a driver or grant driving rights."""
from datetime import datetime, timezone
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import String, DateTime, ForeignKey, CheckConstraint, Uuid, select, Integer
from app.vehicle_catalog import vehicle_details
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base
from app.models import User, City, DriverProfile

PAYMENT_TYPES = ('self_employed', 'sole_proprietor', 'fleet_driver')


class DriverApplication(Base):
    __tablename__ = 'driver_join_applications'
    __table_args__ = (
        CheckConstraint("payment_type IN ('self_employed','sole_proprietor','fleet_driver')", name='ck_driver_join_type'),
        CheckConstraint("status IN ('new','reviewing','needs_info','approved','rejected')", name='ck_driver_join_status'),
    )
    user_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey('users.id', ondelete='RESTRICT'), primary_key=True)
    city_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey('cities.id', ondelete='RESTRICT'), nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    payment_type: Mapped[str] = mapped_column(String(32), nullable=False)
    vehicle_make: Mapped[str | None] = mapped_column(String(80))
    vehicle_model: Mapped[str | None] = mapped_column(String(80))
    vehicle_year: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default='new', index=True)
    note: Mapped[str | None] = mapped_column(String(1000))
    reviewed_by: Mapped[UUID | None] = mapped_column(Uuid(), ForeignKey('users.id', ondelete='RESTRICT'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def create_application(db, user_id, city_id, name, payment_type, vehicle_make=None, vehicle_model=None, vehicle_year=None):
    details = vehicle_details(vehicle_make, vehicle_model, vehicle_year)
    # Serialize submissions for the same existing, authenticated account on PostgreSQL.
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if not user or not user.is_active:
        raise HTTPException(403, 'Учётная запись недоступна')
    if db.get(DriverProfile, user_id):
        raise HTTPException(409, 'Профиль водителя уже существует')
    city = db.get(City, city_id)
    name = name.strip()
    if not city or not city.is_active or not name or len(name) > 160 or payment_type not in PAYMENT_TYPES:
        raise HTTPException(422, 'Проверьте город, имя и тип расчётов')
    row = db.scalar(select(DriverApplication).where(DriverApplication.user_id == user_id).with_for_update())
    if row:
        old_details = (row.vehicle_make,row.vehicle_model,row.vehicle_year)
        if details == (None,None,None): details = old_details
        if (row.city_id, row.full_name, row.payment_type, old_details) == (city_id, name, payment_type, details):
            return row
        if row.status != 'needs_info':
            raise HTTPException(409, 'Заявка уже существует')
        row.city_id, row.full_name, row.payment_type = city_id, name, payment_type
        row.vehicle_make,row.vehicle_model,row.vehicle_year = details
        row.status, row.note, row.reviewed_by = 'new', None, None
        row.updated_at = datetime.now(timezone.utc)
    else:
        now = datetime.now(timezone.utc)
        row = DriverApplication(user_id=user_id, city_id=city_id, full_name=name, payment_type=payment_type,
                                vehicle_make=details[0],vehicle_model=details[1],vehicle_year=details[2],
                                status='new', created_at=now, updated_at=now)
        db.add(row)
    db.commit()
    db.refresh(row)
    return row


def review_application(db, user_id, admin_id, status, note):
    row = db.scalar(select(DriverApplication).where(DriverApplication.user_id == user_id).with_for_update())
    if row is None:
        raise HTTPException(404, 'Заявка не найдена')
    if row.status in ('approved', 'rejected'):
        raise HTTPException(409, 'Решение уже принято')
    if status not in ('reviewing', 'needs_info', 'approved', 'rejected'):
        raise HTTPException(422, 'Неизвестный статус')
    note = (note or '').strip() or None
    if status in ('needs_info', 'rejected') and not note:
        raise HTTPException(422, 'Укажите причину')
    row.status, row.note, row.reviewed_by = status, note, admin_id
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return row


def as_dict(row):
    return {k: getattr(row, k) for k in ('user_id','city_id','full_name','payment_type','vehicle_make','vehicle_model','vehicle_year','status','note','created_at','updated_at')}
