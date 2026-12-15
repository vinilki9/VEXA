from datetime import datetime, timezone
from sqlalchemy import select
from app.models import OrderStatusHistory


def waiting_elapsed(db, order_id, now=None):
    arrived = db.scalar(select(OrderStatusHistory.created_at).where(
        OrderStatusHistory.order_id == order_id,
        OrderStatusHistory.new_status == "arrived",
    ).order_by(OrderStatusHistory.created_at.desc()).limit(1))
    if arrived is None:
        return None
    if arrived.tzinfo is None:
        arrived = arrived.replace(tzinfo=timezone.utc)
    return max(0, int(((now or datetime.now(timezone.utc)) - arrived).total_seconds()))
