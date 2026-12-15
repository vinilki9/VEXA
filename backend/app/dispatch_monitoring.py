"""Operational snapshots for support/admin and a persistent worker heartbeat."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import Boolean, DateTime, String, and_, exists, func, or_, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.config import settings
from app.database import Base
from app.driver_order_offer_models import DriverOrderOffer
from app.models import City, DriverLocation, DriverProfile, Order


class DispatchHeartbeat(Base):
    __tablename__ = "dispatch_heartbeats"
    worker_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    healthy: Mapped[bool] = mapped_column(Boolean, nullable=False)


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def describe_automation(rows, now, max_age_seconds):
    valid = [row for row in rows if 0 <= (now - utc(row.seen_at)).total_seconds() <= max_age_seconds]
    state = "ok" if any(row.healthy for row in valid) else "degraded" if valid else "stale" if rows else "unknown"
    observed = [utc(row.seen_at) for row in rows if utc(row.seen_at) <= now]
    successes = [utc(row.last_success_at) for row in rows if row.last_success_at is not None
                 and utc(row.last_success_at) <= now]
    return {"state": state, "last_seen_at": max(observed, default=None),
            "last_success_at": max(successes, default=None), "fresh_workers": len(valid)}


def record_heartbeat(db: Session, worker_id: str, healthy: bool, now=None):
    now = now or datetime.now(timezone.utc)
    row = db.get(DispatchHeartbeat, worker_id)
    if row is None:
        row = DispatchHeartbeat(worker_id=worker_id)
        db.add(row)
    row.seen_at = now
    row.healthy = healthy
    if healthy:
        row.last_success_at = now
    db.commit()


SEARCH_STATUSES = ("new", "accepted")
LOCATION_STATUSES = ("assigned", "arrived", "in_progress")
LOCATION_MAX_AGE_SECONDS = 90
# Signals for support, not automatic cancellation or driver penalties.
STAGE_ATTENTION_SECONDS = {"assigned": 30 * 60, "arrived": 60 * 60, "in_progress": 6 * 60 * 60}


def stage_attention(order, now: datetime) -> dict:
    threshold = STAGE_ATTENTION_SECONDS.get(order.status)
    since = utc(order.updated_at)
    return {"late": bool(threshold and since and since < now - timedelta(seconds=threshold)),
            "since": since, "threshold_seconds": threshold}


def search_delay_threshold() -> timedelta:
    return timedelta(seconds=settings.dispatch_search_timeout_seconds + 60)


def live_driver_offer(db: Session, order_id, now: datetime):
    return db.scalar(select(DriverOrderOffer).where(
        DriverOrderOffer.order_id == order_id,
        DriverOrderOffer.status == "pending",
        DriverOrderOffer.expires_at > now,
    ).order_by(DriverOrderOffer.expires_at.desc()).limit(1))


def location_state(order, profile, fix, now: datetime) -> dict:
    if order.driver_user_id is None:
        return {"state": "no_driver"}
    if (profile is None or profile.city_id != order.city_id or
            profile.branch_id not in (None, order.branch_id)):
        return {"state": "profile_mismatch"}
    if fix is None or fix.recorded_at is None:
        return {"state": "no_fix"}
    recorded_at = utc(fix.recorded_at)
    age = (now - recorded_at).total_seconds()
    if (fix.latitude is None or fix.longitude is None or
            not -90 <= fix.latitude <= 90 or not -180 <= fix.longitude <= 180):
        state = "invalid"
    elif age < 0:
        state = "future"
    elif age > LOCATION_MAX_AGE_SECONDS:
        state = "stale"
    elif recorded_at < utc(order.updated_at):
        state = "before_update"
    else:
        state = "fresh"
    return {"state": state, "last_fix_at": recorded_at}


def order_diagnostics(db: Session, order: Order, now=None) -> dict:
    now = now or datetime.now(timezone.utc)
    result = {"checked_at": now}
    if order.status in SEARCH_STATUSES:
        offer = live_driver_offer(db, order.id, now) if order.status == "accepted" else None
        result["search"] = {
            "phase": "queued" if order.status == "new" else "awaiting_driver" if offer else "searching",
            "late": utc(order.created_at) < now - search_delay_threshold(),
            "since": utc(order.created_at),
            "offer_expires_at": utc(offer.expires_at) if offer else None,
        }
    elif order.status in LOCATION_STATUSES:
        profile = db.get(DriverProfile, order.driver_user_id) if order.driver_user_id else None
        fix = db.get(DriverLocation, order.driver_user_id) if profile else None
        result["location"] = location_state(order, profile, fix, now)
        result["stage"] = stage_attention(order, now)
    return result


def operational_snapshot(db: Session, city_code="", branch_id=None, restrict_branch=False, now=None):
    now = now or datetime.now(timezone.utc)
    oldest_fix = now - timedelta(seconds=LOCATION_MAX_AGE_SECONDS)
    valid_fix = exists(select(DriverLocation.driver_user_id).join(
        DriverProfile, DriverProfile.user_id == DriverLocation.driver_user_id).where(
        DriverLocation.driver_user_id == Order.driver_user_id,
        DriverProfile.city_id == Order.city_id,
        or_(DriverProfile.branch_id == Order.branch_id, DriverProfile.branch_id.is_(None)),
        DriverLocation.recorded_at >= Order.updated_at,
        DriverLocation.recorded_at >= oldest_fix, DriverLocation.recorded_at <= now,
        DriverLocation.latitude.between(-90, 90), DriverLocation.longitude.between(-180, 180),
    ).correlate(Order))
    searching = Order.status.in_(SEARCH_STATUSES)
    active = Order.status.in_(LOCATION_STATUSES)
    # A running offer may finish after the search deadline; allow one extra minute.
    overdue = now - search_delay_threshold()
    late_search = and_(searching, Order.created_at < overdue)
    missing_location = and_(active, ~valid_fix)
    late_stage = or_(*(and_(Order.status == stage,
                            Order.updated_at < now - timedelta(seconds=seconds))
                       for stage, seconds in STAGE_ATTENTION_SECONDS.items()))

    # Reuse the same scope and predicates for the totals and the bounded lists.
    scope = City.id == Order.city_id
    filters = [or_(searching, active)]
    if city_code:
        filters.append(City.code == city_code)
    if restrict_branch or branch_id is not None:
        filters.append(Order.branch_id == branch_id)

    query = select(
        func.count(Order.id).filter(searching).label("searching"),
        func.count(Order.id).filter(late_search).label("late_searches"),
        func.count(Order.id).filter(active).label("active"),
        func.count(Order.id).filter(missing_location).label("awaiting_location"),
        func.count(Order.id).filter(late_stage).label("late_active_stages"),
        func.min(Order.created_at).filter(searching).label("oldest_search_at"),
    ).select_from(Order).join(City, scope).where(*filters)
    data = dict(db.execute(query).one()._mapping)
    data["oldest_search_at"] = utc(data["oldest_search_at"])

    def attention_rows(condition, since):
        rows = db.execute(select(
            Order.id, Order.public_number, Order.status, City.name.label("city"),
            since.label("since"),
        ).select_from(Order).join(City, scope).where(*filters, condition)
            .order_by(since, Order.id).limit(10)).all()
        return [{"id": row.id, "number": row.public_number, "status": row.status,
                 "city": row.city, "since": utc(row.since)} for row in rows]

    data["attention"] = {
        "late_searches": attention_rows(late_search, Order.created_at),
        "awaiting_location": attention_rows(missing_location, Order.updated_at),
        "late_active_stages": attention_rows(late_stage, Order.updated_at),
    }
    pulses = db.scalars(select(DispatchHeartbeat).order_by(DispatchHeartbeat.seen_at.desc()).limit(100)).all()
    data["automation"] = describe_automation(pulses, now, max(120, settings.dispatch_poll_interval_seconds * 6))
    data["checked_at"] = now
    return data
