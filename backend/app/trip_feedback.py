from uuid import UUID
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import CheckConstraint, ForeignKey, String, Uuid, DateTime, Boolean, false, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.database import Base, get_db
from app.models import Order, User
from app.security import get_current_passenger

router = APIRouter(prefix="/api/v1/passenger/orders")


class TripFeedback(Base):
    __tablename__ = "trip_feedback"
    __table_args__ = (CheckConstraint("stars BETWEEN 1 AND 5", name="ck_trip_feedback_stars"),)
    order_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True)
    reply: Mapped[str | None] = mapped_column(String(1500))
    reply_seen: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    stars: Mapped[int | None]
    message: Mapped[str | None] = mapped_column(String(1500)) 
    message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SupportExchange(Base):
    __tablename__ = "support_exchanges"
    order_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True)
    turn: Mapped[int] = mapped_column(primary_key=True)
    message: Mapped[str] = mapped_column(String(1500)) 
    message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reply: Mapped[str] = mapped_column(String(1500))


class FeedbackInput(BaseModel):
    # Clients from fix49 can still submit their first message and rating.
    turn: int | None = Field(default=None, ge=0)
    stars: int | None = Field(default=None, ge=1, le=5)
    message: str | None = Field(default=None, max_length=1500)


def support_timestamp(value):
    # SQLite drops offsets; these server-generated timestamps are stored as UTC.
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def feedback_data(db, order_id):
    row = db.get(TripFeedback, order_id)
    history = db.scalars(select(SupportExchange).where(SupportExchange.order_id == order_id)
                         .order_by(SupportExchange.turn)).all() if row else []
    return {"reply": row.reply if row else None, "stars": row.stars if row else None,
            "message": row.message if row else None, "turn": len(history),
            "reply_seen": bool(row and row.reply and row.reply_seen),
            "message_at": support_timestamp(row.message_at) if row else None, "reply_at": support_timestamp(row.reply_at) if row else None,
            "history": [{"message": h.message, "reply": h.reply, "message_at": support_timestamp(h.message_at), "reply_at": support_timestamp(h.reply_at)} for h in history]}



ORDER_STATES = {
    "new": "Заказ создан", "accepted": "Идёт поиск водителя",
    "assigned": "Водитель назначен", "arrived": "Водитель на месте",
    "in_progress": "Поездка выполняется", "completed": "Поездка завершена",
    "cancelled": "Заказ отменён", "no_driver_found": "Свободная машина не найдена",
}


def passenger_feedback(db, order):
    data = feedback_data(db, order.id)
    data["order_status"] = ORDER_STATES.get(order.status, "Статус уточняется")
    data["registered"] = bool(data["message"])
    return data


@router.get("/{order_id}/feedback")
def read_feedback(order_id: UUID, passenger: User = Depends(get_current_passenger), db: Session = Depends(get_db)):
    order = db.scalar(select(Order).where(Order.id == order_id, Order.passenger_user_id == passenger.id))
    if order is None:
        raise HTTPException(404, "Заказ не найден")
    return passenger_feedback(db, order)


@router.put("/{order_id}/feedback")
def save_feedback(order_id: UUID, data: FeedbackInput, passenger: User = Depends(get_current_passenger), db: Session = Depends(get_db)):
    order = db.scalar(select(Order).where(Order.id == order_id, Order.passenger_user_id == passenger.id).with_for_update())
    if not order:
        raise HTTPException(404, "Заказ не найден")
    message = (data.message or "").strip()
    if data.stars is None and not message:
        raise HTTPException(422, "Добавьте оценку или сообщение")
    if data.stars is not None and order.status != "completed":
        raise HTTPException(409, "Оценка доступна после поездки")
    row = db.get(TripFeedback, order_id)
    if row is None:
        row = TripFeedback(order_id=order_id)
        db.add(row)
    if message:
        turn = feedback_data(db, order_id)["turn"]
        if row.reply and data.turn == turn + 1:
            db.add(SupportExchange(order_id=order_id, turn=turn, message=row.message, reply=row.reply, message_at=row.message_at, reply_at=row.reply_at))
            row.reply = None
            row.reply_at = None
            row.reply_seen = False
        elif data.turn is not None and data.turn != turn:
            raise HTTPException(409, "Переписка обновилась. Проверьте последние сообщения.")
        elif row.message and row.message != message and (row.reply or data.turn is not None):
            raise HTTPException(409, "Проверьте последнее сообщение перед отправкой.")
    if data.stars is not None:
        row.stars = data.stars
    if message:
        if row.message != message:
            row.message_at = datetime.now(timezone.utc)
        row.message = message
    db.commit()
    return passenger_feedback(db, order)

class FeedbackRead(BaseModel):
    turn: int = Field(ge=0)


@router.post("/{order_id}/feedback/read")
def mark_feedback_read(order_id: UUID, data: FeedbackRead,
                       passenger: User = Depends(get_current_passenger), db: Session = Depends(get_db)):
    order = db.scalar(select(Order).where(
        Order.id == order_id, Order.passenger_user_id == passenger.id).with_for_update())
    if order is None:
        raise HTTPException(404, "Заказ не найден")
    row = db.get(TripFeedback, order_id)
    if row is None or not row.reply or feedback_data(db, order_id)["turn"] != data.turn:
        raise HTTPException(409, "Ответ изменился. Обновите переписку.")
    row.reply_seen = True
    db.commit()
    return {"read": True}
