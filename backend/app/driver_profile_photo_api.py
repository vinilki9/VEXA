"""Profile photos are not public URLs; passengers must own an active assigned order."""
import base64
import binascii
from datetime import datetime, timedelta, timezone
from io import BytesIO
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field
from sqlalchemy import select, text, bindparam, DateTime, Float, Uuid
from sqlalchemy.orm import Session

from app.dispatch_monitoring import LOCATION_MAX_AGE_SECONDS
from app.database import get_db
from app.passenger_location_query import PASSENGER_LOCATION_SQL, position_ttl_ms
from app.models import DriverProfile, DriverPublicProfile, Order, User, Vehicle
from app.security import get_current_driver, get_current_passenger

router = APIRouter(tags=["Driver profile photo"])
MAX_BYTES = 128 * 1024
ACTIVE_STATUSES = {"assigned", "arrived", "in_progress"}


class PhotoUpdate(BaseModel):
    photo_base64: str | None = Field(max_length=4 * ((MAX_BYTES + 2) // 3))


def sanitize_photo(encoded: str) -> bytes:
    """Bound dimensions and re-encode JPEG without EXIF or other metadata."""
    try:
        raw = base64.b64decode(encoded, validate=True)
        if not raw or len(raw) > MAX_BYTES:
            raise ValueError("size")
        with Image.open(BytesIO(raw), formats=["JPEG"]) as image:
            if not (1 <= image.width <= 1024 and 1 <= image.height <= 1024):
                raise ValueError("dimensions")
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((512, 512))
            for quality in (82, 65, 45, 30):
                out = BytesIO()
                image.save(out, format="JPEG", quality=quality)
                if out.tell() <= MAX_BYTES:
                    return out.getvalue()
        raise ValueError("size")
    except (ValueError, OSError, binascii.Error, UnidentifiedImageError, Image.DecompressionBombError):
        raise HTTPException(422, "Некорректное фото: нужен JPEG до 128 КБ и 1024×1024") from None


def private_response(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


def photo_value(profile: DriverPublicProfile | None) -> str | None:
    return base64.b64encode(profile.jpeg).decode("ascii") if profile and profile.jpeg else None


def own_profile_response(db: Session, driver_id: UUID) -> dict:
    public = db.get(DriverPublicProfile, driver_id)
    profile = db.get(DriverProfile, driver_id)
    return {"photo_base64": photo_value(public), "display_name": public.display_name if public else None,
            "rating": str(profile.rating) if profile else None}


class PublicNameUpdate(BaseModel):
    display_name: str | None = Field(max_length=80)


@router.put("/api/v1/driver/me/public-name")
def update_public_name(payload: PublicNameUpdate, response: Response, driver: User = Depends(get_current_driver), db: Session = Depends(get_db)):
    private_response(response)
    name = " ".join((payload.display_name or "").split()) or None
    if name is not None and (len(name) < 2 or not any(c.isalpha() for c in name) or
                             not all(c.isalpha() or c in " -'’‐‑." for c in name)):
        raise HTTPException(422, "Введите имя, без телефона, почты и других контактов")
    db.scalar(select(DriverProfile).where(DriverProfile.user_id == driver.id).with_for_update())
    public = db.get(DriverPublicProfile, driver.id)
    if public is None:
        public = DriverPublicProfile(driver_user_id=driver.id, display_name=name)
        db.add(public)
    else:
        public.display_name = name
    db.commit()
    return own_profile_response(db, driver.id)


@router.get("/api/v1/driver/me/photo")
def get_own_photo(response: Response, driver: User = Depends(get_current_driver), db: Session = Depends(get_db)):
    private_response(response)
    return own_profile_response(db, driver.id)


@router.put("/api/v1/driver/me/photo")
def update_own_photo(payload: PhotoUpdate, response: Response, driver: User = Depends(get_current_driver), db: Session = Depends(get_db)):
    private_response(response)
    jpeg = sanitize_photo(payload.photo_base64) if payload.photo_base64 is not None else None
    # Serialize first insert/update/delete for the same driver.
    db.scalar(select(DriverProfile).where(DriverProfile.user_id == driver.id).with_for_update())
    existing = db.get(DriverPublicProfile, driver.id)
    if jpeg is None:
        if existing is not None:
            existing.jpeg = None
    elif existing is None:
        db.add(DriverPublicProfile(driver_user_id=driver.id, jpeg=jpeg))
    else:
        existing.jpeg = jpeg
    db.commit()
    return own_profile_response(db, driver.id)


@router.get("/api/v1/passenger/orders/{order_id}/driver-card")
def get_order_driver_card(order_id: UUID, response: Response, passenger: User = Depends(get_current_passenger), db: Session = Depends(get_db)):
    private_response(response)
    order = db.scalar(select(Order).where(Order.id == order_id, Order.passenger_user_id == passenger.id))
    if order is None or order.status not in ACTIVE_STATUSES or order.driver_user_id is None:
        raise HTTPException(404, "Карточка водителя недоступна")
    driver = db.get(User, order.driver_user_id)
    profile = db.get(DriverProfile, order.driver_user_id)
    if driver is None or profile is None or profile.city_id != order.city_id or (profile.branch_id is not None and profile.branch_id != order.branch_id):
        raise HTTPException(404, "Карточка водителя недоступна")
    vehicle = db.get(Vehicle, order.vehicle_id) if order.vehicle_id else None
    if vehicle is not None and (vehicle.driver_user_id != driver.id or vehicle.city_id != order.city_id):
        vehicle = None
    now = datetime.now(timezone.utc)
    # Evaluate ownership and assignment again, in the same SELECT that reads the fix.
    query = text(PASSENGER_LOCATION_SQL).bindparams(
        bindparam("order_id", type_=Uuid()), bindparam("passenger_id", type_=Uuid()),
        bindparam("driver_id", type_=Uuid()),
        bindparam("now", type_=DateTime(timezone=True)),
    ).columns(latitude=Float(), longitude=Float(), recorded_at=DateTime(timezone=True))
    location = db.execute(query, {
        "order_id": order_id, "passenger_id": passenger.id, "driver_id": driver.id,
        "now": now,
    }).one_or_none()
    fix = None
    if location is not None:
        recorded = location.recorded_at
        if recorded.tzinfo is None:  # SQLite test databases store UTC without an offset.
            recorded = recorded.replace(tzinfo=timezone.utc)
        fix = {"latitude": location.latitude, "longitude": location.longitude,
               "recorded_at": recorded.isoformat(),
               "valid_for_ms": position_ttl_ms(recorded, now, LOCATION_MAX_AGE_SECONDS)}
    location_state = "no_fix"
    if not profile.is_online:
        location_state = "offline"
    elif fix is not None:
        location_state = "fresh" if fix["valid_for_ms"] > 0 else "stale"
    public = db.get(DriverPublicProfile, driver.id)
    # Never publish username, phone, email, documents or other private data.
    name = (public.display_name if public else None) or "Водитель"
    return {
        "location": fix, "location_state": location_state, "driver_online": bool(profile.is_online),
        "driver_id": str(driver.id), "name": name, "rating": str(profile.rating),
        "photo_base64": photo_value(public),
        "vehicle": ({"make": vehicle.make, "model": vehicle.model, "color": vehicle.color,
                     "license_plate": vehicle.license_plate} if vehicle else None),
    }
